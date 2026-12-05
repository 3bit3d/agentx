"""Customer inbox storage.

- ``chatbots``: a bot answers customers with one of the owner's agents; its rules live in ``config``.
- ``channel_accounts``: one connected account on one channel (a Messenger Page, a Slack app, a website widget…).
  Tokens sit in ``secrets``, encrypted as a whole; ``config`` holds the public part.
- ``customers`` + ``customer_ids``: one person, reachable through one or more channel accounts. Two records of
  the same person can be merged.
- ``conversations`` + ``conv_messages``: one chat on one account. Every inbound message is recorded, even when
  no bot is attached or the bot is off, so nothing a customer wrote is ever lost.

Conversation status: ``open`` (the bot or you are on it), ``pending`` (needs you), ``resolved``.
Conversation mode: ``ai`` (bot replies), ``draft`` (bot writes, you approve), ``human`` (bot stays out).
Message senders: ``customer``, ``ai``, ``human``, ``system`` (events such as a handoff), ``note`` (internal,
never sent), ``draft`` (a draft that was replaced or discarded, kept for history).
"""
from __future__ import annotations

import json
import time
from typing import Any

from agentx.core.db import Database
from agentx.core.security import SecretBox, mask, new_token

STATUSES = ("open", "pending", "resolved")
MODES = ("ai", "draft", "human")


def _loads(value: str, default: Any) -> Any:
    try:
        return json.loads(value) if value else default
    except ValueError:
        return default


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


class CustomerRepo:
    def __init__(self, db: Database, box: SecretBox) -> None:
        self.db = db
        self.box = box

    # ---- bots ----------------------------------------------------------------------------------
    def _bot(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        return {**row, "enabled": bool(row["enabled"]), "config": _loads(row["config"], {})}

    def bots(self) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT b.*, (SELECT COUNT(*) FROM channel_accounts a WHERE a.bot_id=b.id) accounts "
                             "FROM chatbots b ORDER BY b.id")
        return [self._bot(r) for r in rows]

    def bot(self, bid: int | None) -> dict[str, Any] | None:
        return self._bot(self.db.one("SELECT * FROM chatbots WHERE id=?", (bid,))) if bid else None

    def save_bot(self, bid: int | None, name: str, brain: str, agent: str, enabled: bool,
                 config: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        if bid:
            self.db.execute("UPDATE chatbots SET name=?, brain=?, agent=?, enabled=?, config=?, updated_at=? WHERE id=?",
                            (name, brain, agent, int(enabled), _dumps(config), now, bid))
        else:
            bid = self.db.execute("INSERT INTO chatbots(name, brain, agent, enabled, config, created_at, updated_at) "
                                  "VALUES(?,?,?,?,?,?,?)", (name, brain, agent, int(enabled), _dumps(config), now, now))
        return self.bot(bid)  # type: ignore[return-value]

    def set_bot_enabled(self, bid: int, enabled: bool) -> None:
        self.db.execute("UPDATE chatbots SET enabled=?, updated_at=? WHERE id=?", (int(enabled), time.time(), bid))

    def delete_bot(self, bid: int) -> None:
        self.db.execute("DELETE FROM chatbots WHERE id=?", (bid,))

    # ---- channel accounts ----------------------------------------------------------------------
    def _account(self, row: dict[str, Any] | None, secrets: bool = False) -> dict[str, Any] | None:
        if not row:
            return None
        raw = _loads(self.box.decrypt(row["secrets"]), {})
        out = {**row, "enabled": bool(row["enabled"]), "config": _loads(row["config"], {})}
        out["secrets"] = raw if secrets else {k: mask(v) for k, v in raw.items() if isinstance(v, str)}
        return out

    def accounts(self, secrets: bool = False) -> list[dict[str, Any]]:
        return [self._account(r, secrets) for r in self.db.query("SELECT * FROM channel_accounts ORDER BY id")]

    def account(self, aid: int, secrets: bool = False) -> dict[str, Any] | None:
        return self._account(self.db.one("SELECT * FROM channel_accounts WHERE id=?", (aid,)), secrets)

    def account_by_key(self, key: str, secrets: bool = True) -> dict[str, Any] | None:
        return self._account(self.db.one("SELECT * FROM channel_accounts WHERE hook_key=?", (key,)), secrets)

    def create_account(self, channel: str, name: str, bot_id: int | None, secrets: dict[str, str],
                       config: dict[str, Any]) -> dict[str, Any]:
        aid = self.db.execute(
            "INSERT INTO channel_accounts(channel, name, bot_id, hook_key, secrets, config, created_at) VALUES(?,?,?,?,?,?,?)",
            (channel, name, bot_id, new_token(18), self.box.encrypt(_dumps(secrets)), _dumps(config), time.time()))
        return self.account(aid)  # type: ignore[return-value]

    def update_account(self, aid: int, *, name: str | None = None, bot_id: int | None | str = "keep",
                       enabled: bool | None = None, secrets: dict[str, str] | None = None,
                       config: dict[str, Any] | None = None) -> dict[str, Any] | None:
        current = self.account(aid, secrets=True)
        if not current:
            return None
        if secrets is not None:
            # masked values ("abc…1234") coming back from the form mean "unchanged"
            merged = {**current["secrets"], **{k: v.strip() for k, v in secrets.items() if v and "…" not in v and v != "••••"}}
            self.db.execute("UPDATE channel_accounts SET secrets=? WHERE id=?", (self.box.encrypt(_dumps(merged)), aid))
        if name is not None:
            self.db.execute("UPDATE channel_accounts SET name=? WHERE id=?", (name, aid))
        if bot_id != "keep":
            self.db.execute("UPDATE channel_accounts SET bot_id=? WHERE id=?", (bot_id, aid))
        if enabled is not None:
            self.db.execute("UPDATE channel_accounts SET enabled=? WHERE id=?", (int(enabled), aid))
        if config is not None:
            self.db.execute("UPDATE channel_accounts SET config=? WHERE id=?", (_dumps({**current["config"], **config}), aid))
        return self.account(aid)

    def delete_account(self, aid: int) -> None:
        conv_customers = [r["customer_id"] for r in self.db.query("SELECT customer_id FROM conversations WHERE account_id=?", (aid,))]
        self.db.execute("DELETE FROM channel_accounts WHERE id=?", (aid,))
        for cid in set(conv_customers):  # customers left with no conversation anywhere go too
            if not self.db.one("SELECT 1 x FROM conversations WHERE customer_id=?", (cid,)):
                self.db.execute("DELETE FROM customers WHERE id=?", (cid,))

    # ---- customers -----------------------------------------------------------------------------
    def _customer(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        return {**row, "tags": _loads(row["tags"], []), "profile": _loads(row["profile"], {})}

    def customer(self, cid: int) -> dict[str, Any] | None:
        c = self._customer(self.db.one("SELECT * FROM customers WHERE id=?", (cid,)))
        if c:
            c["identities"] = self.db.query(
                "SELECT i.account_id, i.external_user_id, i.display_name, a.channel, a.name account_name "
                "FROM customer_ids i JOIN channel_accounts a ON a.id=i.account_id WHERE i.customer_id=?", (cid,))
        return c

    def customers(self, q: str = "", limit: int = 200) -> list[dict[str, Any]]:
        sql = ("SELECT c.*, (SELECT COUNT(*) FROM conversations v WHERE v.customer_id=c.id) conversations, "
               "(SELECT GROUP_CONCAT(DISTINCT a.channel) FROM customer_ids i JOIN channel_accounts a ON a.id=i.account_id "
               "WHERE i.customer_id=c.id) channels FROM customers c")
        params: tuple = ()
        if q:
            sql += " WHERE c.name LIKE ? OR c.phone LIKE ? OR c.email LIKE ? OR c.note LIKE ?"
            params = (f"%{q}%",) * 4
        rows = self.db.query(sql + " ORDER BY c.last_seen_at DESC LIMIT ?", (*params, limit))
        return [{**self._customer(r), "channels": (r["channels"] or "").split(",") if r["channels"] else []} for r in rows]

    def find_or_create_customer(self, account_id: int, user_id: str, name: str) -> int:
        now = time.time()
        row = self.db.one("SELECT customer_id FROM customer_ids WHERE account_id=? AND external_user_id=?", (account_id, user_id))
        if row:
            self.db.execute("UPDATE customers SET last_seen_at=?, name=CASE WHEN name='' THEN ? ELSE name END WHERE id=?",
                            (now, name, row["customer_id"]))
            return row["customer_id"]
        cid = self.db.execute("INSERT INTO customers(name, created_at, last_seen_at) VALUES(?,?,?)", (name, now, now))
        self.db.execute("INSERT INTO customer_ids(customer_id, account_id, external_user_id, display_name) VALUES(?,?,?,?)",
                        (cid, account_id, user_id, name))
        return cid

    def update_customer(self, cid: int, **fields: Any) -> dict[str, Any] | None:
        allowed = {"name", "phone", "email", "tags", "note", "profile", "profile_at"}
        for k, v in fields.items():
            if k in allowed and v is not None:
                self.db.execute(f"UPDATE customers SET {k}=? WHERE id=?", (_dumps(v) if k in ("tags", "profile") else v, cid))
        return self.customer(cid)

    def merge_customers(self, keep: int, other: int) -> dict[str, Any] | None:
        """Fold ``other`` into ``keep``: identities and conversations move, empty fields are filled, notes join."""
        a, b = self.customer(keep), self.customer(other)
        if not a or not b or keep == other:
            return a
        self.db.execute("UPDATE customer_ids SET customer_id=? WHERE customer_id=?", (keep, other))
        self.db.execute("UPDATE conversations SET customer_id=? WHERE customer_id=?", (keep, other))
        note = "\n\n".join(x for x in (a["note"], b["note"]) if x)
        self.update_customer(keep, name=a["name"] or b["name"], phone=a["phone"] or b["phone"],
                             email=a["email"] or b["email"], tags=sorted(set(a["tags"]) | set(b["tags"])), note=note,
                             profile_at=0)
        self.db.execute("UPDATE customers SET last_seen_at=MAX(last_seen_at, ?) WHERE id=?", (b["last_seen_at"], keep))
        self.db.execute("DELETE FROM customers WHERE id=?", (other,))
        return self.customer(keep)

    def customer_with(self, field: str, value: str, exclude: int) -> dict[str, Any] | None:
        if field not in ("phone", "email") or not value:
            return None
        return self._customer(self.db.one(f"SELECT * FROM customers WHERE {field}=? AND id!=?", (value, exclude)))

    # ---- conversations -------------------------------------------------------------------------
    _CONV_SELECT = ("SELECT v.*, c.name customer_name, c.phone customer_phone, a.channel, a.name account_name, "
                    "a.bot_id, b.name bot_name, b.enabled bot_enabled FROM conversations v "
                    "JOIN customers c ON c.id=v.customer_id JOIN channel_accounts a ON a.id=v.account_id "
                    "LEFT JOIN chatbots b ON b.id=a.bot_id")

    def _conv(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        return {**row, "meta": _loads(row["meta"], {}), "bot_enabled": bool(row.get("bot_enabled"))}

    def conversation(self, vid: int) -> dict[str, Any] | None:
        return self._conv(self.db.one(self._CONV_SELECT + " WHERE v.id=?", (vid,)))

    def conversation_for(self, account_id: int, chat_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT id FROM conversations WHERE account_id=? AND external_chat_id=?", (account_id, chat_id))
        return self.conversation(row["id"]) if row else None

    def conversations(self, status: str = "", q: str = "", account_id: int | None = None, customer_id: int | None = None,
                      unread: bool = False, limit: int = 100) -> list[dict[str, Any]]:
        where, params = [], []
        if status in STATUSES:
            where.append("v.status=?")
            params.append(status)
        if account_id:
            where.append("v.account_id=?")
            params.append(account_id)
        if customer_id:
            where.append("v.customer_id=?")
            params.append(customer_id)
        if unread:
            where.append("v.unread>0")
        if q:
            where.append("(c.name LIKE ? OR c.phone LIKE ? OR c.email LIKE ? OR v.title LIKE ? OR EXISTS "
                         "(SELECT 1 FROM conv_messages m WHERE m.conversation_id=v.id AND m.text LIKE ?))")
            params += [f"%{q}%"] * 5
        sql = self._CONV_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY v.last_at DESC LIMIT ?"
        return [self._conv(r) for r in self.db.query(sql, (*params, limit))]

    def counts(self) -> dict[str, int]:
        out = {s: 0 for s in STATUSES}
        for r in self.db.query("SELECT status, COUNT(*) n FROM conversations GROUP BY status"):
            out[r["status"]] = r["n"]
        out["unread"] = (self.db.one("SELECT COUNT(*) n FROM conversations WHERE unread>0") or {"n": 0})["n"]
        return out

    def open_conversation(self, account_id: int, chat_id: str, customer_id: int, title: str, mode: str) -> dict[str, Any]:
        found = self.conversation_for(account_id, chat_id)
        if found:
            return found
        now = time.time()
        vid = self.db.execute("INSERT INTO conversations(account_id, customer_id, external_chat_id, title, mode, last_at, "
                              "created_at) VALUES(?,?,?,?,?,?,?)", (account_id, customer_id, chat_id, title, mode, now, now))
        return self.conversation(vid)  # type: ignore[return-value]

    def update_conversation(self, vid: int, **fields: Any) -> None:
        allowed = {"status", "mode", "draft", "unread", "human_until", "note", "meta", "title", "customer_id"}
        for k, v in fields.items():
            if k in allowed:
                self.db.execute(f"UPDATE conversations SET {k}=? WHERE id=?", (_dumps(v) if k == "meta" else v, vid))

    def delete_conversation(self, vid: int) -> None:
        self.db.execute("DELETE FROM conversations WHERE id=?", (vid,))

    # ---- messages ------------------------------------------------------------------------------
    def has_external(self, vid: int, external_id: str) -> bool:
        return bool(external_id) and bool(
            self.db.one("SELECT 1 x FROM conv_messages WHERE conversation_id=? AND external_id=?", (vid, external_id)))

    def add_message(self, vid: int, sender: str, text: str, external_id: str = "", status: str = "ok",
                    error: str = "", meta: dict[str, Any] | None = None) -> int:
        now = time.time()
        mid = self.db.execute("INSERT INTO conv_messages(conversation_id, sender, text, external_id, status, error, meta, "
                              "created_at) VALUES(?,?,?,?,?,?,?,?)",
                              (vid, sender, text, external_id, status, error, _dumps(meta or {}), now))
        if sender in ("customer", "ai", "human"):
            sets = "last_at=?, last_text=?, last_sender=?"
            params: list[Any] = [now, text[:200], sender]
            if sender == "customer":
                sets += ", unread=unread+1, last_customer_at=?"
                params.append(now)
            self.db.execute(f"UPDATE conversations SET {sets} WHERE id=?", (*params, vid))
        return mid

    def messages(self, vid: int, after: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM (SELECT * FROM conv_messages WHERE conversation_id=? AND id>? "
                             "ORDER BY id DESC LIMIT ?) ORDER BY id", (vid, after, limit))
        return [{**r, "meta": _loads(r["meta"], {})} for r in rows]

    def last_message_id(self, vid: int) -> int:
        row = self.db.one("SELECT MAX(id) m FROM conv_messages WHERE conversation_id=?", (vid,))
        return (row or {}).get("m") or 0

    def update_message(self, mid: int, **fields: Any) -> None:
        for k, v in fields.items():
            if k in ("status", "error", "text", "external_id"):
                self.db.execute(f"UPDATE conv_messages SET {k}=? WHERE id=?", (v, mid))

    def count_sent_since(self, vid: int, since: float) -> int:
        row = self.db.one("SELECT COUNT(*) n FROM conv_messages WHERE conversation_id=? AND sender='ai' AND created_at>=?",
                          (vid, since))
        return (row or {"n": 0})["n"]

    def stats(self, days: int = 30) -> dict[str, Any]:
        since = time.time() - days * 86400
        by = {r["sender"]: r["n"] for r in self.db.query(
            "SELECT sender, COUNT(*) n FROM conv_messages WHERE created_at>=? GROUP BY sender", (since,))}
        convs = (self.db.one("SELECT COUNT(*) n FROM conversations WHERE last_at>=?", (since,)) or {"n": 0})["n"]
        customers = (self.db.one("SELECT COUNT(*) n FROM customers WHERE last_seen_at>=?", (since,)) or {"n": 0})["n"]
        return {"days": days, "customer_messages": by.get("customer", 0), "ai_replies": by.get("ai", 0),
                "human_replies": by.get("human", 0), "conversations": convs, "customers": customers, **self.counts()}

    def profile_due(self, quiet_seconds: float, limit: int = 3) -> list[dict[str, Any]]:
        """Customers who talked since their profile was last written and have been quiet a while."""
        now = time.time()
        return self.db.query(
            "SELECT c.id, MAX(v.last_customer_at) last FROM customers c JOIN conversations v ON v.customer_id=c.id "
            "GROUP BY c.id HAVING last > c.profile_at AND last < ? ORDER BY last DESC LIMIT ?", (now - quiet_seconds, limit))
