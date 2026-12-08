"""Auto mode: an agent looks for useful work in its own role every few hours, without being asked.

Each run is one turn of the agent with its tools in Auto mode (no dangerous tools). It does one small thing itself or
puts a bigger one on the Kanban board for itself, and reports to the notification box. The agent's budget still
applies, and the prompt keeps it away from people (customers, messages) and from deleting or spending.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from agentx.brain.knowledge import AgentStore
from agentx.core.errors import AppError

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.autopilot")
LAST = "agents.auto_last"   # {"<brain>/<slug>": last run time}
NOTHING = "NOTHING"

AUTO_PROMPT = """# Working on your own
You are {name}{role}. The owner turned on auto mode for you: every {every} hours you look for useful work in your
own role without being asked.
{focus}
Now:
1. Look at what is going on: the brain (notes, wiki, recent files), the tasks on the board (task_list), your
   lessons and skills. Do not redo work that is already done or already on the board.
2. Pick at most ONE piece of work in your role that the owner would clearly want and nobody has asked for yet.
   Small (a few minutes): do it now with your tools and save the result in the brain.
   Bigger: put it on the board for yourself with task_create (agent "{slug}") instead of doing it now.
3. Never message customers or other people, never post anything public, never spend money, never delete files,
   never change settings or schedules.
4. If there is nothing clearly useful, answer exactly NOTHING.
Finish with a short report in Vietnamese (2 to 4 sentences): what you did or queued, and where the result is."""


class Autopilot:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.running: set[str] = set()

    def _last(self) -> dict[str, float]:
        return dict(self.c.settings.get(LAST) or {})

    def _mark(self, key: str, at: float) -> None:
        last = self._last()
        last[key] = at
        self.c.settings.set(LAST, last)

    def status(self, brain: str, slug: str) -> dict[str, Any]:
        key = f"{brain}/{slug}"
        agent = AgentStore(self.c.brains.get(brain)).get(slug)
        last = self._last().get(key, 0)
        nxt = last + agent["auto"]["every_hours"] * 3600 if agent["auto"]["enabled"] and last else 0
        return {"running": key in self.running, "last_run": last, "next_run": nxt}

    async def tick(self, now: float | None = None) -> int:
        now = now or time.time()
        brain = self.c.settings.get("active_brain")
        if not brain:
            return 0
        started = 0
        last = self._last()
        for agent in AgentStore(self.c.brains.get(brain)).list():
            auto = agent["auto"]
            key = f"{brain}/{agent['slug']}"
            if not auto["enabled"] or key in self.running:
                continue
            if not last.get(key):
                self._mark(key, now)  # just turned on: the first round comes after one interval
                continue
            if now - last[key] >= auto["every_hours"] * 3600:
                self.start(brain, agent["slug"], now)
                started += 1
        return started

    def start(self, brain: str, slug: str, now: float | None = None) -> None:
        key = f"{brain}/{slug}"
        if key in self.running:
            raise AppError("Trợ lý đang tự làm việc, chờ lượt này xong")
        AgentStore(self.c.brains.get(brain)).get(slug)  # 404 when it does not exist
        self._mark(key, now or time.time())
        self.running.add(key)
        task = asyncio.get_running_loop().create_task(self.run(brain, slug))
        task.add_done_callback(lambda _t: self.running.discard(key))

    async def run(self, brain: str, slug: str) -> str:
        agent = AgentStore(self.c.brains.get(brain)).get(slug)
        auto = agent["auto"]
        prompt = AUTO_PROMPT.format(name=agent["name"], role=f" ({agent['role']})" if agent["role"] else "",
                                    every=auto["every_hours"], slug=slug,
                                    focus=f"The owner wants you to focus on: {auto['focus']}\n" if auto["focus"] else "")
        self.c.agent_service.changed(slug)
        try:
            ok, text = await self.c.chat_service.complete(prompt, brain, slug, "auto", f"auto:{slug}", mode="auto")
        except Exception as exc:  # noqa: BLE001 - reported below
            ok, text = False, str(exc)
        text = (text or "").strip()
        if not ok:
            self.c.notify("agent", f"{agent['name']} không tự làm việc được", text[:500], "/agents")
        elif text and text.strip(" .") != NOTHING:
            self.c.notify("agent", f"{agent['name']} tự làm: {text.splitlines()[0][:80]}", text, "/agents")
        self.c.agent_service.changed(slug)
        return text
