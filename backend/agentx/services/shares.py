"""Share links: a read-only copy of a chat or a note that anyone with the link can open.

The page shows a snapshot taken when the link was made, so later edits (or the AI writing to the note) are never
published by accident. Links expire unless the owner chooses otherwise, can be revoked, and use 144-bit random
tokens (no guessable custom names). Tool calls, attachments and internal metadata are left out.
"""
from __future__ import annotations

import json
import secrets
import time
from typing import TYPE_CHECKING, Any

from agentx.core.errors import AppError, NotFound
from agentx.services.cards import to_text

if TYPE_CHECKING:
    from agentx.container import Container

MAX_LINKS = 500
EXPIRY_DAYS = (1, 7, 30, 0)  # 0 = never


class ShareService:
    def __init__(self, c: "Container") -> None:
        self.c = c

    def _insert(self, kind: str, source_id: str, title: str, payload: dict[str, Any], days: int) -> dict[str, Any]:
        if days not in EXPIRY_DAYS:
            raise AppError("Thời hạn không hợp lệ")
        if self.c.db.one("SELECT COUNT(*) n FROM shares")["n"] >= MAX_LINKS:
            raise AppError(f"Đã có {MAX_LINKS} link chia sẻ, hãy thu hồi bớt")
        token, now = secrets.token_urlsafe(18), time.time()
        self.c.db.execute("INSERT INTO shares(token, kind, source_id, title, payload, created_at, expires_at) "
                          "VALUES(?,?,?,?,?,?,?)", (token, kind, source_id, title[:200],
                                                    json.dumps(payload, ensure_ascii=False), now,
                                                    now + days * 86400 if days else None))
        return self.get(token)

    def share_chat(self, sid: str, days: int = 7, upto: int | None = None) -> dict[str, Any]:
        session = self.c.chat.get_session(sid)
        if not session:
            raise NotFound("Không tìm thấy cuộc trò chuyện")
        msgs = [m for m in self.c.chat.messages(sid, limit=100_000) if m["role"] in ("user", "assistant") and m["content"]]
        if upto:
            msgs = [m for m in msgs if m["id"] <= upto]
        if not msgs:
            raise AppError("Cuộc trò chuyện chưa có gì để chia sẻ")
        payload = {"messages": [{"role": m["role"], "text": to_text(m["content"]) if m["role"] == "assistant"
                                 else m["content"], "at": m["created_at"]} for m in msgs],
                   "assistant": self.c.settings.get("assistant_name") or "AgentX"}
        return self._insert("chat", sid, session["title"] or "Cuộc trò chuyện", payload, days)

    def share_note(self, brain: str, path: str, days: int = 7) -> dict[str, Any]:
        text = self.c.brains.get(brain).read(path)
        return self._insert("note", f"{brain}:{path}", path.rsplit("/", 1)[-1].removesuffix(".md"),
                            {"text": text, "path": path}, days)

    def get(self, token: str) -> dict[str, Any]:
        r = self.c.db.one("SELECT token, kind, source_id, title, created_at, expires_at, views FROM shares WHERE token=?",
                          (token,))
        if not r:
            raise NotFound("Không tìm thấy link")
        return r

    def list(self) -> list[dict[str, Any]]:
        rows = self.c.db.query("SELECT token, kind, source_id, title, created_at, expires_at, views FROM shares "
                               "ORDER BY created_at DESC")
        now = time.time()
        for r in rows:
            r["expired"] = bool(r["expires_at"] and r["expires_at"] < now)
        return rows

    def revoke(self, token: str) -> None:
        self.c.db.execute("DELETE FROM shares WHERE token=?", (token,))

    def open(self, token: str) -> dict[str, Any]:
        """What a visitor sees. Expired and revoked links look the same: not found."""
        r = self.c.db.one("SELECT * FROM shares WHERE token=?", (token,))
        if not r or (r["expires_at"] and r["expires_at"] < time.time()):
            raise NotFound("Link không tồn tại hoặc đã hết hạn")
        self.c.db.execute("UPDATE shares SET views=views+1 WHERE token=?", (token,))
        return {"kind": r["kind"], "title": r["title"], "created_at": r["created_at"], "expires_at": r["expires_at"],
                **json.loads(r["payload"])}
