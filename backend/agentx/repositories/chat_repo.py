"""Chat sessions and messages, with FTS5 full-text search."""
from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

from agentx.core.db import Database


def _row(r: dict[str, Any]) -> dict[str, Any]:
    if "meta" in r:
        r["meta"] = json.loads(r["meta"] or "{}")
    if "pinned" in r:
        r["pinned"] = bool(r["pinned"])
    if "members" in r:
        r["members"] = [m for m in (r["members"] or "").split(",") if m]
    if "reaction" in r:
        r["reaction"] = json.loads(r["reaction"]) if r["reaction"] else None
    return r


class ChatRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create_session(self, brain: str, title: str = "", agent: str | None = None, model: str | None = None,
                       project_id: str | None = None, members: list[str] | None = None) -> dict:
        sid = uuid.uuid4().hex[:12]
        now = time.time()
        self.db.execute(
            "INSERT INTO chat_sessions(id, title, agent, model, brain, created_at, updated_at, project_id, members) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (sid, title or "", agent, model, brain, now, now, project_id, ",".join(members or [])),
        )
        return self.get_session(sid)

    def get_session(self, sid: str) -> dict[str, Any] | None:
        r = self.db.one("SELECT * FROM chat_sessions WHERE id=?", (sid,))
        return _row(r) if r else None

    def list_sessions(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT s.*, (SELECT COUNT(*) FROM messages m WHERE m.session_id=s.id) AS message_count "
            "FROM chat_sessions s ORDER BY s.pinned DESC, s.updated_at DESC LIMIT ?",
            (limit,),
        )
        return [_row(r) for r in rows]

    def update_session(self, sid: str, **fields: Any) -> None:
        if isinstance(fields.get("members"), list):
            fields["members"] = ",".join(fields["members"])
        allowed = {k: v for k, v in fields.items()
                   if k in {"title", "agent", "model", "pinned", "project_id", "effort", "members"}}
        if not allowed:
            return
        sets = ", ".join(f"{k}=?" for k in allowed)
        self.db.execute(f"UPDATE chat_sessions SET {sets} WHERE id=?", (*allowed.values(), sid))

    def touch(self, sid: str) -> None:
        self.db.execute("UPDATE chat_sessions SET updated_at=? WHERE id=?", (time.time(), sid))

    def delete_session(self, sid: str) -> None:
        self.db.execute("DELETE FROM chat_sessions WHERE id=?", (sid,))

    def add_message(self, sid: str, role: str, content: str, meta: dict[str, Any] | None = None) -> int:
        mid = self.db.execute(
            "INSERT INTO messages(session_id, role, content, meta, created_at) VALUES(?,?,?,?,?)",
            (sid, role, content, json.dumps(meta or {}, ensure_ascii=False), time.time()),
        )
        self.touch(sid)
        return mid

    def messages(self, sid: str, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM (SELECT * FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?) ORDER BY id",
            (sid, limit),
        )
        return [_row(r) for r in rows]

    def get_message(self, sid: str, mid: int) -> dict[str, Any] | None:
        r = self.db.one("SELECT * FROM messages WHERE session_id=? AND id=?", (sid, mid))
        return _row(r) if r else None

    def set_pinned(self, mid: int, pinned: bool) -> None:
        self.db.execute("UPDATE messages SET pinned=? WHERE id=?", (int(pinned), mid))

    def set_reaction(self, mid: int, reaction: dict[str, Any] | None) -> None:
        value = json.dumps(reaction, ensure_ascii=False) if reaction else None
        self.db.execute("UPDATE messages SET reaction=? WHERE id=?", (value, mid))

    def truncate_from(self, sid: str, mid: int) -> int:
        """Delete message ``mid`` and everything after it (edit-and-resend, regenerate).

        CLI engines keep their own transcript, so the remaining answers forget their engine session: the next
        turn starts a fresh CLI session seeded with the visible history instead of resuming the old timeline."""
        n = self.db.execute("DELETE FROM messages WHERE session_id=? AND id>=?", (sid, mid))
        for m in self.messages(sid):
            if m["role"] == "assistant" and m["meta"].get("engine_session_id"):
                m["meta"].pop("engine_session_id")
                self.db.execute("UPDATE messages SET meta=? WHERE id=?", (json.dumps(m["meta"], ensure_ascii=False), m["id"]))
        left = self.db.one("SELECT COUNT(*) n FROM messages WHERE session_id=?", (sid,))["n"]
        self.db.execute("UPDATE chat_sessions SET compact_count=MIN(compact_count, ?) WHERE id=?", (left, sid))
        if left == 0:
            self.set_compaction(sid, "", 0)
        return n

    def set_compaction(self, sid: str, summary: str, count: int) -> None:
        self.db.execute("UPDATE chat_sessions SET compact_summary=?, compact_count=? WHERE id=?", (summary, count, sid))

    def reactions_since(self, since: float) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM messages WHERE reaction IS NOT NULL AND created_at>? ORDER BY id", (since,))
        return [_row(r) for r in rows]

    def messages_since(self, since: float) -> list[dict[str, Any]]:
        return [_row(r) for r in self.db.query("SELECT * FROM messages WHERE created_at>? ORDER BY id", (since,))]

    def search(self, query: str, limit: int = 30) -> list[dict[str, Any]]:
        terms = [t for t in re.findall(r"\w+", query, flags=re.UNICODE) if t]
        if not terms:
            return []
        fts = " ".join(f'"{t}"*' for t in terms)
        return self.db.query(
            "SELECT m.id, m.session_id, m.role, snippet(messages_fts, 0, '<mark>', '</mark>', '…', 12) AS snippet, "
            "m.created_at, s.title FROM messages_fts f JOIN messages m ON m.id=f.rowid "
            "JOIN chat_sessions s ON s.id=m.session_id WHERE messages_fts MATCH ? ORDER BY rank LIMIT ?",
            (fts, limit),
        )

    def stats(self) -> dict[str, int]:
        return {
            "sessions": self.db.one("SELECT COUNT(*) n FROM chat_sessions")["n"],
            "messages": self.db.one("SELECT COUNT(*) n FROM messages")["n"],
        }
