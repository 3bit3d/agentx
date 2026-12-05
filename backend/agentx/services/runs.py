"""Server-side runs.

A chat turn is a job owned by the server, not by the browser tab: closing or reloading the
page does not cancel it. The browser subscribes, receives the buffered events so far, then
live events. A run can be stopped explicitly.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

Event = dict[str, Any]


@dataclass
class Run:
    id: str
    session_id: str
    events: list[Event] = field(default_factory=list)
    done: bool = False
    started_at: float = field(default_factory=time.time)
    task: asyncio.Task | None = None
    _waiters: list[asyncio.Event] = field(default_factory=list)

    def push(self, event: Event) -> None:
        self.events.append(event)
        for w in self._waiters:
            w.set()

    async def follow(self) -> AsyncIterator[Event]:
        i = 0
        while True:
            while i < len(self.events):
                yield self.events[i]
                i += 1
            if self.done:
                return
            waiter = asyncio.Event()
            self._waiters.append(waiter)
            try:
                await waiter.wait()
            finally:
                self._waiters.remove(waiter)


class RunManager:
    KEEP_SECONDS = 600

    def __init__(self) -> None:
        self.runs: dict[str, Run] = {}

    def start(self, session_id: str, producer: Callable[[], AsyncIterator[Event]]) -> Run:
        self._gc()
        run = Run(id=uuid.uuid4().hex[:12], session_id=session_id)
        self.runs[run.id] = run

        async def drive() -> None:
            try:
                async for ev in producer():
                    run.push(ev)
            except asyncio.CancelledError:
                run.push({"type": "stopped"})
            except Exception as exc:  # pragma: no cover - producer handles its own errors
                run.push({"type": "error", "message": str(exc)})
            finally:
                run.done = True
                run.push({"type": "done"})

        run.task = asyncio.create_task(drive())
        return run

    def get(self, run_id: str) -> Run | None:
        return self.runs.get(run_id)

    def active_for(self, session_id: str) -> Run | None:
        return next((r for r in self.runs.values() if r.session_id == session_id and not r.done), None)

    def stop(self, run_id: str) -> bool:
        run = self.runs.get(run_id)
        if run and run.task and not run.done:
            run.task.cancel()
            return True
        return False

    def _gc(self) -> None:
        cutoff = time.time() - self.KEEP_SECONDS
        for rid in [r.id for r in self.runs.values() if r.done and r.started_at < cutoff]:
            self.runs.pop(rid, None)
