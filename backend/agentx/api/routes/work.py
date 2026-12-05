"""Tasks (Kanban), recurring schedules and incoming webhooks."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field

from agentx.api.deps import brain_name, current_user, get_container
from agentx.container import Container
from agentx.core.errors import AppError, NotFound, Unauthorized
from agentx.repositories.work_repo import TASK_STATUSES
from agentx.services import cron

router = APIRouter(prefix="/api", tags=["work"], dependencies=[Depends(current_user)])
public = APIRouter(tags=["webhooks"])


class TaskBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    goal: str = ""
    agent: str | None = None
    priority: str = Field("normal", pattern="^(low|normal|high)$")
    status: str = "queued"
    brain: str | None = None


class TaskPatch(BaseModel):
    title: str | None = None
    goal: str | None = None
    agent: str | None = None
    priority: str | None = Field(None, pattern="^(low|normal|high)$")
    status: str | None = None


class ScheduleBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    cron: str = ""
    prompt: str = Field(min_length=1)
    agent: str | None = None
    enabled: bool = True
    brain: str | None = None
    kind: str = Field("agent", pattern="^(agent|notify)$")  # notify: send the text as it is, no AI run
    at: str | None = None  # ISO local time: a one-off reminder instead of a recurring schedule


def _timing(body: "ScheduleBody") -> tuple[str, float, bool]:
    """(cron, next run, once) from the body; one-off reminders use the cron field "@once"."""
    if body.at:
        try:
            when = datetime.fromisoformat(body.at)
        except ValueError as exc:
            raise AppError("Thời điểm không hợp lệ") from exc
        if when.tzinfo:
            when = when.astimezone().replace(tzinfo=None)
        if when.timestamp() < time.time() - 60:
            raise AppError("Thời điểm đã qua")
        return "@once", when.timestamp(), True
    try:
        return body.cron, cron.next_run(body.cron).timestamp(), False
    except cron.CronError as exc:
        raise AppError(str(exc)) from exc


class PauseBody(BaseModel):
    paused: bool


class WebhookBody(BaseModel):
    name: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    agent: str | None = None


# ---- tasks -----------------------------------------------------------------------------------
@router.get("/tasks")
def tasks(c: Container = Depends(get_container)):
    return {"tasks": c.tasks.list(), "counts": c.tasks.counts(), "paused": c.dispatcher.paused,
            "running": list(c.dispatcher.running)}


@router.post("/tasks")
async def create_task(body: TaskBody, c: Container = Depends(get_container)):
    if body.status not in TASK_STATUSES:
        raise AppError("Trạng thái không hợp lệ")
    t = c.tasks.create(body.title, body.goal or body.title, brain_name(c, body.brain), body.agent or None,
                       body.priority, body.status)
    c.bus.publish("tasks.changed", {"id": t["id"]})
    if t["status"] == "queued" and c.settings.get("tasks.auto_dispatch", True):
        await c.dispatcher.tick()
    return c.tasks.get(t["id"])


@router.patch("/tasks/{tid}")
def patch_task(tid: int, body: TaskPatch, c: Container = Depends(get_container)):
    if not c.tasks.get(tid):
        raise NotFound("Không tìm thấy nhiệm vụ")
    if body.status and body.status not in TASK_STATUSES:
        raise AppError("Trạng thái không hợp lệ")
    c.tasks.update(tid, **body.model_dump(exclude_none=True))
    c.bus.publish("tasks.changed", {"id": tid})
    return c.tasks.get(tid)


@router.post("/tasks/{tid}/run")
async def run_task(tid: int, c: Container = Depends(get_container)):
    t = c.tasks.get(tid)
    if not t:
        raise NotFound("Không tìm thấy nhiệm vụ")
    if t["status"] == "running":
        raise AppError("Nhiệm vụ đang chạy")
    c.tasks.update(tid, status="queued")
    await c.dispatcher.tick()
    return c.tasks.get(tid)


@router.post("/tasks/{tid}/cancel")
def cancel_task(tid: int, c: Container = Depends(get_container)):
    return {"cancelled": c.dispatcher.cancel(tid)}


@router.delete("/tasks/{tid}")
def delete_task(tid: int, c: Container = Depends(get_container)):
    c.dispatcher.cancel(tid)
    c.tasks.delete(tid)
    c.bus.publish("tasks.changed", {"id": tid})
    return {"ok": True}


@router.put("/tasks/dispatcher")
def pause_dispatcher(body: PauseBody, c: Container = Depends(get_container)):
    c.dispatcher.paused = body.paused
    return {"paused": body.paused}


# ---- schedules -------------------------------------------------------------------------------
def _decorate(s: dict) -> dict:
    if s and s.get("once"):
        s["human"] = f"Một lần, {datetime.fromtimestamp(s['next_run_at'] or s['last_run_at'] or 0):%H:%M %d/%m/%Y}"
    else:
        s["human"] = cron.describe(s["cron"]) if s else ""
    return s


@router.get("/schedules")
def schedules(c: Container = Depends(get_container)):
    return [_decorate(s) for s in c.schedules.list()]


@router.get("/schedules/preview")
def preview(expr: str):
    try:
        runs, t = [], datetime.now()
        for _ in range(3):
            t = cron.next_run(expr, t)
            runs.append(t.isoformat(timespec="minutes"))
        return {"valid": True, "human": cron.describe(expr), "next": runs}
    except cron.CronError as exc:
        return {"valid": False, "error": str(exc)}


@router.post("/schedules")
def create_schedule(body: ScheduleBody, c: Container = Depends(get_container)):
    expr, nxt, once = _timing(body)
    s = c.schedules.create(body.name, expr, body.prompt, brain_name(c, body.brain), body.agent or None, nxt,
                           body.kind, once)
    if not body.enabled:
        c.schedules.update(s["id"], enabled=0)
    return _decorate(c.schedules.get(s["id"]))


@router.put("/schedules/{sid}")
def update_schedule(sid: int, body: ScheduleBody, c: Container = Depends(get_container)):
    if not c.schedules.get(sid):
        raise NotFound("Không tìm thấy lịch")
    expr, nxt, once = _timing(body)
    c.schedules.update(sid, name=body.name, cron=expr, prompt=body.prompt, agent=body.agent or None,
                       enabled=int(body.enabled), next_run_at=nxt, kind=body.kind, once=int(once))
    c.scheduler.fails.pop(sid, None)
    return _decorate(c.schedules.get(sid))


@router.post("/schedules/{sid}/run")
async def run_schedule(sid: int, c: Container = Depends(get_container)):
    s = c.schedules.get(sid)
    if not s:
        raise NotFound("Không tìm thấy lịch")
    asyncio.create_task(c.scheduler.run_schedule(s))
    return {"started": True}


@router.delete("/schedules/{sid}")
def delete_schedule(sid: int, c: Container = Depends(get_container)):
    c.schedules.delete(sid)
    return {"ok": True}


# ---- webhooks --------------------------------------------------------------------------------
@router.get("/webhooks")
def webhooks(c: Container = Depends(get_container)):
    return c.webhooks.list()


@router.post("/webhooks")
def create_webhook(body: WebhookBody, request: Request, c: Container = Depends(get_container)):
    hook, token = c.webhooks.create(body.name, body.prompt, body.agent or None)
    url = str(request.base_url).rstrip("/") + f"/hooks/{hook['id']}"
    return {**hook, "token": token, "url": url, "note": "Copy the token now; it is shown only once."}


@router.delete("/webhooks/{wid}")
def delete_webhook(wid: str, c: Container = Depends(get_container)):
    c.webhooks.delete(wid)
    return {"ok": True}


@public.post("/hooks/{wid}")
async def call_webhook(wid: str, request: Request, authorization: str = Header(""),
                       c: Container = Depends(get_container)):
    hook = c.webhooks.verify(wid, authorization.removeprefix("Bearer ").strip())
    if not hook:
        raise Unauthorized("Token webhook không đúng")
    payload = (await request.body()).decode("utf-8", errors="replace")[:20000]
    prompt = f"{hook['prompt']}\n\n# Incoming event payload\n```\n{payload}\n```"
    t = c.tasks.create(f"Webhook: {hook['name']}", prompt, c.settings.get("active_brain"), hook["agent"])
    c.bus.publish("tasks.changed", {"id": t["id"]})
    return {"accepted": True, "task_id": t["id"]}
