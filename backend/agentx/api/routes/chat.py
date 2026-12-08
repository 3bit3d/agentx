from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from agentx.api.deps import brain_name, current_user, get_container
from agentx.api.sse import sse
from agentx.brain.knowledge import AgentStore
from agentx.container import Container
from agentx.core.errors import AppError, NotFound
from agentx.engines.providers import PROVIDERS
from agentx.services import feedback

router = APIRouter(prefix="/api/chat", tags=["chat"], dependencies=[Depends(current_user)])


class NewSession(BaseModel):
    title: str = ""
    agent: str | None = None
    model: str | None = None
    brain: str | None = None
    project_id: str | None = None
    effort: str = Field("", pattern="^(|low|medium|high|xhigh|max)$")
    members: list[str] = Field([], max_length=8)  # two or more agents: a group chat


class SessionPatch(BaseModel):
    title: str | None = None
    agent: str | None = None
    model: str | None = None
    pinned: bool | None = None
    project_id: str | None = None
    effort: str | None = Field(None, pattern="^(|low|medium|high|xhigh|max)$")
    members: list[str] | None = Field(None, max_length=8)


class Send(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    mode: str = Field("auto", pattern="^(suggest|auto|full)$")
    attachments: list[str] = []
    voice: bool = False  # spoken in a voice call: the answer will be read aloud


class PinBody(BaseModel):
    pinned: bool


class ReactionBody(BaseModel):
    value: str | None = None
    reasons: list[str] = []
    comment: str = ""


class RewindBody(BaseModel):
    message_id: int


def _session(c: Container, sid: str) -> dict[str, Any]:
    s = c.chat.get_session(sid)
    if not s:
        raise NotFound("Không tìm thấy cuộc trò chuyện")
    return s


@router.get("/sessions")
def list_sessions(c: Container = Depends(get_container)):
    sessions = c.chat.list_sessions()
    for s in sessions:
        s["running"] = c.runs.active_for(s["id"]) is not None
    return sessions


@router.post("/sessions")
def create_session(body: NewSession, c: Container = Depends(get_container)):
    if body.project_id:
        c.code.project(body.project_id)  # 404 when it does not exist
    _check_model(body.model)
    brain = brain_name(c, body.brain)
    members = _check_members(c, brain, body.members)
    s = c.chat.create_session(brain, body.title, None if members else body.agent, body.model, body.project_id, members)
    if body.effort:
        c.chat.update_session(s["id"], effort=body.effort)
        s = c.chat.get_session(s["id"])
    return s


def _check_members(c: Container, brain: str, members: list[str] | None) -> list[str]:
    """The agents of a group chat: real agents of this brain, no repeats. Fewer than two is a normal chat."""
    if not members:
        return []
    known = {a["slug"] for a in AgentStore(c.brains.get(brain)).list()}
    out = list(dict.fromkeys(m for m in members if m))
    missing = [m for m in out if m not in known]
    if missing:
        raise AppError("Không có trợ lý: " + ", ".join(missing))
    if len(out) == 1:
        raise AppError("Nhóm chat cần ít nhất hai trợ lý")
    return out


def _check_model(spec: str | None) -> None:
    if spec and spec.split(":", 1)[0] not in {p.id for p in PROVIDERS}:
        raise AppError(f"Không có nhà cung cấp “{spec.split(':', 1)[0]}”. Viết theo dạng nhà_cung_cấp:model, ví dụ claude-cli:sonnet")


@router.get("/sessions/{sid}")
def get_session(sid: str, c: Container = Depends(get_container)):
    s = _session(c, sid)
    run = c.runs.active_for(sid)
    return {**s, "messages": c.chat.messages(sid), "active_run": run.id if run else None}


@router.patch("/sessions/{sid}")
def patch_session(sid: str, body: SessionPatch, c: Container = Depends(get_container)):
    _session(c, sid)
    # agent/model may be sent as null to go back to the default; title/pinned null means "leave as is"
    fields = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k in ("agent", "model", "project_id")}
    if fields.get("project_id"):
        c.code.project(fields["project_id"])
    _check_model(fields.get("model"))
    if "members" in fields:
        fields["members"] = _check_members(c, _session(c, sid)["brain"], fields["members"])
    c.chat.update_session(sid, **fields)
    return c.chat.get_session(sid)


@router.delete("/sessions/{sid}")
def delete_session(sid: str, c: Container = Depends(get_container)):
    c.chat.delete_session(sid)
    return {"ok": True}


@router.get("/sessions/{sid}/export", response_class=PlainTextResponse)
def export_session(sid: str, c: Container = Depends(get_container)):
    s = _session(c, sid)
    lines = [f"# {s['title'] or 'Chat'}", ""]
    for m in c.chat.messages(sid):
        lines += [f"## {m['role'].title()}", "", m["content"], ""]
    return "\n".join(lines)


@router.post("/sessions/{sid}/messages")
async def send(sid: str, body: Send, c: Container = Depends(get_container)):
    _session(c, sid)
    if c.runs.active_for(sid):
        raise AppError("Cuộc trò chuyện này đang trả lời. Hãy dừng hoặc chờ.", 409)
    run = c.runs.start(sid, lambda: c.chat_service.stream_turn(sid, body.text, body.mode,
                                                               attachments=body.attachments, voice=body.voice))
    return {"run_id": run.id}


def _message(c: Container, sid: str, mid: int) -> dict[str, Any]:
    m = c.chat.get_message(sid, mid)
    if not m:
        raise NotFound("Không tìm thấy tin nhắn")
    return m


@router.put("/sessions/{sid}/messages/{mid}/pin")
def pin_message(sid: str, mid: int, body: PinBody, c: Container = Depends(get_container)):
    _message(c, sid, mid)
    c.chat.set_pinned(mid, body.pinned)
    return {"id": mid, "pinned": body.pinned}


@router.put("/sessions/{sid}/messages/{mid}/reaction")
async def react(sid: str, mid: int, body: ReactionBody, c: Container = Depends(get_container)):
    if _message(c, sid, mid)["role"] != "assistant":
        raise AppError("Chỉ thả cảm xúc được cho câu trả lời")
    reaction = feedback.normalize(body.value, body.reasons, body.comment)
    c.chat.set_reaction(mid, reaction)
    session = c.chat.get_session(sid)
    # a bad reaction to an agent's answer becomes a lesson for that agent (background model, off the request)
    if reaction and reaction["value"] in feedback.NEGATIVE and session and session["agent"]:
        msgs = c.chat.messages(sid, limit=100_000)
        answer = next((m for m in msgs if m["id"] == mid), None)
        question = next((m["content"] for m in reversed(msgs) if m["id"] < mid and m["role"] == "user"), "")
        if answer:
            c.agent_service.spawn(c.agent_service.learn_from_feedback(session["brain"], session["agent"], question,
                                                                      answer["content"], reaction))
    return {"id": mid, "reaction": reaction}


@router.post("/sessions/{sid}/rewind")
def rewind(sid: str, body: RewindBody, c: Container = Depends(get_container)):
    """Drop a message and everything after it (edit-and-resend, regenerate). Returns the dropped user text."""
    _session(c, sid)
    if c.runs.active_for(sid):
        raise AppError("Cuộc trò chuyện này đang trả lời. Hãy dừng hoặc chờ.", 409)
    m = _message(c, sid, body.message_id)
    removed = c.chat.truncate_from(sid, body.message_id)
    return {"removed": removed, "text": m["content"] if m["role"] == "user" else "",
            "attachments": m["meta"].get("attachments", []) if m["role"] == "user" else []}


@router.post("/sessions/{sid}/compact")
async def compact(sid: str, c: Container = Depends(get_container)):
    _session(c, sid)
    return await c.chat_service.compact(sid, keep=4, force=True)


@router.post("/sessions/{sid}/suggest")
async def suggest(sid: str, c: Container = Depends(get_container)):
    _session(c, sid)
    if c.settings.get("chat.suggest_next") is False:
        return {"text": ""}
    return {"text": await c.chat_service.suggest_next(sid)}


@router.get("/reactions")
def reaction_options():
    return {"reactions": feedback.REACTIONS, "reasons": feedback.REASONS}


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str, c: Container = Depends(get_container)):
    run = c.runs.get(run_id)
    if not run:
        raise NotFound("Lượt chạy không còn hoặc đã hết hạn")
    return sse(run.follow())


@router.post("/runs/{run_id}/stop")
def stop_run(run_id: str, c: Container = Depends(get_container)):
    return {"stopped": c.runs.stop(run_id)}


@router.get("/search")
def search(q: str = Query(min_length=1), c: Container = Depends(get_container)):
    return c.chat.search(q)


@router.get("/stats")
def stats(c: Container = Depends(get_container)):
    return c.chat.stats()



# ---- permission prompts from CLI engines (services/approvals.py) ------------------------------
class ApprovalAnswer(BaseModel):
    allow: bool
    always: bool = False


@router.get("/approvals")
def approvals(c: Container = Depends(get_container)):
    return {"pending": c.approvals.pending(), "always": c.approvals.always(),
            "auto": bool(c.settings.get("permissions.auto_approve"))}


class AutoApprove(BaseModel):
    enabled: bool


@router.put("/approvals/auto")
def approval_auto(body: AutoApprove, c: Container = Depends(get_container)):
    c.settings.set("permissions.auto_approve", body.enabled)
    if body.enabled:  # whatever is waiting right now goes through too
        for p in c.approvals.pending():
            c.approvals.answer(p["id"], True)
    return {"auto": body.enabled}


@router.post("/approvals/{aid}")
def approval_answer(aid: str, body: ApprovalAnswer, c: Container = Depends(get_container)):
    if not c.approvals.answer(aid, body.allow, body.always):
        raise NotFound("Yêu cầu này đã hết hạn hoặc đã được trả lời")
    return {"ok": True}


@router.delete("/approvals/always/{key:path}")
def approval_forget(key: str, c: Container = Depends(get_container)):
    return {"always": c.approvals.forget(key)}
