"""You, reached on your own chat apps: commands in, notifications out, and quiet hours.

- Owner contacts: a chat on a connected customer channel (Zalo, Slack, WhatsApp, Messenger…) that you marked as
  yourself. Messages from it skip the customer bot and go to AgentX with its full brain and tools, like the
  Telegram owner channel. Contacts are picked from real conversations, so a stranger cannot claim to be you.
- Notifications meant to reach you away from the screen go to Telegram and to every owner contact that takes them.
- Quiet hours hold those notifications and send one summary when the quiet time ends. Reminders you set yourself
  still come through unless you turn that off.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from agentx.channels import CHANNELS, ChannelError, Inbound, split_text
from agentx.core.errors import AppError, NotFound
from agentx.services import cards

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.owner")
CONTACTS = "owner.contacts"
QUIET = "notify.quiet"
HELD = "notify.held"
MAX_HELD = 50
RESET = ("/new", "/reset")


def machine_offset_min() -> int:
    off = datetime.now().astimezone().utcoffset() or timedelta(0)
    return int(off.total_seconds() // 60)


def _minutes(hhmm: str) -> int:
    try:
        h, m = (int(x) for x in str(hhmm).split(":", 1))
    except ValueError as exc:
        raise AppError(f"Giờ không hợp lệ: {hhmm} (dạng 22:00)") from exc
    if not (0 <= h < 24 and 0 <= m < 60):
        raise AppError(f"Giờ không hợp lệ: {hhmm}")
    return h * 60 + m


def in_window(start: str, end: str, now_min: int) -> bool:
    """Whether a minute of the day falls in start..end; a window may cross midnight (22:00 to 07:00)."""
    a, b = _minutes(start), _minutes(end)
    if a == b:
        return False
    return a <= now_min < b if a < b else now_min >= a or now_min < b


class OwnerChannels:
    def __init__(self, c: "Container") -> None:
        self.c = c

    # ---- quiet hours ----------------------------------------------------------------------------
    def quiet_conf(self) -> dict[str, Any]:
        conf = {"enabled": False, "start": "22:00", "end": "07:00", "offset_min": machine_offset_min(),
                "reminders": True}
        conf.update(self.c.settings.get(QUIET) or {})
        return conf

    def save_quiet(self, body: dict[str, Any]) -> dict[str, Any]:
        conf = self.quiet_conf()
        for k in ("enabled", "reminders"):
            if k in body:
                conf[k] = bool(body[k])
        for k in ("start", "end"):
            if k in body:
                _minutes(body[k])
                conf[k] = str(body[k])
        if "offset_min" in body:
            off = int(body["offset_min"])
            if not -12 * 60 <= off <= 14 * 60:
                raise AppError("Múi giờ không hợp lệ")
            conf["offset_min"] = off
        self.c.settings.set(QUIET, conf)
        return conf

    def is_quiet(self, now: float | None = None) -> bool:
        conf = self.quiet_conf()
        if not conf["enabled"]:
            return False
        local = datetime.fromtimestamp(now or time.time(), timezone(timedelta(minutes=int(conf["offset_min"]))))
        return in_window(conf["start"], conf["end"], local.hour * 60 + local.minute)

    def held(self) -> list[dict[str, Any]]:
        return list(self.c.settings.get(HELD) or [])

    # ---- notifications out ----------------------------------------------------------------------
    async def push(self, kind: str, title: str, body: str) -> None:
        """Send a notification to your chat apps now, or hold it for the end of quiet hours."""
        if self.is_quiet() and not (kind == "reminder" and self.quiet_conf()["reminders"]):
            held = self.held()[-(MAX_HELD - 1):]
            held.append({"kind": kind, "title": title, "at": time.time()})
            self.c.settings.set(HELD, held)
            return
        await self.broadcast((title + "\n\n" + body).strip())

    async def tick(self) -> None:
        """After quiet hours: one summary of what was held."""
        held = self.held()
        if not held or self.is_quiet():
            return
        self.c.settings.set(HELD, [])
        lines = [f"• {h['title']}" for h in held[-20:]]
        more = f"\n… và {len(held) - 20} thông báo khác" if len(held) > 20 else ""
        await self.broadcast(f"🌙 Trong giờ yên lặng có {len(held)} thông báo:\n" + "\n".join(lines) + more
                             + "\n\nXem đầy đủ trong hộp thông báo của AgentX.")

    async def broadcast(self, text: str) -> int:
        sent = 0
        title, _, rest = text.strip().partition("\n")
        try:
            sent += await self.c.webpush.send_all(title, rest.strip())
        except Exception as exc:  # noqa: BLE001 - the notification box already has it
            log.warning("web push failed: %s", exc)
        tg = self.c.settings.get("channels.telegram") or {}
        if tg.get("enabled") and tg.get("token"):
            for chat_id in tg.get("allowed_chat_ids") or []:
                try:
                    await self.c.telegram.send(int(chat_id), text)
                    sent += 1
                except Exception as exc:  # the notification box already has it
                    log.warning("telegram push failed: %s", exc)
        for contact in self.contacts():
            if not contact.get("notify", True):
                continue
            try:
                await self.send(contact, text)
                sent += 1
            except (ChannelError, AppError, KeyError) as exc:
                log.warning("owner push to %s failed: %s", contact.get("name"), exc)
        return sent

    # ---- owner contacts -------------------------------------------------------------------------
    def contacts(self) -> list[dict[str, Any]]:
        out = []
        for ct in self.c.settings.get(CONTACTS) or []:
            acc = self.c.customers.account(int(ct["account_id"]))
            out.append({**ct, "key": f"{ct['account_id']}:{ct['chat_id']}",
                        "account_name": acc["name"] if acc else "(kênh đã xoá)",
                        "channel": acc["channel"] if acc else "", "account_enabled": bool(acc and acc["enabled"])})
        return out

    def is_owner(self, account_id: int, chat_id: str) -> bool:
        return any(int(ct["account_id"]) == int(account_id) and str(ct["chat_id"]) == str(chat_id)
                   for ct in self.c.settings.get(CONTACTS) or [])

    def add_from_conversation(self, vid: int) -> dict[str, Any]:
        conv = self.c.customers.conversation(vid)
        if not conv:
            raise NotFound("Không tìm thấy cuộc trò chuyện")
        chat_id = str(conv["external_chat_id"])
        if ":" in chat_id or (conv.get("meta") or {}).get("group"):
            raise AppError("Chỉ chọn được chat riêng, không chọn được nhóm")
        if self.is_owner(conv["account_id"], chat_id):
            return self.contact(conv["account_id"], chat_id)
        contacts = list(self.c.settings.get(CONTACTS) or [])
        contacts.append({"account_id": int(conv["account_id"]), "chat_id": chat_id, "notify": True,
                         "name": conv.get("customer_name") or conv.get("title") or chat_id, "added_at": time.time()})
        self.c.settings.set(CONTACTS, contacts)
        self.c.customer_bots.system_note(vid, "Đã đánh dấu là bạn: từ giờ tin nhắn ở đây được AgentX trả lời như "
                                              "trợ lý riêng của bạn, không qua chatbot.")
        self.c.customer_bots.changed(vid)
        return self.contact(conv["account_id"], chat_id)

    def contact(self, account_id: int, chat_id: str) -> dict[str, Any]:
        for ct in self.contacts():
            if ct["key"] == f"{account_id}:{chat_id}":
                return ct
        raise NotFound("Không tìm thấy liên hệ")

    def update(self, key: str, notify: bool) -> dict[str, Any]:
        contacts = list(self.c.settings.get(CONTACTS) or [])
        for ct in contacts:
            if f"{ct['account_id']}:{ct['chat_id']}" == key:
                ct["notify"] = bool(notify)
                self.c.settings.set(CONTACTS, contacts)
                return self.contact(ct["account_id"], ct["chat_id"])
        raise NotFound("Không tìm thấy liên hệ")

    def remove(self, key: str) -> None:
        contacts = [ct for ct in self.c.settings.get(CONTACTS) or [] if f"{ct['account_id']}:{ct['chat_id']}" != key]
        self.c.settings.set(CONTACTS, contacts)
        self.c.settings.set(f"owner.session.{key}", None)

    async def send(self, contact: dict[str, Any], text: str) -> None:
        account = self.c.customers.account(int(contact["account_id"]), secrets=True)
        if not account or not account["enabled"]:
            raise AppError("Kênh đang tắt")
        channel = CHANNELS.get(account["channel"])
        if not channel:
            raise AppError(f"Kênh {account['channel']} không còn hỗ trợ")
        conv = self.c.customers.conversation_for(account["id"], str(contact["chat_id"]))
        meta = (conv or {}).get("meta") or {}
        for part in split_text(text, channel.limit):
            await channel.send(account, str(contact["chat_id"]), part, meta)

    # ---- commands in ----------------------------------------------------------------------------
    async def handle(self, account: dict[str, Any], ev: Inbound) -> None:
        """A message you sent from your own chat app: AgentX answers with the full brain and tools."""
        contact = {"account_id": account["id"], "chat_id": ev.chat_id}
        text = ev.text.strip()
        key = f"owner.session.{account['id']}:{ev.chat_id}"
        sid = self.c.settings.get(key)
        try:
            if text in RESET or not sid or not self.c.chat.get_session(sid):
                name = CHANNELS[account["channel"]].name if account["channel"] in CHANNELS else account["channel"]
                sid = self.c.chat.create_session(self.c.settings.get("active_brain"), title=name)["id"]
                self.c.settings.set(key, sid)
                if text in RESET:
                    await self.send(contact, "Đã bắt đầu cuộc trò chuyện mới.")
                    return
            reply, errors = "", []
            async for event in self.c.chat_service.stream_turn(sid, text, channel=account["channel"]):
                if event["type"] == "final":
                    reply = event["text"]
                elif event["type"] == "error":
                    errors.append(event["message"])
            await self.send(contact, cards.to_text(reply) or ("⚠️ " + "; ".join(errors)) or "(không có câu trả lời)")
        except Exception as exc:  # noqa: BLE001 - tell the owner rather than fail silently
            log.exception("owner message failed")
            self.c.notify("owner", "Không trả lời được tin của bạn", f"{account['name']}: {exc}")
