"""Key/value settings stored as JSON; fields named in SECRET_KEYS are encrypted at rest."""
from __future__ import annotations

import json
from typing import Any

from agentx.core.db import Database
from agentx.core.security import SecretBox, mask

DEFAULTS: dict[str, Any] = {
    "assistant_name": "AgentX",
    "language": "vi",
    "active_brain": "Brain Default",
    "model.main": {"provider": "claude-cli", "model": "sonnet"},
    "model.background": {"provider": "claude-cli", "model": "haiku"},
    "providers": {},  # provider_id -> {"api_key": "...", "base_url": "..."}
    "tools.disabled": [],
    "skills.disabled": [],
    "channels.telegram": {"token": "", "allowed_chat_ids": [], "enabled": False},
    "learning.auto": False,
    "chat.suggest_next": True,
    "tasks.auto_dispatch": True,
}
SECRET_FIELDS = {"api_key", "token"}


class SettingsRepo:
    def __init__(self, db: Database, box: SecretBox) -> None:
        self.db = db
        self.box = box

    def _walk(self, value: Any, fn) -> Any:
        if isinstance(value, dict):
            return {k: (fn(v) if k in SECRET_FIELDS and isinstance(v, str) else self._walk(v, fn)) for k, v in value.items()}
        if isinstance(value, list):
            return [self._walk(v, fn) for v in value]
        return value

    def get(self, key: str, default: Any = None) -> Any:
        row = self.db.one("SELECT value FROM kv WHERE key=?", (key,))
        if row is None:
            return DEFAULTS.get(key, default)
        return self._walk(json.loads(row["value"]), self.box.decrypt)

    def set(self, key: str, value: Any) -> None:
        stored = json.dumps(self._walk(value, self.box.encrypt), ensure_ascii=False)
        self.db.execute(
            "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, stored),
        )

    def all_public(self) -> dict[str, Any]:
        """All settings with secrets masked, safe to send to the browser."""
        keys = set(DEFAULTS) | {r["key"] for r in self.db.query("SELECT key FROM kv")}
        return {k: self._walk(self.get(k), mask) for k in sorted(keys) if not k.startswith("_")}
