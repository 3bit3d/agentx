"""Channels the platform calls through a webhook: Messenger, Instagram, Threads and Lark/Feishu.

Each account gets its own webhook address (``/api/public/ch/<hook_key>``) and, for Meta, its own verify token, so
one leaked token never opens another Page.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from typing import Any

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from agentx.channels.base import Channel, ChannelError, Emit, Field, Inbound, http_json

GRAPH = "https://graph.facebook.com/v21.0"
THREADS = "https://graph.threads.net/v1.0"


def meta_signature_ok(app_secret: str, body: bytes, header: str) -> bool:
    if not app_secret or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def meta_challenge(account: dict[str, Any], query: dict[str, str]) -> tuple[int, str]:
    if query.get("hub.mode") == "subscribe" and query.get("hub.verify_token") == account["config"].get("verify_token"):
        return 200, query.get("hub.challenge", "")
    return 403, "verify token không đúng"


class MessengerChannel(Channel):
    id, name, kind, limit, color = "messenger", "Facebook Messenger", "webhook", 2000, "#0866FF"
    window_hours = 24
    fields = [
        Field("page_token", "Page access token", "Meta app › Messenger › Cài đặt API › Tạo token cho Trang"),
        Field("app_secret", "App secret", "Meta app › Cài đặt ứng dụng › Thông tin cơ bản › Khoá bí mật"),
    ]
    setup = [
        "AgentX cần một địa chỉ HTTPS công khai (Cloudflare Tunnel, ngrok…). Điền địa chỉ đó vào ô \"Địa chỉ công khai\" phía trên.",
        "Vào developers.facebook.com, tạo ứng dụng loại Doanh nghiệp, thêm sản phẩm Messenger.",
        "Kết nối Trang, tạo Page access token và dán vào đây cùng App secret.",
        "Webhook: dán Callback URL và Verify token AgentX hiện sau khi lưu, đăng ký messages, messaging_postbacks, message_echoes.",
        "Chuyển ứng dụng sang chế độ Live để khách ngoài nhắn được.",
        "Messenger chỉ cho trả lời trong 24 giờ kể từ tin cuối của khách; quá hạn AgentX giữ lại và báo bạn.",
    ]

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        page = await http_json("GET", f"{GRAPH}/me", params={"fields": "id,name", "access_token": secrets.get("page_token", "")})
        if not secrets.get("app_secret"):
            raise ChannelError("Thiếu App secret: AgentX cần nó để kiểm tra tin đến đúng là từ Facebook")
        return {"page_id": page.get("id", ""), "display": page.get("name", "")}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        msg = await http_json("POST", f"{GRAPH}/me/messages", params={"access_token": account["secrets"]["page_token"]},
                              json={"recipient": {"id": chat_id}, "messaging_type": "RESPONSE",
                                    "message": {"text": text, "metadata": "agentx"}})
        return str(msg.get("message_id", ""))

    @staticmethod
    def parse(payload: dict[str, Any]) -> list[Inbound]:
        out = []
        for entry in payload.get("entry") or []:
            for m in entry.get("messaging") or []:
                msg = m.get("message") or {}
                text = (msg.get("text") or "").strip()
                if not text and m.get("postback"):
                    text = (m["postback"].get("title") or m["postback"].get("payload") or "").strip()
                if not text:
                    continue
                if msg.get("is_echo"):
                    if msg.get("metadata") == "agentx":
                        continue  # our own reply coming back
                    # a Page admin answered from Meta Business Suite: the bot steps aside
                    out.append(Inbound(str(m["recipient"]["id"]), str(m["recipient"]["id"]), text, "",
                                       msg.get("mid", ""), staff=True))
                    continue
                out.append(Inbound(str(m["sender"]["id"]), str(m["sender"]["id"]), text, "", msg.get("mid", "")))
        return out

    async def webhook(self, account: dict[str, Any], method: str, headers: dict[str, str], query: dict[str, str],
                      body: bytes, emit: Emit) -> tuple[int, str | dict[str, Any]]:
        if method == "GET":
            return meta_challenge(account, query)
        if not meta_signature_ok(account["secrets"].get("app_secret", ""), body, headers.get("x-hub-signature-256", "")):
            return 403, "chữ ký không đúng"
        for ev in self.parse(json.loads(body or b"{}")):
            if not ev.staff:
                ev.user_name = await self._name(account, ev.user_id)
            await emit(ev)
        return 200, "EVENT_RECEIVED"

    async def _name(self, account: dict[str, Any], psid: str) -> str:
        try:
            p = await http_json("GET", f"{GRAPH}/{psid}", params={"fields": "first_name,last_name",
                                                                  "access_token": account["secrets"]["page_token"]})
            return " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x)
        except ChannelError:
            return ""


class InstagramChannel(MessengerChannel):
    """Instagram Direct of a professional account linked to a Facebook Page, through the same Meta app as Messenger.

    The webhook payload has the same shape as Messenger's (``object: "instagram"``); replies go out with the Page
    token. Like Messenger, only 24 hours after the customer's last message.
    """
    id, name, kind, limit, color = "instagram", "Instagram", "webhook", 1000, "#E1306C"
    fields = [
        Field("page_token", "Page access token", "Token của Trang Facebook đã liên kết với tài khoản Instagram, "
                                                 "quyền instagram_basic, instagram_manage_messages, pages_messaging"),
        Field("app_secret", "App secret", "Meta app › Cài đặt ứng dụng › Thông tin cơ bản › Khoá bí mật"),
    ]
    setup = [
        "AgentX cần một địa chỉ HTTPS công khai (Cloudflare Tunnel, ngrok…). Điền địa chỉ đó vào ô \"Địa chỉ công khai\" phía trên.",
        "Tài khoản Instagram phải là tài khoản chuyên nghiệp (Doanh nghiệp hoặc Nhà sáng tạo) và liên kết với một Trang Facebook.",
        "Trong ứng dụng Instagram: Cài đặt › Tin nhắn › Công cụ kết nối, bật \"Cho phép truy cập tin nhắn\".",
        "Vào developers.facebook.com, ứng dụng loại Doanh nghiệp, thêm sản phẩm Messenger và phần Instagram trong đó.",
        "Tạo Page access token cho Trang đã liên kết, dán vào đây cùng App secret.",
        "Webhook (đối tượng Instagram): dán Callback URL và Verify token AgentX hiện sau khi lưu, đăng ký messages, messaging_postbacks.",
        "Instagram chỉ cho trả lời trong 24 giờ kể từ tin cuối của khách.",
    ]

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        page = await http_json("GET", f"{GRAPH}/me", params={
            "fields": "id,name,instagram_business_account{id,username}", "access_token": secrets.get("page_token", "")})
        ig = page.get("instagram_business_account") or {}
        if not ig.get("id"):
            raise ChannelError(f"Trang {page.get('name', '')} chưa liên kết tài khoản Instagram chuyên nghiệp")
        if not secrets.get("app_secret"):
            raise ChannelError("Thiếu App secret: AgentX cần nó để kiểm tra tin đến đúng là từ Meta")
        return {"page_id": page.get("id", ""), "ig_id": ig["id"],
                "display": "@" + ig["username"] if ig.get("username") else page.get("name", "")}

    def __init__(self) -> None:
        # our own replies, to spot their echoes: Instagram has no metadata field, and the echo can arrive before
        # the send call returns its id, so the text is remembered before sending
        self._sent: dict[tuple[str, str], float] = {}

    def _remember(self, chat_id: str, text: str) -> None:
        now = time.time()
        self._sent = {k: v for k, v in self._sent.items() if now - v < 600}
        self._sent[(chat_id, text.strip())] = now

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        self._remember(chat_id, text)
        msg = await http_json("POST", f"{GRAPH}/me/messages", params={"access_token": account["secrets"]["page_token"]},
                              json={"recipient": {"id": chat_id}, "message": {"text": text}})
        return str(msg.get("message_id", ""))

    def parse(self, payload: dict[str, Any]) -> list[Inbound]:  # type: ignore[override]
        out = []
        for ev in MessengerChannel.parse(payload):
            if ev.staff and self._sent.pop((ev.chat_id, ev.text), None):
                continue  # our own reply coming back
            out.append(ev)
        return out

    async def _name(self, account: dict[str, Any], igsid: str) -> str:
        try:
            p = await http_json("GET", f"{GRAPH}/{igsid}", params={"fields": "name,username",
                                                                   "access_token": account["secrets"]["page_token"]})
            return p.get("name") or (f"@{p['username']}" if p.get("username") else "")
        except ChannelError:
            return ""


class ThreadsChannel(Channel):
    id, name, kind, limit, color = "threads", "Threads", "webhook", 500, "#101010"
    fields = [
        Field("access_token", "Threads access token", "Token dài hạn của tài khoản Threads, quyền threads_basic, "
              "threads_read_replies, threads_manage_replies"),
        Field("app_secret", "App secret", "Meta app › Cài đặt ứng dụng › Thông tin cơ bản"),
    ]
    setup = [
        "Cần địa chỉ HTTPS công khai như Messenger.",
        "Tạo ứng dụng Meta có sản phẩm Threads API, cấp các quyền threads_basic, threads_read_replies, threads_manage_replies.",
        "Tạo access token dài hạn cho tài khoản Threads và dán vào đây cùng App secret.",
        "Webhook của Threads: dán Callback URL và Verify token sau khi lưu, đăng ký trường replies.",
        "Bot trả lời công khai dưới bình luận (Threads không có tin nhắn riêng), tối đa 500 ký tự.",
    ]

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        me = await http_json("GET", f"{THREADS}/me", params={"fields": "id,username",
                                                             "access_token": secrets.get("access_token", "")})
        if not secrets.get("app_secret"):
            raise ChannelError("Thiếu App secret")
        return {"user_id": me.get("id", ""), "username": me.get("username", ""), "display": "@" + me.get("username", "")}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        token = account["secrets"]["access_token"]
        uid = account["config"].get("user_id") or "me"
        target = meta.get("reply_to")
        if not target:
            raise ChannelError("Không biết trả lời vào bình luận nào")
        made = await http_json("POST", f"{THREADS}/{uid}/threads",
                               params={"media_type": "TEXT", "text": text, "reply_to_id": target, "access_token": token})
        done = await http_json("POST", f"{THREADS}/{uid}/threads_publish",
                               params={"creation_id": made["id"], "access_token": token})
        return str(done.get("id", ""))

    @staticmethod
    def parse(payload: dict[str, Any], own_username: str) -> list[Inbound]:
        out = []
        for entry in payload.get("entry") or [payload]:
            for change in entry.get("changes") or entry.get("values") or []:
                v = change.get("value") or {}
                if change.get("field", "replies") != "replies" or not v.get("text"):
                    continue
                user = v.get("username", "")
                if user and user == own_username:
                    continue
                root = (v.get("root_post") or {}).get("id") or (v.get("replied_to") or {}).get("id") or v.get("id")
                out.append(Inbound(f"{root}:{user}", user, v["text"].strip(), "@" + user, str(v.get("id", "")),
                                   title="Threads", meta={"reply_to": v.get("id")}))
        return out

    async def webhook(self, account: dict[str, Any], method: str, headers: dict[str, str], query: dict[str, str],
                      body: bytes, emit: Emit) -> tuple[int, str | dict[str, Any]]:
        if method == "GET":
            return meta_challenge(account, query)
        if not meta_signature_ok(account["secrets"].get("app_secret", ""), body, headers.get("x-hub-signature-256", "")):
            return 403, "chữ ký không đúng"
        for ev in self.parse(json.loads(body or b"{}"), account["config"].get("username", "")):
            await emit(ev)
        return 200, "ok"


def lark_decrypt(encrypt_key: str, data: str) -> dict[str, Any]:
    raw = base64.b64decode(data)
    key = hashlib.sha256(encrypt_key.encode()).digest()
    dec = Cipher(algorithms.AES(key), modes.CBC(raw[:16])).decryptor()
    plain = dec.update(raw[16:]) + dec.finalize()
    plain = plain[: -plain[-1]] if plain and plain[-1] <= 16 else plain
    return json.loads(plain.decode("utf-8"))


class LarkChannel(Channel):
    id, name, kind, limit, color = "lark", "Lark / Feishu", "webhook", 4000, "#3370FF"
    fields = [
        Field("app_id", "App ID", "Developer console › Credentials & Basic Info (cli_…)", secret=False),
        Field("app_secret", "App secret", "Cùng trang với App ID"),
        Field("verification_token", "Verification token", "Events & Callbacks › Encryption Strategy", required=False),
        Field("encrypt_key", "Encrypt key", "Cùng trang; để trống nếu không bật mã hoá", required=False),
        Field("cloud", "Máy chủ", "Lark (quốc tế) hay Feishu (Trung Quốc)", secret=False, options=["lark", "feishu"]),
    ]
    setup = [
        "Cần địa chỉ HTTPS công khai như Messenger.",
        "Vào open.larksuite.com (hoặc open.feishu.cn), tạo Custom App, bật tính năng Bot.",
        "Cấp quyền im:message, im:message:send_as_bot, im:message.group_at_msg:readonly, im:message.p2p_msg:readonly.",
        "Events & Callbacks: chọn gửi tới Request URL, dán Callback URL AgentX hiện sau khi lưu, thêm sự kiện im.message.receive_v1.",
        "Tạo phiên bản và phát hành app. Trong nhóm, bot chỉ trả lời khi được nhắc (@bot).",
    ]
    _tokens: dict[str, tuple[str, float]] = {}

    def _base(self, cloud: str) -> str:
        return "https://open.feishu.cn" if cloud == "feishu" else "https://open.larksuite.com"

    async def _tenant_token(self, secrets: dict[str, str], cloud: str) -> str:
        cached = self._tokens.get(secrets.get("app_id", ""))
        if cached and cached[1] > time.time() + 60:
            return cached[0]
        data = await http_json("POST", f"{self._base(cloud)}/open-apis/auth/v3/tenant_access_token/internal",
                               json={"app_id": secrets.get("app_id", ""), "app_secret": secrets.get("app_secret", "")})
        if data.get("code"):
            raise ChannelError(f"Lark: {data.get('msg')}")
        self._tokens[secrets.get("app_id", "")] = (data["tenant_access_token"], time.time() + data.get("expire", 3600))
        return data["tenant_access_token"]

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        cloud = secrets.get("cloud") or config.get("cloud") or "lark"
        token = await self._tenant_token(secrets, cloud)
        info = await http_json("GET", f"{self._base(cloud)}/open-apis/bot/v3/info", headers={"Authorization": f"Bearer {token}"})
        bot = info.get("bot") or {}
        return {"bot_open_id": bot.get("open_id", ""), "display": bot.get("app_name", ""), "cloud": cloud}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        cloud = account["config"].get("cloud", "lark")
        token = await self._tenant_token({**account["config"], **account["secrets"]}, cloud)
        data = await http_json("POST", f"{self._base(cloud)}/open-apis/im/v1/messages", params={"receive_id_type": "chat_id"},
                               headers={"Authorization": f"Bearer {token}"},
                               json={"receive_id": chat_id.split(":")[0], "msg_type": "text",
                                     "content": json.dumps({"text": text}, ensure_ascii=False)})
        if data.get("code"):
            raise ChannelError(f"Lark: {data.get('msg')}")
        return str((data.get("data") or {}).get("message_id", ""))

    @staticmethod
    def parse(payload: dict[str, Any], bot_open_id: str) -> Inbound | None:
        if (payload.get("header") or {}).get("event_type") != "im.message.receive_v1":
            return None
        ev = payload.get("event") or {}
        msg = ev.get("message") or {}
        sender = ev.get("sender") or {}
        if sender.get("sender_type") == "app" or msg.get("message_type") != "text":
            return None
        try:
            text = json.loads(msg.get("content") or "{}").get("text", "")
        except ValueError:
            return None
        user = (sender.get("sender_id") or {}).get("open_id", "")
        if msg.get("chat_type") == "p2p":
            return Inbound(msg["chat_id"], user, text.strip(), "", msg.get("message_id", ""))
        mentioned = [m for m in msg.get("mentions") or [] if (m.get("id") or {}).get("open_id") == bot_open_id]
        if not mentioned:
            return None
        for m in msg.get("mentions") or []:
            text = text.replace(m.get("key", "\0"), "")
        return Inbound(f"{msg['chat_id']}:{user}", user, re.sub(r"\s+", " ", text).strip(), "", msg.get("message_id", ""))

    async def webhook(self, account: dict[str, Any], method: str, headers: dict[str, str], query: dict[str, str],
                      body: bytes, emit: Emit) -> tuple[int, str | dict[str, Any]]:
        if method != "POST":
            return 405, "chỉ nhận POST"
        payload = json.loads(body or b"{}")
        secrets = account["secrets"]
        if "encrypt" in payload:
            if not secrets.get("encrypt_key"):
                return 400, "tin đến đã mã hoá nhưng chưa có Encrypt key"
            payload = lark_decrypt(secrets["encrypt_key"], payload["encrypt"])
        token = payload.get("token") or (payload.get("header") or {}).get("token", "")
        if secrets.get("verification_token") and token != secrets["verification_token"]:
            return 403, "verification token không đúng"
        if payload.get("type") == "url_verification":
            return 200, {"challenge": payload.get("challenge", "")}
        ev = self.parse(payload, account["config"].get("bot_open_id", ""))
        if ev and ev.text:
            await emit(ev)
        return 200, {"ok": True}
