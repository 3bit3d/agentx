"""Background work: Kanban dispatcher, recurring schedules, workflows, self-learning.

Design:
- one dispatcher and one scheduler, both visible on the Tasks page (no separate "loops" store),
- a schedule auto-pauses after 3 consecutive failures and tells the owner why,
- every result lands in the inbox with a link back to its source.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any

from agentx.brain.knowledge import MemoryStore, WorkflowStore
from agentx.services import cron, limits, feedback

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.background")
MAX_FAILS = 3
# A run missed while AgentX was off is made up when it comes back, unless the next regular run is this close:
# a daily news brief missed yesterday must not go out at 8:10 and again at 9:00.
LATE_AFTER = 120            # seconds past its time before a run counts as missed (ticks run every 30 s)
SKIP_IF_NEXT_WITHIN = 3 * 3600


class TaskDispatcher:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.paused = False
        self.running: dict[int, asyncio.Task] = {}

    async def run_task(self, task: dict[str, Any]) -> None:
        prompt = (f"# Background task #{task['id']}: {task['title']}\n\n{task['goal']}\n\n"
                  "Work on your own until done. Finish with a short report: what you did, results, "
                  "and anything the owner must decide.")
        ok, text = await self.c.chat_service.complete(prompt, task["brain"], task["agent"], "task", f"task:{task['id']}")
        if not ok and limits.is_limit_error(text):
            self._wait_for_limit(task, text)
            return
        attempts = (task.get("attempts") or 0) + 1
        verdict: dict[str, Any] | None = None
        agent = self.c.agent_service.get_agent(task["brain"], task["agent"]) if ok and task.get("agent") else None
        if agent and agent["judge"]["enabled"]:
            verdict = await self.c.agent_service.judge_task(task, text, agent)
            # one second attempt with the judge's notes, when the owner allowed it for this agent
            if verdict and verdict["score"] < agent["judge"]["min_score"] and agent["judge"]["retry"] and attempts < 2:
                retry = (f"{prompt}\n\n# A reviewer scored your previous attempt {verdict['score']}/10\n"
                         f"{verdict['notes']}\n\n# Your previous attempt\n{text[:8000]}\n\n"
                         "Do the task again and fix what the reviewer found.")
                attempts += 1
                ok2, text2 = await self.c.chat_service.complete(retry, task["brain"], task["agent"], "task",
                                                                f"task:{task['id']}")
                if ok2:
                    text = text2
                    verdict = await self.c.agent_service.judge_task(task, text, agent) or verdict
        fields: dict[str, Any] = {"result": text if ok else "", "error": "" if ok else text,
                                  "finished_at": time.time(), "attempts": attempts}
        if verdict:
            fields.update(score=verdict["score"], judge_note=verdict["notes"])
        passed = bool(verdict and agent and verdict["score"] >= agent["judge"]["min_score"])
        fields["status"] = "failed" if not ok else ("done" if passed and agent["judge"]["auto_approve"] else "review")
        self.c.tasks.update(task["id"], **fields)
        score = f" · {verdict['score']}/10" if verdict else ""
        state = {"done": "đã xong", "review": "chờ duyệt", "failed": "bị lỗi"}[fields["status"]]
        body = (f"Chấm điểm: {verdict['score']}/10. {verdict['notes']}\n\n" if verdict else "") + text[:600]
        self.c.notify("task", f"Nhiệm vụ #{task['id']} {state}{score}: {task['title']}", body, f"/tasks?task={task['id']}")
        self.c.bus.publish("tasks.changed", {"id": task["id"]})
        if task.get("agent"):
            self.c.agent_service.changed(task["agent"])

    def _wait_for_limit(self, task: dict[str, Any], text: str) -> None:
        """Back to the queue until the plan window resets; not a failure."""
        when = limits.resume_at(text, self.c.plan.current())
        self.c.tasks.update(task["id"], status="queued", run_after=when, started_at=None,
                            error=f"Hết hạn mức gói, tự chạy lại lúc {datetime.fromtimestamp(when):%H:%M %d/%m}")
        self.c.notify("task", f"Nhiệm vụ #{task['id']} chờ hạn mức gói: {task['title']}",
                      f"Gói AI đã hết hạn mức. Nhiệm vụ tự chạy lại lúc {datetime.fromtimestamp(when):%H:%M %d/%m}.\n\n{text[:300]}",
                      f"/tasks?task={task['id']}")
        self.c.bus.publish("tasks.changed", {"id": task["id"]})

    async def tick(self) -> int:
        if self.paused:
            return 0
        started = 0
        for tid in [t for t, job in self.running.items() if job.done()]:
            self.running.pop(tid)
        while len(self.running) < self.c.config.background_workers:
            task = self.c.tasks.claim_next()
            if not task:
                break
            self.c.bus.publish("tasks.changed", {"id": task["id"]})
            self.running[task["id"]] = asyncio.create_task(self.run_task(task))
            started += 1
        return started

    def cancel(self, tid: int) -> bool:
        job = self.running.get(tid)
        if job and not job.done():
            job.cancel()
            self.c.tasks.update(tid, status="failed", error="Stopped by the owner", finished_at=time.time())
            return True
        return False


class Scheduler:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.fails: dict[int, int] = {}

    async def run_schedule(self, s: dict[str, Any]) -> tuple[bool, str]:
        if s.get("kind") == "notify":  # a plain reminder: the text goes out as it is, no model run
            self.c.schedules.update(s["id"], last_run_at=time.time(), last_status="ok")
            await self.c.push("reminder", f"⏰ {s['name']}", s["prompt"] if s["prompt"] != s["name"] else "",
                              "/tasks?tab=schedules")
            self.c.bus.publish("schedules.changed", {"id": s["id"]})
            return True, s["prompt"]
        self.c.schedules.update(s["id"], last_run_at=time.time(), last_status="running")
        prompt = f"# Scheduled job: {s['name']}\n\n{s['prompt']}"
        ok, text = await self.c.chat_service.complete(prompt, s["brain"], s["agent"], "schedule", f"schedule:{s['id']}")
        if not ok and limits.is_limit_error(text):
            await self._wait_for_limit(s, text)
            return ok, text
        fails = 0 if ok else self.fails.get(s["id"], 0) + 1
        self.fails[s["id"]] = fails
        fields: dict[str, Any] = {"last_status": "ok" if ok else f"failed: {text[:200]}"}
        if fails >= MAX_FAILS:
            fields["enabled"] = 0
            self.c.notify("schedule", f"Đã tạm dừng lịch '{s['name']}' sau {MAX_FAILS} lần lỗi liên tiếp", text[:600], "/tasks?tab=schedules")
        else:
            await self.c.push("schedule", f"{s['name']}", text[:3000] if ok else f"Lỗi: {text[:400]}", "/tasks?tab=schedules")
        self.c.schedules.update(s["id"], **fields)
        self.c.bus.publish("schedules.changed", {"id": s["id"]})
        return ok, text

    async def _wait_for_limit(self, s: dict[str, Any], text: str) -> None:
        """Run again when the plan window resets, unless the next regular run comes first. Not a failure."""
        when = limits.resume_at(text, self.c.plan.current())
        current = (self.c.schedules.get(s["id"]) or s).get("next_run_at")
        fields: dict[str, Any] = {"last_status": f"waiting: hết hạn mức gói, chạy lại lúc {datetime.fromtimestamp(when):%H:%M %d/%m}"}
        if s.get("once") or not current or when < float(current):
            fields.update(next_run_at=when, enabled=1)
        self.c.schedules.update(s["id"], **fields)
        self.c.notify("schedule", f"Lịch '{s['name']}' chờ hạn mức gói",
                      f"Gói AI đã hết hạn mức. Lịch tự chạy lại lúc {datetime.fromtimestamp(when):%H:%M %d/%m}.\n\n{text[:300]}",
                      "/tasks?tab=schedules")
        self.c.bus.publish("schedules.changed", {"id": s["id"]})

    async def tick(self) -> int:
        now = time.time()
        due = self.c.schedules.due(now)
        for s in due:
            if s.get("once"):
                self.c.schedules.update(s["id"], enabled=0, next_run_at=None)
                asyncio.create_task(self.run_schedule(s))
                continue
            try:
                nxt = cron.next_run(s["cron"], datetime.now()).timestamp()
            except cron.CronError:
                self.c.schedules.update(s["id"], enabled=0, last_status="invalid cron")
                continue
            missed = float(s.get("next_run_at") or now)
            if now - missed > LATE_AFTER and nxt - now < SKIP_IF_NEXT_WITHIN:
                log.info("schedule %s missed its %s run; the next one is at %s, so it is skipped", s["id"],
                         datetime.fromtimestamp(missed).isoformat(timespec="minutes"),
                         datetime.fromtimestamp(nxt).isoformat(timespec="minutes"))
                self.c.schedules.update(s["id"], next_run_at=nxt, last_status=(
                    f"skipped: bỏ lượt lỡ lúc {datetime.fromtimestamp(missed):%H:%M %d/%m} vì lượt "
                    f"{datetime.fromtimestamp(nxt):%H:%M %d/%m} đã sắp tới"))
                self.c.bus.publish("schedules.changed", {"id": s["id"]})
                continue
            self.c.schedules.update(s["id"], next_run_at=nxt)
            asyncio.create_task(self.run_schedule(s))
        return len(due)


class WorkflowRunner:
    def __init__(self, c: "Container") -> None:
        self.c = c

    async def run(self, brain: str, slug: str, user_input: str = ""):
        wf = WorkflowStore(self.c.brains.get(brain)).get(slug)
        previous = user_input
        yield {"type": "workflow_start", "name": wf["name"], "steps": len(wf["steps"])}
        for i, step in enumerate(wf["steps"], start=1):
            yield {"type": "step_start", "index": i, "agent": step.get("agent") or "", "prompt": step["prompt"]}
            prompt = step["prompt"] + (f"\n\n# Input from the previous step\n{previous}" if previous else "")
            ok, text = await self.c.chat_service.complete(prompt, brain, step.get("agent") or None, "workflow",
                                                  f"workflow:{slug}:{i}")
            if not ok:
                yield {"type": "step_error", "index": i, "message": text}
                self.c.notify("workflow", f"Quy trình '{wf['name']}' lỗi ở bước {i}", text[:500], "/agents")
                return
            previous = text
            yield {"type": "step_done", "index": i, "text": text}
        self.c.notify("workflow", f"Quy trình '{wf['name']}' đã xong", previous[:800], "/agents")
        yield {"type": "workflow_done", "text": previous}


LEARN_PROMPT = """Read this conversation log between the owner and their AI assistant.
Extract at most 5 NEW durable facts worth remembering about the owner: preferences, people, projects,
business facts, decisions. Skip small talk, one-off requests, secrets and anything already in memory.
Lines marked [OWNER FEEDBACK] are the owner's reaction to the answer above them: a clear pattern
(e.g. answers too long, wrong facts about X) is a preference worth saving.
Already in memory:
{known}

Conversation:
{log}

Answer ONLY with JSON: [{{"title": "...", "body": "...", "type": "fact|preference|project"}}] or []."""


class LearnService:
    """Distils memories from recent chats. Writes are plain files, so undo = delete the fact."""

    def __init__(self, c: "Container") -> None:
        self.c = c

    async def learn(self, brain: str, since_hours: float = 24) -> dict[str, Any]:
        msgs = self.c.chat.messages_since(time.time() - since_hours * 3600)
        if not msgs:
            return {"saved": [], "note": "Chưa có cuộc trò chuyện mới để học."}
        lines = []
        for m in msgs[-80:]:
            lines.append(f"{m['role'].upper()}: {m['content'][:800]}")
            if m.get("reaction"):
                lines.append(f"[OWNER FEEDBACK] {feedback.describe(m['reaction'])}")
        log_text = "\n".join(lines)
        store = MemoryStore(self.c.brains.get(brain))
        known = "\n".join(f"- {m['title']}" for m in store.list()[:80]) or "(nothing yet)"
        ok, text = await self.c.chat_service.complete(LEARN_PROMPT.format(known=known, log=log_text[:30000]), brain, None,
                                              "learn", "learn", mode="suggest", background=True)
        if not ok:
            return {"saved": [], "note": text}
        match = re.search(r"\[.*\]", text, flags=re.S)
        try:
            items = json.loads(match.group(0)) if match else []
        except json.JSONDecodeError:
            items = []
        saved = []
        with self.c.learn_rounds.round(brain, "memory", "Học từ các cuộc trò chuyện", "memory") as info:
            for item in items[:5]:
                if isinstance(item, dict) and item.get("title") and item.get("body"):
                    saved.append(store.save(str(item["title"])[:80], str(item["body"]), item.get("type", "fact")))
            info["title"] = "Ký ức mới: " + ", ".join(s["title"] for s in saved)
        if saved:
            self.c.notify("learn", f"Đã học thêm {len(saved)} ký ức mới", "\n".join(s["title"] for s in saved), "/memory")
        self.c.settings.set("learning.last_run", {"at": time.time(), "saved": len(saved)})
        return {"saved": saved, "note": f"Saved {len(saved)} memories."}


async def background_loop(c: "Container") -> None:
    last_learn = 0.0
    while True:
        try:
            if c.settings.get("tasks.auto_dispatch", True):
                await c.dispatcher.tick()
            await c.scheduler.tick()
            await c.watches.tick()
            await c.backup.tick()
            await c.owner.tick()
            await c.autopilot.tick()
            await c.pr_watch.tick()
            if c.settings.get("learning.auto") and time.time() - last_learn > 6 * 3600:
                last_learn = time.time()
                asyncio.create_task(c.learner.learn(c.settings.get("active_brain"), since_hours=6))
        except Exception:  # keep the loop alive whatever happens
            log.exception("background tick failed")
        await asyncio.sleep(c.config.scheduler_tick_seconds)
