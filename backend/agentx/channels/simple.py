"""Channels that need no public address: the website widget, Telegram (long polling), Discord (gateway) and
Slack (Socket Mode)."""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Callable

import websockets

from agentx.channels.base import Channel, ChannelError, Emit, Field, Inbound, http_json


class WebChannel(Channel):
    id, name, kind, limit, color = "web", "Website", "web", 4000, "#4680FF"
    fields = [
        Field("title", "Tiêu đề khung chat", "Hiện ở đầu khung chat, ví dụ: Hỏi đáp cùng cửa hàng", secret=False, required=False),
        Field("color", "Màu chủ đạo", "Mã màu, ví dụ #4680FF", secret=False, required=False),
    ]
    setup = [
        "Tạo kênh, rồi chép đoạn mã nhúng vào trang web của bạn, ngay trước thẻ </body>.",
        "Khách bấm bong bóng chat ở góc phải dưới để nhắn. Bạn cũng có thể gửi thẳng link trang chat cho khách.",
        "AgentX phải truy cập được từ máy của khách: mở qua đường hầm (Cloudflare Tunnel, ngrok) hoặc máy chủ có tên miền.",
    ]

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        return ""  # the visitor's page polls AgentX for new messages


class TelegramChannel(Channel):
    id, name, kind, limit, color = "telegram", "Telegram", "listen", 4000, "#229ED9"
    fields = [Field("token", "Bot token", "Lấy từ @BotFather. Dùng một bot riêng, khác bot bạn dùng để nói chuyện với AgentX.")]
    setup = [
        "Mở @BotFather trong Telegram, gõ /newbot và đặt tên cho bot bán hàng.",
        "Dán token BotFather gửi lại vào đây.",
        "Trong nhóm, bot chỉ trả lời khi được nhắc tên (@tên_bot). Tin nhắn riêng luôn được trả lời.",
    ]
    API = "https://api.telegram.org/bot{token}/{method}"

    async def call(self, token: str, method: str, **params: Any) -> Any:
        data = await http_json("POST", self.API.format(token=token, method=method), json=params, ok_key="ok")
        return data["result"]

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        me = await self.call(secrets.get("token", ""), "getMe")
        return {"username": me.get("username", ""), "display": "@" + me.get("username", "")}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        params: dict[str, Any] = {"chat_id": chat_id.split(":")[0], "text": text}
        if meta.get("reply_to"):
            params["reply_parameters"] = {"message_id": int(meta["reply_to"]), "allow_sending_without_reply": True}
        msg = await self.call(account["secrets"]["token"], "sendMessage", **params)
        return str(msg.get("message_id", ""))

    @staticmethod
    def parse(msg: dict[str, Any], username: str) -> Inbound | None:
        text = (msg.get("text") or msg.get("caption") or "").strip()
        user = msg.get("from") or {}
        chat = msg.get("chat") or {}
        if not text or user.get("is_bot"):
            return None
        name = " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x) or user.get("username", "")
        if chat.get("type") == "private":
            return Inbound(str(chat["id"]), str(user.get("id")), text, name, str(msg.get("message_id", "")))
        mention = f"@{username}".lower()
        replied_bot = ((msg.get("reply_to_message") or {}).get("from") or {}).get("username", "").lower() == username.lower()
        if not username or (mention not in text.lower() and not replied_bot):
            return None
        text = re.sub(re.escape(mention), "", text, flags=re.I).strip()
        # one conversation per person in a group, replies go back into the group as answers to them
        return Inbound(f"{chat['id']}:{user.get('id')}", str(user.get("id")), text, name, str(msg.get("message_id", "")),
                       title=chat.get("title", ""), meta={"reply_to": msg.get("message_id")})

    async def listen(self, account: dict[str, Any], emit: Emit, set_status: Callable[[str], None]) -> None:
        token = account["secrets"].get("token", "")
        username = (await self.verify(account["secrets"], account["config"]))["username"]
        offset = 0
        while True:
            updates = await http_json("POST", self.API.format(token=token, method="getUpdates"), ok_key="ok",
                                      json={"offset": offset, "timeout": 25, "allowed_updates": ["message"]})
            set_status("connected")
            for u in updates["result"]:
                offset = u["update_id"] + 1
                ev = self.parse(u.get("message") or {}, username)
                if ev:
                    await emit(ev)


class DiscordChannel(Channel):
    id, name, kind, limit, color = "discord", "Discord", "listen", 2000, "#5865F2"
    fields = [Field("token", "Bot token", "Discord Developer Portal › Bot › Reset Token")]
    setup = [
        "Vào discord.com/developers/applications, tạo New Application, mở mục Bot.",
        "Bật Message Content Intent, rồi Reset Token và dán token vào đây.",
        "Mục OAuth2 › URL Generator: chọn bot, quyền Send Messages và Read Message History, mở link để mời bot vào server.",
        "Tin nhắn riêng luôn được trả lời; trong kênh của server, bot chỉ trả lời khi được nhắc (@bot).",
    ]
    API = "https://discord.com/api/v10"
    INTENTS = (1 << 9) | (1 << 12) | (1 << 15)  # guild messages, direct messages, message content

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bot {token}", "User-Agent": "AgentX (local, 1.0)"}

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        me = await http_json("GET", f"{self.API}/users/@me", headers=self._headers(secrets.get("token", "")))
        return {"bot_user_id": me.get("id", ""), "display": me.get("username", "")}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        body: dict[str, Any] = {"content": text, "allowed_mentions": {"parse": []}}
        if meta.get("reply_to"):
            body["message_reference"] = {"message_id": meta["reply_to"], "fail_if_not_exists": False}
        msg = await http_json("POST", f"{self.API}/channels/{chat_id.split(':')[0]}/messages",
                              headers=self._headers(account["secrets"]["token"]), json=body)
        return str(msg.get("id", ""))

    @staticmethod
    def parse(d: dict[str, Any], bot_id: str) -> Inbound | None:
        author = d.get("author") or {}
        text = (d.get("content") or "").strip()
        if not text or author.get("bot") or author.get("id") == bot_id:
            return None
        name = author.get("global_name") or author.get("username", "")
        if not d.get("guild_id"):
            return Inbound(str(d["channel_id"]), str(author.get("id")), text, name, str(d.get("id", "")))
        if not any(m.get("id") == bot_id for m in d.get("mentions") or []):
            return None
        text = re.sub(rf"<@!?{bot_id}>", "", text).strip()
        return Inbound(f"{d['channel_id']}:{author.get('id')}", str(author.get("id")), text, name, str(d.get("id", "")),
                       meta={"reply_to": d.get("id")})

    async def listen(self, account: dict[str, Any], emit: Emit, set_status: Callable[[str], None]) -> None:
        token = account["secrets"].get("token", "")
        bot_id = (await self.verify(account["secrets"], account["config"]))["bot_user_id"]
        async with websockets.connect("wss://gateway.discord.gg/?v=10&encoding=json", max_size=2 ** 23) as ws:
            hello = json.loads(await ws.recv())
            interval = hello["d"]["heartbeat_interval"] / 1000
            seq: list[int | None] = [None]

            async def beat() -> None:
                while True:
                    await asyncio.sleep(interval)
                    await ws.send(json.dumps({"op": 1, "d": seq[0]}))

            await ws.send(json.dumps({"op": 2, "d": {"token": token, "intents": self.INTENTS,
                                                     "properties": {"os": "windows", "browser": "agentx", "device": "agentx"}}}))
            heart = asyncio.create_task(beat())
            try:
                async for raw in ws:
                    msg = json.loads(raw)
                    if msg.get("s") is not None:
                        seq[0] = msg["s"]
                    op, kind = msg.get("op"), msg.get("t")
                    if op in (7, 9):  # reconnect / invalid session: the supervisor starts a fresh connection
                        raise ChannelError("Discord yêu cầu kết nối lại")
                    if op == 1:
                        await ws.send(json.dumps({"op": 1, "d": seq[0]}))
                    if kind == "READY":
                        set_status("connected")
                    elif kind == "MESSAGE_CREATE":
                        ev = self.parse(msg["d"], bot_id)
                        if ev:
                            await emit(ev)
            finally:
                heart.cancel()
        raise ChannelError("Discord đóng kết nối")


class SlackChannel(Channel):
    id, name, kind, limit, color = "slack", "Slack", "listen", 3500, "#4A154B"
    fields = [
        Field("bot_token", "Bot token (xoxb-…)", "OAuth & Permissions › Bot User OAuth Token"),
        Field("app_token", "App token (xapp-…)", "Basic Information › App-Level Tokens, quyền connections:write"),
    ]
    setup = [
        "Vào api.slack.com/apps, tạo app mới (From scratch) cho workspace của bạn.",
        "Bật Socket Mode và tạo App-Level Token với quyền connections:write (xapp-…).",
        "OAuth & Permissions: thêm quyền chat:write, im:history, app_mentions:read, users:read; cài app vào workspace để lấy xoxb-….",
        "Event Subscriptions: bật và đăng ký sự kiện message.im và app_mention. App Home: bật Messages Tab.",
        "Dùng app riêng cho khách, đừng dùng chung app quản trị.",
    ]
    API = "https://slack.com/api"

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        bot = secrets.get("bot_token", "")
        app = secrets.get("app_token", "")
        if not bot.startswith("xoxb-") or not app.startswith("xapp-"):
            raise ChannelError("Cần bot token bắt đầu bằng xoxb- và app token bắt đầu bằng xapp-")
        me = await http_json("POST", f"{self.API}/auth.test", headers={"Authorization": f"Bearer {bot}"}, ok_key="ok")
        await http_json("POST", f"{self.API}/apps.connections.open", headers={"Authorization": f"Bearer {app}"}, ok_key="ok")
        return {"bot_user_id": me.get("user_id", ""), "display": f"{me.get('user', '')} · {me.get('team', '')}"}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        channel, _, thread = chat_id.partition(":")
        body: dict[str, Any] = {"channel": channel, "text": text}
        if thread:
            body["thread_ts"] = thread
        msg = await http_json("POST", f"{self.API}/chat.postMessage", ok_key="ok", json=body,
                              headers={"Authorization": f"Bearer {account['secrets']['bot_token']}"})
        return str(msg.get("ts", ""))

    @staticmethod
    def parse(event: dict[str, Any], bot_user: str) -> Inbound | None:
        if event.get("bot_id") or event.get("subtype") or event.get("user") in ("", None, bot_user):
            return None
        text = re.sub(rf"<@{bot_user}>", "", event.get("text") or "").strip()
        if not text:
            return None
        if event.get("type") == "message" and event.get("channel_type") == "im":
            return Inbound(event["channel"], event["user"], text, "", event.get("ts", ""))
        if event.get("type") == "app_mention":
            thread = event.get("thread_ts") or event.get("ts", "")
            return Inbound(f"{event['channel']}:{thread}", event["user"], text, "", event.get("ts", ""))
        return None

    async def listen(self, account: dict[str, Any], emit: Emit, set_status: Callable[[str], None]) -> None:
        secrets = account["secrets"]
        bot_user = (await self.verify(secrets, account["config"]))["bot_user_id"]
        names: dict[str, str] = {}
        opened = await http_json("POST", f"{self.API}/apps.connections.open", ok_key="ok",
                                 headers={"Authorization": f"Bearer {secrets['app_token']}"})
        async with websockets.connect(opened["url"], max_size=2 ** 23) as ws:
            async for raw in ws:
                msg = json.loads(raw)
                if msg.get("type") == "hello":
                    set_status("connected")
                elif msg.get("type") == "disconnect":
                    break
                if msg.get("envelope_id"):
                    await ws.send(json.dumps({"envelope_id": msg["envelope_id"]}))
                if msg.get("type") != "events_api":
                    continue
                ev = self.parse((msg.get("payload") or {}).get("event") or {}, bot_user)
                if not ev:
                    continue
                if ev.user_id not in names:
                    try:
                        info = await http_json("GET", f"{self.API}/users.info", params={"user": ev.user_id}, ok_key="ok",
                                               headers={"Authorization": f"Bearer {secrets['bot_token']}"})
                        prof = info["user"].get("profile") or {}
                        names[ev.user_id] = prof.get("display_name") or prof.get("real_name") or ""
                    except ChannelError:
                        names[ev.user_id] = ""
                ev.user_name = names[ev.user_id]
                await emit(ev)
        raise ChannelError("Slack đóng kết nối")
