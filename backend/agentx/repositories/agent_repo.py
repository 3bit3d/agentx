"""Run history of each agent: one row per model run (chat turn, task, schedule, workflow step, webhook).

Rows are written by ``ChatService._execute`` itself, so every path that runs an agent is counted the same way and the
budget, the Jobs tab and the activity status all read one ledger.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from agentx.core.db import Database

SOURCES = ("chat", "task", "schedule", "workflow", "webhook", "telegram", "team", "customer", "auto")


def _day_start() -> float:
    now = datetime.now()
    return datetime(now.year, now.month, now.day).timestamp()


def _month_start() -> float:
    now = datetime.now()
    return datetime(now.year, now.month, 1).timestamp()


class AgentRunRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def start(self, brain: str, agent: str, source: str, ref: str, title: str, provider: str, model: str) -> int:
        return self.db.execute(
            "INSERT INTO agent_runs(brain, agent, source, ref, title, status, provider, model, started_at) "
            "VALUES(?,?,?,?,?,'running',?,?,?)",
            (brain, agent, source, ref, title[:200], provider, model, time.time()),
        )

    def finish(self, run_id: int, ok: bool, error: str, usage: dict[str, Any]) -> None:
        self.db.execute(
            "UPDATE agent_runs SET status=?, error=?, input_tokens=?, output_tokens=?, cost_usd=?, finished_at=? "
            "WHERE id=?",
            ("done" if ok else "failed", error[:500], int(usage.get("input_tokens") or 0),
             int(usage.get("output_tokens") or 0), float(usage.get("cost_usd") or 0), time.time(), run_id),
        )

    def judge(self, run_id: int, score: int, note: str) -> None:
        self.db.execute("UPDATE agent_runs SET score=?, judge_note=? WHERE id=?", (score, note[:1000], run_id))

    def latest_for_ref(self, ref: str) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM agent_runs WHERE ref=? ORDER BY id DESC LIMIT 1", (ref,))

    def get(self, run_id: int) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM agent_runs WHERE id=?", (run_id,))

    def list(self, brain: str, agent: str, source: str = "", limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
        sql = "SELECT * FROM agent_runs WHERE brain=? AND agent=?"
        params: list[Any] = [brain, agent]
        if source:
            sql += " AND source=?"
            params.append(source)
        sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
        return self.db.query(sql, (*params, min(max(limit, 1), 200), max(offset, 0)))

    def spend(self, brain: str, agent: str) -> dict[str, Any]:
        """Tokens used today and money spent this month (local time), the two numbers a budget limits."""
        row = self.db.one(
            "SELECT COALESCE(SUM(CASE WHEN started_at >= ? THEN input_tokens + output_tokens END), 0) tokens_today, "
            "COALESCE(SUM(CASE WHEN started_at >= ? THEN cost_usd END), 0) cost_month, "
            "COALESCE(SUM(CASE WHEN started_at >= ? THEN input_tokens + output_tokens END), 0) tokens_month "
            "FROM agent_runs WHERE brain=? AND agent=?",
            (_day_start(), _month_start(), _month_start(), brain, agent),
        ) or {}
        return {"tokens_today": int(row.get("tokens_today") or 0), "tokens_month": int(row.get("tokens_month") or 0),
                "cost_month": round(float(row.get("cost_month") or 0), 4)}

    def stats(self, brain: str) -> dict[str, dict[str, Any]]:
        """Per agent: run counts, failures, average judge score and the last finished run."""
        rows = self.db.query(
            "SELECT agent, COUNT(*) runs, SUM(status='failed') failed, SUM(status='running') running, "
            "AVG(score) avg_score, COUNT(score) scored, MAX(started_at) last_at FROM agent_runs WHERE brain=? "
            "GROUP BY agent", (brain,),
        )
        out = {r["agent"]: {"runs": r["runs"], "failed": r["failed"] or 0, "running": r["running"] or 0,
                            "avg_score": round(r["avg_score"], 1) if r["avg_score"] is not None else None,
                            "scored": r["scored"], "last_at": r["last_at"]} for r in rows}
        for r in self.db.query(
            "SELECT agent, status, error, finished_at FROM agent_runs a WHERE brain=? AND status!='running' AND "
            "id = (SELECT MAX(id) FROM agent_runs b WHERE b.brain=a.brain AND b.agent=a.agent AND status!='running')",
            (brain,),
        ):
            out.setdefault(r["agent"], {})["last"] = {"status": r["status"], "error": r["error"],
                                                      "finished_at": r["finished_at"]}
        return out

    def score_trend(self, brain: str, agent: str, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT id, score, title, finished_at FROM agent_runs WHERE brain=? AND agent=? AND score IS NOT NULL "
            "ORDER BY id DESC LIMIT ?", (brain, agent, limit),
        )
        return list(reversed(rows))

    def mark_stale(self) -> int:
        """Runs left 'running' by a stopped server can never finish; close them so status is not stuck."""
        return self.db.execute(
            "UPDATE agent_runs SET status='failed', error='Máy chủ đã khởi động lại giữa chừng', finished_at=? "
            "WHERE status='running'", (time.time(),),
        )
