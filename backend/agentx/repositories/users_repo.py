from __future__ import annotations

import json
import time
from typing import Any

from agentx.core import totp
from agentx.core.db import Database
from agentx.core.security import SecretBox, hash_password, hash_token, new_token, verify_password


class UsersRepo:
    def __init__(self, db: Database, session_days: int, box: SecretBox) -> None:
        self.db = db
        self.box = box
        self.session_seconds = session_days * 86400

    def count(self) -> int:
        return self.db.one("SELECT COUNT(*) n FROM users")["n"]

    def create(self, username: str, password: str, display_name: str = "") -> int:
        return self.db.execute(
            "INSERT INTO users(username, password_hash, display_name, created_at) VALUES(?,?,?,?)",
            (username, hash_password(password), display_name or username, time.time()),
        )

    def authenticate(self, username: str, password: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM users WHERE username=?", (username,))
        if row and verify_password(password, row["password_hash"]):
            return row
        return None

    def first(self) -> dict[str, Any] | None:
        """The owner: the account made first."""
        row = self.db.one("SELECT id FROM users ORDER BY id LIMIT 1")
        return self.get(row["id"]) if row else None

    def all(self) -> list[dict[str, Any]]:
        return [self.get(r["id"]) for r in self.db.query("SELECT id FROM users ORDER BY id")]

    def find(self, username: str) -> dict[str, Any] | None:
        return self.db.one("SELECT id FROM users WHERE username=?", (username,))

    def delete(self, user_id: int) -> None:
        self.db.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
        self.db.execute("DELETE FROM users WHERE id=?", (user_id,))

    def get(self, user_id: int) -> dict[str, Any] | None:
        row = self.db.one("SELECT id, username, display_name, created_at, totp_secret != '' AS two_factor, "
                          "backup_codes FROM users WHERE id=?", (user_id,))
        if row:
            row["two_factor"] = bool(row["two_factor"])
            row["backup_left"] = len(json.loads(row.pop("backup_codes") or "[]"))
        return row

    # ---- two-step login --------------------------------------------------------------------
    def totp_secret(self, user_id: int) -> str:
        row = self.db.one("SELECT totp_secret FROM users WHERE id=?", (user_id,))
        return self.box.decrypt(row["totp_secret"]) if row and row["totp_secret"] else ""

    def set_totp(self, user_id: int, secret: str, backup_hashes: list[str]) -> None:
        self.db.execute("UPDATE users SET totp_secret=?, totp_last=-1, backup_codes=? WHERE id=?",
                        (self.box.encrypt(secret) if secret else "", json.dumps(backup_hashes), user_id))

    def set_backup_codes(self, user_id: int, backup_hashes: list[str]) -> None:
        self.db.execute("UPDATE users SET backup_codes=? WHERE id=?", (json.dumps(backup_hashes), user_id))

    def check_second_factor(self, user_id: int, code: str) -> bool:
        """A code from the authenticator app (each one usable once) or an unused backup code."""
        row = self.db.one("SELECT totp_secret, totp_last, backup_codes FROM users WHERE id=?", (user_id,))
        if not row or not row["totp_secret"]:
            return True
        step = totp.verify(self.box.decrypt(row["totp_secret"]), code, row["totp_last"])
        if step is not None:
            self.db.execute("UPDATE users SET totp_last=? WHERE id=?", (step, user_id))
            return True
        hashes = json.loads(row["backup_codes"] or "[]")
        h = totp.hash_backup(code)
        if h in hashes:
            hashes.remove(h)
            self.set_backup_codes(user_id, hashes)
            return True
        return False

    def update_profile(self, user_id: int, display_name: str) -> None:
        self.db.execute("UPDATE users SET display_name=? WHERE id=?", (display_name, user_id))

    def change_password(self, user_id: int, old: str, new: str) -> bool:
        row = self.db.one("SELECT password_hash FROM users WHERE id=?", (user_id,))
        if not row or not verify_password(old, row["password_hash"]):
            return False
        self.db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), user_id))
        self.db.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
        return True

    # ---- login sessions -------------------------------------------------------------------
    def open_session(self, user_id: int) -> str:
        token = new_token()
        now = time.time()
        self.db.execute(
            "INSERT INTO auth_sessions(token_hash, user_id, created_at, expires_at) VALUES(?,?,?,?)",
            (hash_token(token), user_id, now, now + self.session_seconds),
        )
        return token

    def user_for_token(self, token: str) -> dict[str, Any] | None:
        row = self.db.one(
            "SELECT u.id, u.username, u.display_name FROM auth_sessions s JOIN users u ON u.id=s.user_id "
            "WHERE s.token_hash=? AND s.expires_at>?",
            (hash_token(token), time.time()),
        )
        return row

    def close_session(self, token: str) -> None:
        self.db.execute("DELETE FROM auth_sessions WHERE token_hash=?", (hash_token(token),))
