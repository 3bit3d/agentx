"""Brains, files, graph, memory, self-learning, skills, agents and workflows."""
from __future__ import annotations

import io
import mimetypes
import zipfile
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from agentx.api.deps import brain_name, current_user, get_container
from agentx.api.sse import sse
from agentx.brain import bundle
from agentx.brain.knowledge import AgentStore, LessonStore, MemoryStore, SkillStore, WorkflowStore, build_graph
from agentx.container import Container
from agentx.core.errors import AppError

router = APIRouter(prefix="/api", tags=["brain"], dependencies=[Depends(current_user)])
MAX_UPLOAD = 25 * 1024 * 1024


class NameBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class FileBody(BaseModel):
    path: str = Field(min_length=1)
    content: str = ""


class MoveBody(BaseModel):
    src: str
    dst: str


class MemoryBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1)
    type: str = "fact"


class SkillBody(BaseModel):
    slug: str = ""
    name: str = Field(min_length=1)
    description: str = Field(max_length=1024)
    body: str = ""


class ToggleBody(BaseModel):
    enabled: bool


class AgentBody(BaseModel):
    slug: str = ""
    name: str = Field(min_length=1, max_length=60)
    role: str = ""
    model: str = ""
    color: str = "#4680FF"
    skills: list[str] = []
    avatar: str = Field("", max_length=300)
    budget: "BudgetBody" = Field(default_factory=lambda: BudgetBody())
    judge: "JudgeBody" = Field(default_factory=lambda: JudgeBody())
    auto: "AutoBody" = Field(default_factory=lambda: AutoBody())
    prompt: str = ""


class BudgetBody(BaseModel):
    daily_tokens: int = Field(0, ge=0, le=100_000_000)   # 0 = no limit
    monthly_usd: float = Field(0, ge=0, le=100_000)


class JudgeBody(BaseModel):
    enabled: bool = True
    min_score: int = Field(6, ge=1, le=10)
    retry: bool = False
    auto_approve: bool = False


class AutoBody(BaseModel):
    enabled: bool = False
    every_hours: int = Field(24, ge=1, le=168)
    focus: str = Field("", max_length=500)


AgentBody.model_rebuild()


class LessonBody(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class WorkflowStep(BaseModel):
    agent: str = ""
    prompt: str = Field(min_length=1)


class WorkflowBody(BaseModel):
    slug: str = ""
    name: str = Field(min_length=1)
    description: str = ""
    steps: list[WorkflowStep]
    notes: str = ""


class RunWorkflowBody(BaseModel):
    input: str = ""


# ---- brains ----------------------------------------------------------------------------------
@router.get("/brains")
def brains(c: Container = Depends(get_container)):
    active = c.settings.get("active_brain")
    return [{"name": n, "active": n == active, **c.brains.get(n).stats()} for n in c.brains.names()]


@router.post("/brains")
def create_brain(body: NameBody, c: Container = Depends(get_container)):
    v = c.brains.create(body.name)
    return {"name": v.name}


@router.post("/brains/active")
def set_active(body: NameBody, c: Container = Depends(get_container)):
    c.brains.get(body.name)
    c.settings.set("active_brain", body.name)
    return {"active": body.name}


# ---- files -----------------------------------------------------------------------------------
@router.get("/files/tree")
def tree(path: str = "", brain: str | None = None, c: Container = Depends(get_container)):
    return c.brains.get(brain_name(c, brain)).tree(path)


@router.get("/files/read")
def read_file(path: str, brain: str | None = None, c: Container = Depends(get_container)):
    v = c.brains.get(brain_name(c, brain))
    return {"path": path, "content": v.read(path)}


@router.get("/files/raw")
def raw_file(path: str, brain: str | None = None, c: Container = Depends(get_container)):
    p = c.brains.get(brain_name(c, brain)).resolve(path)
    if not p.is_file():
        raise AppError("Đây không phải file", 404)
    return FileResponse(p, media_type=mimetypes.guess_type(p.name)[0] or "application/octet-stream",
                        filename=p.name)


@router.get("/files/zip")
def zip_folder(path: str = "", brain: str | None = None, c: Container = Depends(get_container)):
    v = c.brains.get(brain_name(c, brain))
    base = v.resolve(path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in base.rglob("*"):
            if f.is_file() and ".trash" not in f.parts and ".git" not in f.parts:
                z.write(f, f.relative_to(base).as_posix())
    buf.seek(0)
    name = (base.name or v.name) + ".zip"
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.put("/files/write")
def write_file(body: FileBody, brain: str | None = None, c: Container = Depends(get_container)):
    res = c.brains.get(brain_name(c, brain)).write(body.path, body.content)
    c.bus.publish("brain.changed", {"path": res["path"]})
    return res


@router.post("/files/mkdir")
def mkdir(body: FileBody, brain: str | None = None, c: Container = Depends(get_container)):
    c.brains.get(brain_name(c, brain)).mkdir(body.path)
    return {"ok": True}


@router.post("/files/move")
def move(body: MoveBody, brain: str | None = None, c: Container = Depends(get_container)):
    return {"path": c.brains.get(brain_name(c, brain)).move(body.src, body.dst)}


@router.delete("/files")
def delete_file(path: str, brain: str | None = None, c: Container = Depends(get_container)):
    c.brains.get(brain_name(c, brain)).delete(path)
    c.bus.publish("brain.changed", {"path": path})
    return {"ok": True, "note": "Moved to .trash"}


@router.post("/files/upload")
async def upload(folder: str = Form(""), files: list[UploadFile] = File(...), brain: str | None = Form(None),
                 c: Container = Depends(get_container)):
    v = c.brains.get(brain_name(c, brain))
    saved = []
    for f in files:
        data = await f.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise AppError(f"{f.filename} lớn hơn 25 MB")
        name = (f.filename or "file").replace("\\", "/").split("/")[-1]
        saved.append(v.write_bytes(f"{folder.strip('/')}/{name}" if folder.strip("/") else name, data))
    return saved


@router.get("/files/search")
def search_files(q: str = Query(min_length=1), brain: str | None = None, c: Container = Depends(get_container)):
    return c.brains.get(brain_name(c, brain)).search(q)


@router.get("/graph")
def graph(brain: str | None = None, c: Container = Depends(get_container)):
    v = c.brains.get(brain_name(c, brain))
    return {"brain": v.name, **build_graph(v), "stats": v.stats()}


# ---- memory and learning ---------------------------------------------------------------------
@router.get("/memory")
def memories(brain: str | None = None, c: Container = Depends(get_container)):
    return MemoryStore(c.brains.get(brain_name(c, brain))).list()


@router.post("/memory")
def add_memory(body: MemoryBody, brain: str | None = None, c: Container = Depends(get_container)):
    return MemoryStore(c.brains.get(brain_name(c, brain))).save(body.title, body.body, body.type)


@router.delete("/memory/{slug}")
def delete_memory(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    MemoryStore(c.brains.get(brain_name(c, brain))).delete(slug)
    return {"ok": True}


@router.get("/learn/status")
def learn_status(c: Container = Depends(get_container)):
    return {"auto": c.settings.get("learning.auto"), "last_run": c.settings.get("learning.last_run")}


@router.post("/learn/run")
async def learn_now(hours: float = 24, brain: str | None = None, c: Container = Depends(get_container)):
    return await c.learner.learn(brain_name(c, brain), since_hours=hours)


@router.put("/learn/auto")
def learn_auto(body: ToggleBody, c: Container = Depends(get_container)):
    c.settings.set("learning.auto", body.enabled)
    return {"auto": body.enabled}


@router.get("/learn/rounds")
def learn_rounds(brain: str | None = None, c: Container = Depends(get_container)):
    """Recent rounds of learning on its own, newest first, each one undoable."""
    return c.learn_rounds.list(brain_name(c, brain))


@router.post("/learn/rounds/{rid}/undo")
def undo_learn_round(rid: int, force: bool = False, c: Container = Depends(get_container)):
    return c.learn_rounds.undo(rid, force)


# ---- skills ----------------------------------------------------------------------------------
@router.get("/skills")
def skills(brain: str | None = None, c: Container = Depends(get_container)):
    disabled = set(c.settings.get("skills.disabled") or [])
    return SkillStore(c.brains.get(brain_name(c, brain))).list(disabled)


@router.post("/skills")
def save_skill(body: SkillBody, brain: str | None = None, c: Container = Depends(get_container)):
    return SkillStore(c.brains.get(brain_name(c, brain))).save(body.slug, body.name, body.description, body.body)


@router.post("/skills/import")
async def import_skill(file: UploadFile = File(...), overwrite: bool = Form(False), brain: str | None = Form(None),
                       c: Container = Depends(get_container)):
    """A skill from this computer: a .zip of the skill folder or a single SKILL.md. The old copy of a skill with
    the same name goes to the brain's trash when ``overwrite`` is on."""
    data = await file.read(50 * 1024 * 1024 + 1)
    if len(data) > 50 * 1024 * 1024:
        raise AppError("File lớn hơn 50 MB")
    skill = SkillStore(c.brains.get(brain_name(c, brain))).import_file(file.filename or "", data, overwrite)
    disabled = set(c.settings.get("skills.disabled") or [])
    if skill["slug"] in disabled:  # a fresh copy starts switched on
        c.settings.set("skills.disabled", sorted(disabled - {skill["slug"]}))
        skill["enabled"] = True
    return skill


@router.put("/skills/{slug}/enabled")
def toggle_skill(slug: str, body: ToggleBody, c: Container = Depends(get_container)):
    disabled = set(c.settings.get("skills.disabled") or [])
    (disabled.discard if body.enabled else disabled.add)(slug)
    c.settings.set("skills.disabled", sorted(disabled))
    return {"slug": slug, "enabled": body.enabled}


@router.delete("/skills/{slug}")
def delete_skill(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    SkillStore(c.brains.get(brain_name(c, brain))).delete(slug)
    return {"ok": True}


# ---- agents and workflows --------------------------------------------------------------------
@router.get("/agents")
def agents(brain: str | None = None, c: Container = Depends(get_container)):
    """Every agent with its live status, run stats and spend, so the list page needs one request."""
    name = brain_name(c, brain)
    status = c.agent_service.status(name)
    stats = c.agent_runs.stats(name)
    return [{**a, "status": status.get(a["slug"]), "stats": stats.get(a["slug"]) or {"runs": 0},
             "spend": c.agent_runs.spend(name, a["slug"])} for a in AgentStore(c.brains.get(name)).list()]


@router.get("/agents/status")
def agents_status(brain: str | None = None, c: Container = Depends(get_container)):
    return c.agent_service.status(brain_name(c, brain))


class ImportBody(BaseModel):
    bundle: dict[str, Any]
    replace: bool = False


def _pick(text: str | None) -> list[str] | None:
    return None if text is None else [x for x in text.split(",") if x.strip()]


@router.get("/agents/export")
def export_agents(agents: str | None = None, teams: str | None = None, brain: str | None = None,
                  c: Container = Depends(get_container)):
    """One JSON file with the chosen agents and teams (comma-separated slugs; left out = all, empty = none)."""
    import json
    import time as _time
    data = bundle.export(c.brains.get(brain_name(c, brain)), _pick(agents), _pick(teams))
    name = f"agentx-tro-ly-{_time.strftime('%Y%m%d')}.json"
    return StreamingResponse(io.BytesIO(json.dumps(data, ensure_ascii=False, indent=1).encode()),
                             media_type="application/json",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/agents/import")
def import_agents(body: ImportBody, brain: str | None = None, c: Container = Depends(get_container)):
    return bundle.import_bundle(c.brains.get(brain_name(c, brain)), body.bundle, body.replace)


@router.get("/agents/{slug}/auto")
def agent_auto(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    return c.autopilot.status(brain_name(c, brain), slug)


@router.post("/agents/{slug}/auto/run")
def agent_auto_run(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    c.autopilot.start(brain_name(c, brain), slug)
    return {"ok": True}


@router.get("/agents/{slug}/runs")
def agent_runs(slug: str, source: str = "", limit: int = 30, offset: int = 0, brain: str | None = None,
               c: Container = Depends(get_container)):
    name = brain_name(c, brain)
    AgentStore(c.brains.get(name)).get(slug)
    return c.agent_runs.list(name, slug, source, limit, offset)


@router.get("/agents/{slug}/scores")
def agent_scores(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    return c.agent_runs.score_trend(brain_name(c, brain), slug)


@router.get("/agents/{slug}/lessons")
def agent_lessons(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    vault = c.brains.get(brain_name(c, brain))
    AgentStore(vault).get(slug)
    return LessonStore(vault, slug).list()


@router.post("/agents/{slug}/lessons")
def add_lesson(slug: str, body: LessonBody, brain: str | None = None, c: Container = Depends(get_container)):
    vault = c.brains.get(brain_name(c, brain))
    AgentStore(vault).get(slug)
    if not LessonStore(vault, slug).add(body.text, "owner"):
        raise AppError("Bài học trống hoặc đã có")
    return LessonStore(vault, slug).list()


@router.put("/agents/{slug}/lessons/{idx}")
def edit_lesson(slug: str, idx: int, body: LessonBody, brain: str | None = None, c: Container = Depends(get_container)):
    vault = c.brains.get(brain_name(c, brain))
    LessonStore(vault, slug).update(idx, body.text)
    return LessonStore(vault, slug).list()


@router.delete("/agents/{slug}/lessons/{idx}")
def delete_lesson(slug: str, idx: int, brain: str | None = None, c: Container = Depends(get_container)):
    vault = c.brains.get(brain_name(c, brain))
    LessonStore(vault, slug).delete(idx)
    return LessonStore(vault, slug).list()


@router.post("/agents")
def save_agent(body: AgentBody, brain: str | None = None, c: Container = Depends(get_container)):
    return AgentStore(c.brains.get(brain_name(c, brain))).save(body.model_dump())


@router.delete("/agents/{slug}")
def delete_agent(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    AgentStore(c.brains.get(brain_name(c, brain))).delete(slug)
    return {"ok": True}


@router.get("/workflows")
def workflows(brain: str | None = None, c: Container = Depends(get_container)):
    return WorkflowStore(c.brains.get(brain_name(c, brain))).list()


@router.post("/workflows")
def save_workflow(body: WorkflowBody, brain: str | None = None, c: Container = Depends(get_container)):
    data: dict[str, Any] = body.model_dump()
    return WorkflowStore(c.brains.get(brain_name(c, brain))).save(data)


@router.delete("/workflows/{slug}")
def delete_workflow(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    WorkflowStore(c.brains.get(brain_name(c, brain))).delete(slug)
    return {"ok": True}


@router.post("/workflows/{slug}/run")
async def run_workflow(slug: str, body: RunWorkflowBody, brain: str | None = None, c: Container = Depends(get_container)):
    name = brain_name(c, brain)
    WorkflowStore(c.brains.get(name)).get(slug)
    run = c.runs.start(f"workflow:{slug}", lambda: c.workflows.run(name, slug, body.input))
    return {"run_id": run.id}


@router.get("/workflows/runs/{run_id}/events")
def workflow_events(run_id: str, c: Container = Depends(get_container)):
    run = c.runs.get(run_id)
    if not run:
        raise AppError("Không tìm thấy lượt chạy", 404)
    return sse(run.follow())
