"""MCP connections: an account the user actually connected (headers encrypted)."""
from __future__ import annotations

import json
import time
from typing import Any

from agentx.core.db import Database
from agentx.core.security import SecretBox

PERMS = ("readonly", "safe", "full")


class ConnectionsRepo:
    def __init__(self, db: Database, box: SecretBox) -> None:
        self.db = db
        self.box = box

    def _out(self, r: dict[str, Any], with_secrets: bool = False) -> dict[str, Any]:
        r["enabled"] = bool(r["enabled"])
        r["tools"] = json.loads(r["tools"] or "[]")
        headers = json.loads(self.box.decrypt(r["headers"]) or "{}") if r["headers"] else {}
        r["headers"] = headers if with_secrets else {k: "••••" for k in headers}
        oauth = json.loads(self.box.decrypt(r["oauth"]) or "{}") if r.get("oauth") else {}
        r["signed_in"] = bool(oauth.get("access_token"))
        r["oauth"] = oauth if with_secrets else {}
        return r

    def create(self, name: str, template: str, url: str, headers: dict[str, str], perm: str) -> dict[str, Any]:
        cid = self.db.execute(
            "INSERT INTO connections(name, template, url, headers, perm, created_at) VALUES(?,?,?,?,?,?)",
            (name, template, url, self.box.encrypt(json.dumps(headers)) if headers else "", perm, time.time()),
        )
        return self.get(cid)

    def get(self, cid: int, with_secrets: bool = False) -> dict[str, Any] | None:
        r = self.db.one("SELECT * FROM connections WHERE id=?", (cid,))
        return self._out(r, with_secrets) if r else None

    def list(self, with_secrets: bool = False) -> list[dict[str, Any]]:
        return [self._out(r, with_secrets) for r in self.db.query("SELECT * FROM connections ORDER BY id")]

    def update(self, cid: int, **fields: Any) -> None:
        if "tools" in fields:
            fields["tools"] = json.dumps(fields["tools"], ensure_ascii=False)
        if "oauth" in fields:
            fields["oauth"] = self.box.encrypt(json.dumps(fields["oauth"])) if fields["oauth"] else ""
        if "headers" in fields:
            fields["headers"] = self.box.encrypt(json.dumps(fields["headers"])) if fields["headers"] else ""
        allowed = {k: v for k, v in fields.items()
                   if k in {"name", "perm", "enabled", "tools", "status", "url", "oauth", "headers"}}
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            self.db.execute(f"UPDATE connections SET {sets} WHERE id=?", (*allowed.values(), cid))

    def delete(self, cid: int) -> None:
        self.db.execute("DELETE FROM connections WHERE id=?", (cid,))
