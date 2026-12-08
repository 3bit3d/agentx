"""Background work stores: Kanban tasks, schedules, inbox, usage, webhooks, audit."""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from typing import Any

from agentx.core.db import Database
from agentx.core.security import hash_token, new_token

TASK_STATUSES = ("backlog", "queued", "running", "review", "done", "failed")


class TaskRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, title: str, goal: str, brain: str, agent: str | None = None,
               priority: str = "normal", status: str = "queued") -> dict[str, Any]:
        tid = self.db.execute(
            "INSERT INTO tasks(title, goal, status, priority, agent, brain, created_at) VALUES(?,?,?,?,?,?,?)",
            (title, goal, status, priority, agent, brain, time.time()),
        )
        return self.get(tid)

    def get(self, tid: int) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM tasks WHERE id=?", (tid,))

    def list(self) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM tasks ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id DESC"
        )

    def update(self, tid: int, **fields: Any) -> None:
        allowed = {k: v for k, v in fields.items()
                   if k in {"title", "goal", "status", "priority", "agent", "result", "error", "started_at", "finished_at",
                                "score", "judge_note", "attempts", "run_after"}}
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            self.db.execute(f"UPDATE tasks SET {sets} WHERE id=?", (*allowed.values(), tid))

    def delete(self, tid: int) -> None:
        self.db.execute("DELETE FROM tasks WHERE id=?", (tid,))

    def claim_next(self) -> dict[str, Any] | None:
        """Atomically move the oldest queued task to running."""
        with self.db.connect() as c:
            row = c.execute(
                "SELECT id FROM tasks WHERE status='queued' AND (run_after IS NULL OR run_after<=?) ORDER BY "
                "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id LIMIT 1", (time.time(),)
            ).fetchone()
            if not row:
                return None
            c.execute("UPDATE tasks SET status='running', started_at=?, error='' WHERE id=?", (time.time(), row["id"]))
        return self.get(row["id"])

    def recover_running(self) -> None:
        """Tasks left 'running' by a crash go back to the queue at startup."""
        self.db.execute("UPDATE tasks SET status='queued' WHERE status='running'")

    def counts(self) -> dict[str, int]:
        rows = self.db.query("SELECT status, COUNT(*) n FROM tasks GROUP BY status")
        out = {s: 0 for s in TASK_STATUSES}
        out.update({r["status"]: r["n"] for r in rows})
        return out


class ScheduleRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, name: str, cron: str, prompt: str, brain: str, agent: str | None, next_run_at: float,
               kind: str = "agent", once: bool = False) -> dict:
        sid = self.db.execute(
            "INSERT INTO schedules(name, cron, prompt, agent, brain, next_run_at, created_at, kind, once) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (name, cron, prompt, agent, brain, next_run_at, time.time(), kind, int(once)),
        )
        return self.get(sid)

    def get(self, sid: int) -> dict[str, Any] | None:
        r = self.db.one("SELECT * FROM schedules WHERE id=?", (sid,))
        if r:
            r["enabled"], r["once"] = bool(r["enabled"]), bool(r["once"])
        return r

    def list(self) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM schedules ORDER BY id DESC")
        for r in rows:
            r["enabled"], r["once"] = bool(r["enabled"]), bool(r["once"])
        return rows

    def due(self, now: float) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM schedules WHERE enabled=1 AND next_run_at<=?", (now,))

    def update(self, sid: int, **fields: Any) -> None:
        allowed = {k: v for k, v in fields.items()
                   if k in {"name", "cron", "prompt", "agent", "enabled", "last_run_at", "next_run_at", "last_status", "kind",
                            "once"}}
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            self.db.execute(f"UPDATE schedules SET {sets} WHERE id=?", (*allowed.values(), sid))

    def delete(self, sid: int) -> None:
        self.db.execute("DELETE FROM schedules WHERE id=?", (sid,))


class InboxRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, kind: str, title: str, body: str, link: str = "") -> int:
        return self.db.execute(
            "INSERT INTO inbox(kind, title, body, link, created_at) VALUES(?,?,?,?,?)",
            (kind, title, body, link, time.time()),
        )

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM inbox ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            r["read"] = bool(r["read"])
        return rows

    def unread(self) -> int:
        return self.db.one("SELECT COUNT(*) n FROM inbox WHERE read=0")["n"]

    def mark_read(self, item_id: int | None = None) -> None:
        if item_id is None:
            self.db.execute("UPDATE inbox SET read=1")
        else:
            self.db.execute("UPDATE inbox SET read=1 WHERE id=?", (item_id,))

    def delete(self, item_id: int) -> bool:
        with self.db.connect() as c:
            return c.execute("DELETE FROM inbox WHERE id=?", (item_id,)).rowcount > 0

    def clear_read(self) -> int:
        """Remove every notification already read; unread ones stay."""
        with self.db.connect() as c:
            return c.execute("DELETE FROM inbox WHERE read=1").rowcount


class UsageRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def record(self, provider: str, model: str, source: str, input_tokens: int, output_tokens: int,
               cost_usd: float = 0.0) -> None:
        self.db.execute(
            "INSERT INTO usage(day, provider, model, source, input_tokens, output_tokens, cost_usd, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (datetime.now().strftime("%Y-%m-%d"), provider, model, source, input_tokens, output_tokens, cost_usd,
             time.time()),
        )

    def by_day(self, days: int = 30) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT day, SUM(input_tokens) input_tokens, SUM(output_tokens) output_tokens, SUM(cost_usd) cost_usd, "
            "COUNT(*) turns FROM usage WHERE day >= date('now', 'localtime', ?) GROUP BY day ORDER BY day",
            (f"-{days} day",),
        )

    def by_provider(self) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT provider, model, SUM(input_tokens) input_tokens, SUM(output_tokens) output_tokens, "
            "SUM(cost_usd) cost_usd, COUNT(*) turns FROM usage GROUP BY provider, model ORDER BY turns DESC"
        )

    def by_source(self) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT source, SUM(input_tokens + output_tokens) tokens, COUNT(*) turns FROM usage GROUP BY source"
        )

    def totals(self) -> dict[str, Any]:
        return self.db.one(
            "SELECT COALESCE(SUM(input_tokens),0) input_tokens, COALESCE(SUM(output_tokens),0) output_tokens, "
            "COALESCE(SUM(cost_usd),0) cost_usd, COUNT(*) turns FROM usage"
        )


class WebhookRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, name: str, prompt: str, agent: str | None) -> tuple[dict[str, Any], str]:
        wid = uuid.uuid4().hex[:10]
        token = new_token(24)
        self.db.execute(
            "INSERT INTO webhooks(id, name, token_hash, prompt, agent, created_at) VALUES(?,?,?,?,?,?)",
            (wid, name, hash_token(token), prompt, agent, time.time()),
        )
        return self.get(wid), token

    def get(self, wid: str) -> dict[str, Any] | None:
        r = self.db.one("SELECT id, name, prompt, agent, enabled, last_called_at, created_at FROM webhooks WHERE id=?",
                        (wid,))
        if r:
            r["enabled"] = bool(r["enabled"])
        return r

    def list(self) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT id, name, prompt, agent, enabled, last_called_at, created_at FROM webhooks")
        for r in rows:
            r["enabled"] = bool(r["enabled"])
        return rows

    def verify(self, wid: str, token: str) -> dict[str, Any] | None:
        r = self.db.one("SELECT * FROM webhooks WHERE id=? AND enabled=1", (wid,))
        if r and r["token_hash"] == hash_token(token):
            self.db.execute("UPDATE webhooks SET last_called_at=? WHERE id=?", (time.time(), wid))
            return r
        return None

    def delete(self, wid: str) -> None:
        self.db.execute("DELETE FROM webhooks WHERE id=?", (wid,))


class AuditRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def log(self, actor: str, tool: str, args: dict[str, Any], ok: bool) -> None:
        self.db.execute(
            "INSERT INTO audit(actor, tool, args, ok, created_at) VALUES(?,?,?,?,?)",
            (actor, tool, json.dumps(args, ensure_ascii=False)[:2000], int(ok), time.time()),
        )

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
