"""Team jobs: ``team_runs`` (one job given to a team) and ``team_steps`` (the lead's plan, one row per step).

Run statuses:
    planning   the lead is writing the plan
    approval   the plan waits for the owner (team setting ``approve_plan``)
    running    steps are being worked on
    review     finished, but at least one step stayed under the team's score: the owner decides
    done / failed / cancelled
    interrupted  the server stopped mid-run; "Chạy tiếp" picks up from the finished steps

Step statuses: pending, running, done, weak (done but under the score after its retries), failed, skipped.
"""
from __future__ import annotations

import json
import time
from typing import Any

from agentx.core.db import Database

ACTIVE = ("planning", "running")
FINISHED_STEP = ("done", "weak", "skipped")


class TeamRunRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ---- runs ----------------------------------------------------------------------------------
    def create(self, brain: str, team: str, team_name: str, title: str, goal: str) -> dict[str, Any]:
        rid = self.db.execute(
            "INSERT INTO team_runs(brain, team, team_name, title, goal, status, created_at, started_at) "
            "VALUES(?,?,?,?,?,?,?,?)", (brain, team, team_name, title, goal, "planning", time.time(), time.time()))
        return self.get(rid)

    def get(self, rid: int, steps: bool = False) -> dict[str, Any] | None:
        run = self.db.one("SELECT * FROM team_runs WHERE id=?", (rid,))
        if run and steps:
            run["steps"] = self.steps(rid)
        return run

    def list(self, brain: str, team: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        sql = ("SELECT r.*, (SELECT COUNT(*) FROM team_steps s WHERE s.run_id=r.id) steps_total, "
               "(SELECT COUNT(*) FROM team_steps s WHERE s.run_id=r.id AND s.status IN ('done','weak','skipped')) "
               "steps_done FROM team_runs r WHERE r.brain=?")
        params: tuple = (brain,)
        if team:
            sql += " AND r.team=?"
            params += (team,)
        return self.db.query(sql + " ORDER BY r.id DESC LIMIT ?", (*params, limit))

    def update(self, rid: int, **fields: Any) -> None:
        allowed = {k: v for k, v in fields.items()
                   if k in {"status", "result", "error", "note", "started_at", "finished_at", "title"}}
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            self.db.execute(f"UPDATE team_runs SET {sets} WHERE id=?", (*allowed.values(), rid))

    def delete(self, rid: int) -> None:
        self.db.execute("DELETE FROM team_steps WHERE run_id=?", (rid,))
        self.db.execute("DELETE FROM team_runs WHERE id=?", (rid,))

    def mark_interrupted(self) -> int:
        """At startup: runs that were planning or working when the server stopped."""
        rows = self.db.query("SELECT id FROM team_runs WHERE status IN ('planning','running')")
        for r in rows:
            self.db.execute("UPDATE team_steps SET status='pending' WHERE run_id=? AND status='running'", (r["id"],))
            self.db.execute("UPDATE team_runs SET status='interrupted', error=? WHERE id=?",
                            ("Máy chủ đã dừng giữa chừng. Bấm Chạy tiếp để làm nốt các bước còn lại.", r["id"]))
        return len(rows)

    # ---- steps ---------------------------------------------------------------------------------
    def steps(self, rid: int) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM team_steps WHERE run_id=? ORDER BY idx", (rid,))
        for r in rows:
            r["after"] = json.loads(r["after"] or "[]")
        return rows

    def set_plan(self, rid: int, steps: list[dict[str, Any]]) -> None:
        """Replace the plan. Steps are numbered from 1; ``after`` holds the numbers a step waits for."""
        self.db.execute("DELETE FROM team_steps WHERE run_id=?", (rid,))
        for i, s in enumerate(steps, start=1):
            self.db.execute(
                "INSERT INTO team_steps(run_id, idx, title, instructions, agent, after) VALUES(?,?,?,?,?,?)",
                (rid, i, s["title"], s["instructions"], s["agent"], json.dumps(s.get("after") or [])))

    def update_step(self, sid: int, **fields: Any) -> None:
        allowed = {k: v for k, v in fields.items()
                   if k in {"status", "output", "error", "score", "review_note", "attempts", "started_at",
                            "finished_at", "instructions"}}
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            self.db.execute(f"UPDATE team_steps SET {sets} WHERE id=?", (*allowed.values(), sid))

    def counts(self, brain: str) -> dict[str, int]:
        rows = self.db.query("SELECT team, COUNT(*) n FROM team_runs WHERE brain=? AND status IN "
                             "('planning','running','approval','review') GROUP BY team", (brain,))
        return {r["team"]: r["n"] for r in rows}
