"""Zalo, the chat app most Vietnamese customers use. Two official doors, each its own channel:

- **Zalo Bot** (``zalo_bot``): a bot account made in Zalo Bot Manager (bot.zaloplatforms.com). Its API copies the
  Telegram Bot API, so it listens by long polling and needs no public address. People find the bot and write to it.
- **Zalo OA** (``zalo_oa``): the business's Official Account, the page customers follow. Zalo calls a webhook, so it
  needs a public HTTPS address, and its tokens rotate on every refresh.

Reading the owner's personal Zalo account is a third, unofficial door with its own module (``zalo_personal``).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import time
from typing import Any, Callable

import httpx

from agentx.channels.base import Channel, ChannelError, Emit, Field, Inbound, Recent, http_json, persist_secrets

# ---- Zalo Bot ------------------------------------------------------------------------------------
BOT_API = "https://bot-api.zaloplatforms.com/bot{token}/{method}"
# getUpdates answers ok=false "Request timeout" when nobody wrote during the wait: that is an idle round, not a fault
IDLE = ("request timeout", "timeout", "no update", "no new update", "empty")
NOTICE = {
    "message.image.received": "[Khách gửi một ảnh]",
    "message.voice.received": "[Khách gửi một tin nhắn thoại]",
    "message.unsupported.received": "[Khách gửi một nội dung Zalo không chuyển qua bot, ví dụ file]",
}


def _idle(d: dict[str, Any]) -> bool:
    if d.get("error_code") in (408, 504):
        return True
    text = str(d.get("description") or "").lower()
    return any(x in text for x in IDLE)


def zalo_bot_events(data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """(event name, message) pairs from a getUpdates answer or a webhook body. Zalo documents only the webhook shape
    (``result`` is one event), so a list of events, or a list under a few likely keys, is accepted too."""
    res = data.get("result", data)
    items: list[Any] = []
    if isinstance(res, dict):
        if res.get("message") or res.get("event_name"):
            items = [res]
        else:
            items = next((res[k] for k in ("updates", "messages", "events", "data") if isinstance(res.get(k), list)), [])
    elif isinstance(res, list):
        items = res
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        msg = it.get("message") if isinstance(it.get("message"), dict) else (it if it.get("message_id") else None)
        if msg:
            out.append((str(it.get("event_name") or "message.text.received"), msg))
    return out


class ZaloBotChannel(Channel):
    id, name, kind, limit, color = "zalo_bot", "Zalo Bot", "listen", 1900, "#0068FF"
    fields = [Field("token", "Bot token", "Zalo Bot Manager › bot của bạn › Token. Dạng 1234567890:AbC…")]
    setup = [
        "Mở Zalo, tìm \"Zalo Bot Manager\" (hoặc vào bot.zaloplatforms.com) và tạo một bot mới. Tên bot phải bắt đầu bằng \"Bot\".",
        "Chép Bot token Zalo gửi cho bạn và dán vào đây.",
        "Khách tìm bot trong Zalo và nhắn riêng cho bot. Không cần địa chỉ công khai: AgentX tự hỏi Zalo tin mới.",
        "Trong nhóm (nếu gói bot cho vào nhóm), bot chỉ trả lời khi được gọi đúng tên.",
        "Zalo không cho sửa hay xoá tin đã gửi, và mỗi tin tối đa 2000 ký tự; câu trả lời dài được chia thành nhiều tin.",
    ]

    def __init__(self) -> None:
        self._recent: dict[int, Recent] = {}

    @staticmethod
    async def call(token: str, method: str, wait: float = 30, **params: Any) -> dict[str, Any]:
        """One Bot API call; always a dict, network failures included (as ok=false with ``network``).
        ``wait`` is how long AgentX waits for the answer; ``timeout`` in ``params`` is Zalo's long-poll time."""
        try:
            async with httpx.AsyncClient(timeout=wait) as client:
                r = await client.post(BOT_API.format(token=token, method=method), json=params)
            try:
                return r.json() or {}
            except ValueError:
                return {"ok": False, "description": f"HTTP {r.status_code}", "error_code": r.status_code}
        except httpx.HTTPError as exc:
            return {"ok": False, "description": f"Không gọi được Zalo: {exc}", "network": True}

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        token = secrets.get("token", "").strip()
        if not re.fullmatch(r"\d+:[\w-]+", token):
            raise ChannelError("Token Zalo Bot có dạng <số>:<chuỗi>, ví dụ 1234567890:AbCdEf…")
        d = await self.call(token, "getMe")
        me = d.get("result") or {}
        if not d.get("ok") or not me.get("id"):
            raise ChannelError(str(d.get("description") or "token không đúng hoặc bot đã bị xoá"))
        name = str(me.get("display_name") or me.get("account_name") or "")
        return {"bot_id": str(me["id"]), "bot_name": name, "account_name": str(me.get("account_name") or ""),
                "display": name}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        d = await self.call(account["secrets"]["token"], "sendMessage", chat_id=chat_id.split(":")[0], text=text)
        if not d.get("ok"):
            raise ChannelError(str(d.get("description") or "Zalo không nhận tin"))
        return str((d.get("result") or {}).get("message_id", ""))

    @staticmethod
    def parse(event: str, msg: dict[str, Any], names: list[str]) -> Inbound | None:
        """One Zalo event as an inbox message. In a group only a message that calls the bot by name counts."""
        user = msg.get("from") or {}
        chat = msg.get("chat") or {}
        if user.get("is_bot"):
            return None
        text = str(msg.get("text") or msg.get("caption") or "").strip()
        if not text:
            if event == "message.sticker.received":
                return None
            text = NOTICE.get(event, "")
        if not text:
            return None
        uid = str(user.get("id") or "")
        chat_id = str(chat.get("id") or uid)
        name = str(user.get("display_name") or "")
        mid = str(msg.get("message_id") or "")
        kind = str(chat.get("chat_type") or chat.get("type") or "").upper()
        private = kind in ("PRIVATE", "USER") or (kind not in ("GROUP", "GROUP_CHAT") and chat_id in ("", uid))
        if private:
            return Inbound(chat_id or uid, uid, text, name, mid)
        called = [n for n in names if n and re.search(re.escape(n) + r"(?![\wÀ-ỹ])", text, re.I)]
        if not called:
            return None
        for n in called:
            text = re.sub("@? ?" + re.escape(n), "", text, flags=re.I).strip()
        return Inbound(f"{chat_id}:{uid}", uid, text or "(gọi bot)", name, mid, title=str(chat.get("name") or ""))

    async def listen(self, account: dict[str, Any], emit: Emit, set_status: Callable[[str], None]) -> None:
        token = account["secrets"].get("token", "")
        facts = await self.verify(account["secrets"], account["config"])
        names = [facts["account_name"], facts["bot_name"]]
        names += ["Bot " + n for n in names if n and not n.lower().startswith("bot ")]
        recent = self._recent.setdefault(int(account.get("id") or 0), Recent())
        await self.call(token, "deleteWebhook")  # a set webhook would swallow every update
        # messages left from before the channel was switched on are dropped, not answered hours late
        for _, msg in zalo_bot_events(await self.call(token, "getUpdates", wait=10, timeout=1)):
            recent.seen(str(msg.get("message_id") or ""))
        set_status("connected")
        failures = 0
        while True:
            started = time.monotonic()
            d = await self.call(token, "getUpdates", wait=40, timeout=25)
            if not d.get("ok"):
                if _idle(d) and not d.get("network"):
                    failures = 0
                    set_status("connected")
                    if time.monotonic() - started < 5:
                        await asyncio.sleep(2)  # Zalo answered at once instead of holding the poll: do not hammer it
                    continue
                if d.get("error_code") in (401, 403, 404):
                    raise ChannelError(str(d.get("description") or "token không còn dùng được"))
                failures += 1
                if failures >= 3:
                    raise ChannelError(str(d.get("description") or "getUpdates lỗi"))
                await asyncio.sleep(60 if d.get("error_code") == 429 else 5)
                continue
            failures = 0
            set_status("connected")
            for event, msg in zalo_bot_events(d):
                if recent.seen(str(msg.get("message_id") or "")):
                    continue
                ev = self.parse(event, msg, names)
                if ev:
                    await emit(ev)


# ---- Zalo OA -------------------------------------------------------------------------------------
OAUTH = "https://oauth.zaloapp.com/v4/oa/access_token"
OPENAPI = "https://openapi.zalo.me"
OA_ERRORS = {
    -216: "access token không hợp lệ; AgentX đã thử làm mới, nếu vẫn lỗi hãy tạo refresh token mới",
    -124: "access token đã hết hạn",
    -213: "người này chưa quan tâm OA hoặc đã bỏ quan tâm",
    -230: "khách đã lâu không nhắn cho OA nên Zalo không cho gửi tin tư vấn; khách nhắn lại là trả lời được",
    -224: "gói dịch vụ của OA chưa cho dùng tính năng này qua API (xem gói ở oa.zalo.me)",
    -14029: "app trên developers.zalo.me chưa được duyệt hoặc chưa được cấp quyền cho OA này",
    -201: "tham số sai, thường là user id không thuộc OA này",
    -32: "vượt hạn mức gọi API của Zalo, thử lại sau",
}
OA_NOTICE = {"image": "[Khách gửi một ảnh]", "gif": "[Khách gửi một ảnh động]", "sticker": "",
             "file": "[Khách gửi một file]", "audio": "[Khách gửi một tin nhắn thoại]", "video": "[Khách gửi một video]",
             "location": "[Khách gửi một vị trí]", "link": "[Khách gửi một liên kết]"}


def site_code(raw: str) -> str:
    """The domain verification code from what the owner pasted: the file name, the meta tag or the bare code."""
    s = str(raw or "").strip()
    m = re.search(r"zalo_verifier([A-Za-z0-9_\-]{6,80})\.html", s) or \
        re.search(r"zalo-platform-site-verification[^>]*content\s*=\s*[\"']([A-Za-z0-9_\-]{6,80})[\"']", s)
    if m:
        return m.group(1)
    return s if re.fullmatch(r"[A-Za-z0-9_\-]{6,80}", s) else ""


def verifier_html(code: str) -> str:
    return ("<!DOCTYPE html>\n<html><head>\n"
            f"<meta name=\"zalo-platform-site-verification\" content=\"{code}\" />\n"
            "</head><body>There Is No Limit To What You Can Accomplish Using Zalo!</body></html>\n")


def oa_signature_ok(body: bytes, header: str, app_id: str, oa_secret: str) -> bool:
    """``X-ZEvent-Signature: mac=<hex>`` with hex = sha256(app_id + body + timestamp + OA secret key). An HMAC of the
    body keyed by the OA secret is accepted too (reported by other implementations). Empty secrets never match."""
    got = str(header or "").strip()
    got = (got[4:] if got.lower().startswith("mac=") else got).strip().lower()
    if not got or not body or not oa_secret:
        return False
    try:
        d = json.loads(body)
    except ValueError:
        return False
    if not isinstance(d, dict) or (app_id and str(d.get("app_id") or app_id) != str(app_id)):
        return False
    text = body.decode("utf-8", "replace")
    plain = hashlib.sha256((str(d.get("app_id") or app_id) + text + str(d.get("timestamp") or "") + oa_secret)
                           .encode()).hexdigest()
    keyed = hmac.new(oa_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(plain, got) or hmac.compare_digest(keyed, got)


class ZaloOAChannel(Channel):
    id, name, kind, limit, color = "zalo_oa", "Zalo OA", "webhook", 1900, "#0068FF"
    fields = [
        Field("app_id", "App ID", "developers.zalo.me › ứng dụng của bạn › Thông tin", secret=False),
        Field("app_secret", "App secret key", "Cùng trang với App ID"),
        Field("oa_secret", "OA secret key", "Ứng dụng › Webhook › OA Secret Key (dùng để kiểm tra tin đến đúng là từ Zalo)"),
        Field("refresh_token", "Refresh token", "Ứng dụng › Công cụ › API Explorer: chọn OA, lấy Access token và Refresh token"),
        Field("site_code", "Mã xác thực tên miền", "Dán tên file zalo_verifier….html, thẻ meta hoặc mã Zalo đưa khi xác thực tên miền",
              secret=False, required=False),
    ]
    setup = [
        "AgentX cần một địa chỉ HTTPS công khai (Cloudflare Tunnel, ngrok…). Điền địa chỉ đó vào ô \"Địa chỉ công khai\" phía trên.",
        "Vào developers.zalo.me, tạo ứng dụng và liên kết với Official Account của bạn.",
        "Xác thực tên miền: chọn cách tải file HTML, dán tên file hoặc mã vào ô \"Mã xác thực tên miền\", lưu kênh rồi bấm Xác thực bên Zalo.",
        "Lấy Refresh token trong Công cụ › API Explorer, dán cùng App ID, App secret key và OA secret key.",
        "Webhook: dán địa chỉ AgentX hiện sau khi lưu, bật sự kiện user_send_text, user_send_image, user_send_file và oa_send_text.",
        "Zalo chỉ cho OA trả lời trong một khoảng thời gian sau tin cuối của khách; quá hạn AgentX giữ tin lại và báo bạn.",
    ]

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._tokens: dict[str, dict[str, str]] = {}  # app id -> newest token pair, ahead of a stale account copy
        self._names: dict[str, str] = {}
        self._sent: dict[str, Recent] = {}

    # tokens ---------------------------------------------------------------------------------------
    @staticmethod
    async def _refresh(app_id: str, app_secret: str, refresh_token: str) -> dict[str, str]:
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.post(OAUTH, headers={"secret_key": app_secret},
                                      data={"refresh_token": refresh_token, "app_id": app_id, "grant_type": "refresh_token"})
            d = r.json() if r.content else {}
        except (httpx.HTTPError, ValueError) as exc:
            raise ChannelError(f"Không gọi được Zalo: {exc}") from exc
        if not d.get("access_token") or not d.get("refresh_token"):
            why = d.get("error_description") or d.get("message") or d.get("error_name") or r.status_code
            raise ChannelError(f"Zalo không làm mới được token ({why}). Refresh token sai, đã dùng rồi hoặc hết hạn "
                               "(khoảng 3 tháng), hoặc App ID và App secret key không khớp. Tạo refresh token mới rồi dán lại.")
        life = float(d.get("expires_in") or 90000)
        return {"access_token": str(d["access_token"]), "refresh_token": str(d["refresh_token"]),
                "expires_at": str(time.time() + life)}

    async def _access(self, account: dict[str, Any], force: bool = False) -> str:
        """A valid access token, refreshing (one refresh at a time per app) and storing the new pair at once."""
        cfg, sec = account["config"], account["secrets"]
        app_id = str(cfg.get("app_id") or sec.get("app_id") or "")
        async with self._locks.setdefault(app_id, asyncio.Lock()):
            cur = {**sec, **self._tokens.get(app_id, {})}
            if not force and cur.get("access_token") and float(cur.get("expires_at") or 0) > time.time() + 300:
                return cur["access_token"]
            fresh = await self._refresh(app_id, sec.get("app_secret", ""), cur.get("refresh_token", ""))
            self._tokens[app_id] = fresh
            persist_secrets(account, fresh)
            return fresh["access_token"]

    async def _call(self, account: dict[str, Any], method: str, path: str, retry: bool = True, **kw: Any) -> dict[str, Any]:
        token = await self._access(account)
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.request(method, OPENAPI + path, headers={"access_token": token}, **kw)
            d = r.json() if r.content else {}
        except (httpx.HTTPError, ValueError) as exc:
            raise ChannelError(f"Không gọi được Zalo: {exc}") from exc
        code = int(d.get("error") or 0) if str(d.get("error") or "0").lstrip("-").isdigit() else -1
        if code in (-216, -124) and retry:
            await self._access(account, force=True)
            return await self._call(account, method, path, retry=False, **kw)
        if r.status_code >= 300 or code:
            raise ChannelError(f"{OA_ERRORS.get(code, d.get('message') or f'HTTP {r.status_code}')} ({code or r.status_code})")
        return d

    # contract -------------------------------------------------------------------------------------
    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        app_id = str(config.get("app_id") or secrets.get("app_id") or "").strip()
        if not app_id or not secrets.get("app_secret") or not secrets.get("refresh_token"):
            raise ChannelError("Cần App ID, App secret key và Refresh token")
        if not secrets.get("oa_secret"):
            raise ChannelError("Thiếu OA secret key: AgentX cần nó để kiểm tra tin đến đúng là từ Zalo")
        if config.get("site_code") and not site_code(str(config["site_code"])):
            raise ChannelError("Mã xác thực tên miền không đúng dạng: dán tên file zalo_verifier….html hoặc thẻ meta Zalo đưa")
        probe = {"config": {"app_id": app_id}, "secrets": {**secrets, "access_token": "", "expires_at": "0"}}
        self._tokens.pop(app_id, None)
        await self._access(probe)  # spends the pasted refresh token: the new pair goes back with the facts
        info = (await self._call(probe, "GET", "/v2.0/oa/getoa")).get("data") or {}
        if not info.get("oa_id"):
            raise ChannelError("Zalo không trả về OA nào cho token này")
        rotated = {k: probe["secrets"][k] for k in ("access_token", "refresh_token", "expires_at")}
        return {"oa_id": str(info["oa_id"]), "display": str(info.get("name") or ""), "secrets": rotated}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        self._sent.setdefault(chat_id, Recent(50)).seen(text.strip())
        d = await self._call(account, "POST", "/v3.0/oa/message/cs",
                             json={"recipient": {"user_id": chat_id}, "message": {"text": text}})
        mid = str((d.get("data") or {}).get("message_id") or "")
        self._sent.setdefault("ids", Recent(500)).seen(mid)
        return mid

    async def _name(self, account: dict[str, Any], uid: str) -> str:
        if uid not in self._names:
            try:
                d = await self._call(account, "GET", "/v3.0/oa/user/detail", params={"data": json.dumps({"user_id": uid})})
                self._names[uid] = str((d.get("data") or {}).get("display_name") or "")
            except ChannelError:
                return ""  # tried again next message (the OA package may not allow it at all)
        return self._names[uid]

    def parse(self, ev: dict[str, Any], oa_id: str) -> Inbound | None:
        name = str(ev.get("event_name") or "")
        msg = ev.get("message") or {}
        staff = name.startswith("oa_send_")
        if not staff and not name.startswith("user_send_"):
            return None
        uid = str(((ev.get("recipient") if staff else ev.get("sender")) or {}).get("id") or ev.get("user_id_by_app") or "")
        if not uid or uid == oa_id:
            return None
        text = str(msg.get("text") or "").strip()
        if not text:
            kinds = [str(a.get("type") or "") for a in msg.get("attachments") or [] if isinstance(a, dict)]
            text = "\n".join(t for t in (OA_NOTICE.get(k, "[Khách gửi một tệp đính kèm]") for k in kinds) if t)
        if not text:
            return None
        mid = str(msg.get("msg_id") or f"{uid}:{ev.get('timestamp')}:{name}")
        if staff:
            # the bot's own reply comes back as oa_send_text: only a person answering in the OA app is staff
            if self._sent.setdefault("ids", Recent(500)).has(mid) or self._sent.setdefault(uid, Recent(50)).has(text):
                return None
            return Inbound(uid, uid, text, "", mid, staff=True)
        return Inbound(uid, uid, text, "", mid)

    async def webhook(self, account: dict[str, Any], method: str, headers: dict[str, str], query: dict[str, str],
                      body: bytes, emit: Emit) -> tuple[int, str | dict[str, Any]]:
        if method == "GET":
            return 200, "ok"  # Zalo opens the address once when the webhook is saved
        if not oa_signature_ok(body, headers.get("x-zevent-signature", ""), str(account["config"].get("app_id") or ""),
                               account["secrets"].get("oa_secret", "")):
            return 403, "chữ ký không đúng"
        ev = self.parse(json.loads(body or b"{}"), str(account["config"].get("oa_id") or ""))
        if ev:
            if not ev.staff:
                ev.user_name = await self._name(account, ev.user_id)
            await emit(ev)
        return 200, "ok"
