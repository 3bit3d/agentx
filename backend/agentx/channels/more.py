"""WhatsApp (Cloud API by Meta), WeChat (Official Account) and the internal API channel."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import struct
import time
from collections import defaultdict, deque
from typing import Any
from xml.etree import ElementTree

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from agentx.channels.base import Channel, ChannelError, Emit, Field, Inbound, http_json
from agentx.channels.hooks import GRAPH, meta_challenge, meta_signature_ok


# ---- WhatsApp ------------------------------------------------------------------------------------
class WhatsAppChannel(Channel):
    id, name, kind, limit, color = "whatsapp", "WhatsApp", "webhook", 4000, "#25D366"
    window_hours = 24
    fields = [
        Field("phone_id", "Phone number ID", "Meta app › WhatsApp › API Setup › Phone number ID", secret=False),
        Field("token", "Access token", "Nên dùng token vĩnh viễn của System User (Business Settings › System users)"),
        Field("app_secret", "App secret", "Meta app › Cài đặt ứng dụng › Thông tin cơ bản › Khoá bí mật"),
    ]
    setup = [
        "AgentX cần một địa chỉ HTTPS công khai (Cloudflare Tunnel, ngrok…). Điền địa chỉ đó vào ô \"Địa chỉ công khai\" phía trên.",
        "Vào developers.facebook.com, tạo ứng dụng loại Doanh nghiệp và thêm sản phẩm WhatsApp, gắn số điện thoại doanh nghiệp.",
        "Dán Phone number ID, Access token (nên là token vĩnh viễn của System User) và App secret.",
        "WhatsApp › Configuration › Webhook: dán Callback URL và Verify token AgentX hiện sau khi lưu, đăng ký trường messages.",
        "WhatsApp chỉ cho trả lời tự do trong 24 giờ kể từ tin cuối của khách; quá hạn AgentX giữ lại và báo bạn.",
    ]

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        phone = str(config.get("phone_id") or secrets.get("phone_id") or "").strip()
        if not phone.isdigit():
            raise ChannelError("Phone number ID là một dãy số (không phải số điện thoại)")
        if not secrets.get("app_secret"):
            raise ChannelError("Thiếu App secret: AgentX cần nó để kiểm tra tin đến đúng là từ Meta")
        info = await http_json("GET", f"{GRAPH}/{phone}", params={"fields": "display_phone_number,verified_name",
                                                                   "access_token": secrets.get("token", "")})
        return {"display": f"{info.get('verified_name', '')} {info.get('display_phone_number', '')}".strip()}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        msg = await http_json("POST", f"{GRAPH}/{account['config']['phone_id']}/messages",
                              headers={"Authorization": f"Bearer {account['secrets']['token']}"},
                              json={"messaging_product": "whatsapp", "recipient_type": "individual", "to": chat_id,
                                    "type": "text", "text": {"body": text, "preview_url": False}})
        return str(((msg.get("messages") or [{}])[0]).get("id", ""))

    @staticmethod
    def parse(payload: dict[str, Any]) -> list[Inbound]:
        notice = {"image": "[Khách gửi một ảnh]", "audio": "[Khách gửi một tin nhắn thoại]", "video": "[Khách gửi một video]",
                  "document": "[Khách gửi một file]", "location": "[Khách gửi một vị trí]", "contacts": "[Khách gửi một danh bạ]"}
        out = []
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                names = {c.get("wa_id"): (c.get("profile") or {}).get("name", "") for c in value.get("contacts") or []}
                for m in value.get("messages") or []:
                    kind = m.get("type")
                    if kind == "text":
                        text = (m.get("text") or {}).get("body", "")
                    elif kind == "button":
                        text = (m.get("button") or {}).get("text", "")
                    elif kind == "interactive":
                        it = m.get("interactive") or {}
                        text = (it.get("button_reply") or it.get("list_reply") or {}).get("title", "")
                    else:
                        text = (m.get(kind) or {}).get("caption") or notice.get(kind, "")
                    sender = str(m.get("from") or "")
                    if text.strip() and sender:
                        out.append(Inbound(sender, sender, text.strip(), names.get(sender, ""), str(m.get("id", ""))))
        return out

    async def webhook(self, account: dict[str, Any], method: str, headers: dict[str, str], query: dict[str, str],
                      body: bytes, emit: Emit) -> tuple[int, str | dict[str, Any]]:
        if method == "GET":
            return meta_challenge(account, query)
        if not meta_signature_ok(account["secrets"].get("app_secret", ""), body, headers.get("x-hub-signature-256", "")):
            return 403, "chữ ký không đúng"
        for ev in self.parse(json.loads(body or b"{}")):
            await emit(ev)
        return 200, "EVENT_RECEIVED"


# ---- WeChat --------------------------------------------------------------------------------------
WECHAT = "https://api.weixin.qq.com"
WECHAT_ERRORS = {
    40001: "AppSecret sai hoặc access token không hợp lệ", 40013: "AppID không hợp lệ", 40125: "AppSecret không hợp lệ",
    40164: "IP của máy AgentX chưa có trong IP whitelist của tài khoản", 45015: "khách đã quá 48 giờ không nhắn, WeChat không cho trả lời",
    45047: "đã gửi quá số tin cho phép kể từ tin cuối của khách", 48001: "tài khoản chưa xác minh nên chưa dùng được API này",
}
NOTICE = {"image": "[Khách gửi một ảnh]", "voice": "[Khách gửi một tin nhắn thoại]", "video": "[Khách gửi một video]",
          "shortvideo": "[Khách gửi một video]", "location": "[Khách gửi một vị trí]", "link": "[Khách gửi một liên kết]",
          "file": "[Khách gửi một file]"}


def wechat_signature(*parts: str) -> str:
    return hashlib.sha1("".join(sorted(parts)).encode()).hexdigest()


def wechat_xml(raw: bytes | str) -> dict[str, str]:
    """The flat ``<xml><Tag>value</Tag></xml>`` WeChat sends. A document with a DTD is refused before parsing."""
    s = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    if not s.strip() or len(s) > 200_000 or "<!DOCTYPE" in s.upper() or "<!ENTITY" in s.upper():
        return {}
    try:
        root = ElementTree.fromstring(s)
    except ElementTree.ParseError:
        return {}
    return {c.tag: (c.text or "").strip() for c in root} if root.tag == "xml" else {}


def _aes_key(aes_key: str) -> bytes:
    try:
        key = base64.b64decode(aes_key + "=")
    except ValueError as exc:
        raise ValueError("EncodingAESKey không đúng") from exc
    if len(key) != 32:
        raise ValueError("EncodingAESKey phải dài 43 ký tự")
    return key


def wechat_decrypt(aes_key: str, encrypted: str) -> tuple[str, str]:
    """(xml, app id) of a Safe mode message: AES-256-CBC, IV = first 16 bytes of the key, 32-byte PKCS#7 padding,
    plaintext = 16 random bytes + 4-byte length + message + AppID."""
    key = _aes_key(aes_key)
    blob = base64.b64decode(encrypted)
    if not blob or len(blob) % 16:
        raise ValueError("bad ciphertext")
    d = Cipher(algorithms.AES(key), modes.CBC(key[:16])).decryptor()
    plain = d.update(blob) + d.finalize()
    pad = plain[-1]
    if not 1 <= pad <= 32:
        raise ValueError("bad padding")
    body = plain[16:-pad]
    (n,) = struct.unpack(">I", body[:4])
    return body[4:4 + n].decode("utf-8"), body[4 + n:].decode("utf-8")


def wechat_encrypt(aes_key: str, app_id: str, text: str) -> str:
    """The reverse of ``wechat_decrypt`` (AgentX never sends encrypted replies; tests build WeChat's envelope)."""
    import os
    key = _aes_key(aes_key)
    msg = text.encode()
    plain = os.urandom(16) + struct.pack(">I", len(msg)) + msg + app_id.encode()
    pad = 32 - len(plain) % 32
    e = Cipher(algorithms.AES(key), modes.CBC(key[:16])).encryptor()
    return base64.b64encode(e.update(plain + bytes([pad]) * pad) + e.finalize()).decode()


class WeChatChannel(Channel):
    id, name, kind, limit, color = "wechat", "WeChat", "webhook", 600, "#07C160"
    window_hours = 48
    fields = [
        Field("app_id", "AppID", "mp.weixin.qq.com › Cài đặt và phát triển › Cấu hình cơ bản (bắt đầu bằng wx)", secret=False),
        Field("app_secret", "AppSecret", "Cùng trang với AppID"),
        Field("aes_key", "EncodingAESKey", "Chỉ cần khi chọn Chế độ an toàn (Safe mode) trong cấu hình máy chủ", required=False),
    ]
    setup = [
        "Cần một WeChat Official Account đã xác minh (hoặc tài khoản thử nghiệm) và địa chỉ HTTPS công khai của AgentX.",
        "Ở mp.weixin.qq.com › Cấu hình cơ bản: thêm IP máy AgentX vào IP whitelist.",
        "Dán AppID, AppSecret (và EncodingAESKey nếu dùng Chế độ an toàn) rồi lưu.",
        "Cấu hình máy chủ: dán URL và Token AgentX hiện sau khi lưu (Token là Verify token), chọn chế độ mã hoá, rồi bật.",
        "WeChat chỉ cho trả lời trong 48 giờ kể từ tin cuối của khách, và mỗi tin khoảng 600 chữ.",
    ]

    def __init__(self) -> None:
        self._tokens: dict[str, tuple[str, float]] = {}

    async def _token(self, app_id: str, app_secret: str, force: bool = False) -> str:
        tok, until = self._tokens.get(app_id, ("", 0.0))
        if tok and until > time.time() + 300 and not force:
            return tok
        d = await http_json("POST", f"{WECHAT}/cgi-bin/stable_token",
                            json={"grant_type": "client_credential", "appid": app_id, "secret": app_secret, "force_refresh": force})
        if not d.get("access_token"):
            code = d.get("errcode")
            raise ChannelError(WECHAT_ERRORS.get(code, d.get("errmsg") or "không lấy được access token") + f" ({code})")
        self._tokens[app_id] = (d["access_token"], time.time() + float(d.get("expires_in") or 7200))
        return d["access_token"]

    async def verify(self, secrets: dict[str, str], config: dict[str, Any]) -> dict[str, Any]:
        app_id = str(config.get("app_id") or secrets.get("app_id") or "").strip()
        if not app_id.startswith("wx"):
            raise ChannelError("AppID của WeChat bắt đầu bằng wx")
        if secrets.get("aes_key"):
            try:
                _aes_key(secrets["aes_key"])
            except ValueError as exc:
                raise ChannelError(str(exc)) from exc
        await self._token(app_id, secrets.get("app_secret", ""), force=False)
        return {"display": app_id}

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        app_id, secret = account["config"]["app_id"], account["secrets"]["app_secret"]
        for force in (False, True):
            token = await self._token(app_id, secret, force)
            d = await http_json("POST", f"{WECHAT}/cgi-bin/message/custom/send", params={"access_token": token},
                                content=json.dumps({"touser": chat_id, "msgtype": "text", "text": {"content": text}},
                                                   ensure_ascii=False).encode(),
                                headers={"Content-Type": "application/json; charset=utf-8"})
            code = d.get("errcode") or 0
            if code in (40001, 42001) and not force:
                continue
            if code:
                raise ChannelError(WECHAT_ERRORS.get(code, d.get("errmsg") or "lỗi") + f" ({code})")
            return ""
        return ""

    @staticmethod
    def parse(msg: dict[str, str]) -> Inbound | None:
        kind, user = msg.get("MsgType", ""), msg.get("FromUserName", "")
        text = msg.get("Content", "") if kind == "text" else NOTICE.get(kind, "")
        if not user or not text.strip():
            return None
        return Inbound(user, user, text.strip(), "", msg.get("MsgId") or f"{user}:{msg.get('CreateTime')}")

    async def webhook(self, account: dict[str, Any], method: str, headers: dict[str, str], query: dict[str, str],
                      body: bytes, emit: Emit) -> tuple[int, str | dict[str, Any]]:
        token = str(account["config"].get("verify_token") or "")
        ts, nonce = query.get("timestamp", ""), query.get("nonce", "")
        if not token or not ts.isdigit() or abs(time.time() - int(ts)) > 300:
            return 403, "stale or unsigned"
        if method == "GET":  # the URL check when the server configuration is saved
            ok = hmac.compare_digest(wechat_signature(token, ts, nonce), query.get("signature", ""))
            return (200, query.get("echostr", "")) if ok else (403, "bad signature")
        outer = wechat_xml(body)
        aes = account["secrets"].get("aes_key", "")
        if outer.get("Encrypt"):
            if not aes or not hmac.compare_digest(wechat_signature(token, ts, nonce, outer["Encrypt"]),
                                                  query.get("msg_signature", "")):
                return 403, "bad signature"
            try:
                xml, app_id = wechat_decrypt(aes, outer["Encrypt"])
            except (ValueError, struct.error, UnicodeDecodeError):
                return 403, "cannot decrypt"
            if app_id != account["config"].get("app_id"):
                return 403, "wrong account"
            msg = wechat_xml(xml)
        else:
            if aes or not hmac.compare_digest(wechat_signature(token, ts, nonce), query.get("signature", "")):
                return 403, "bad signature"  # an account with a key accepts only Safe mode messages
            msg = outer
        ev = self.parse(msg)
        if ev:
            await emit(ev)
        return 200, "success"  # anything else makes WeChat tell the follower the service is down


# ---- internal API ---------------------------------------------------------------------------------
class ApiChannel(Channel):
    """Your own software asks a chatbot over HTTP and gets the answer in the same call, e.g. a staff app whose backend
    forwards a question. The secret address is the key; the chatbot keeps every limit a chatbot has."""
    id, name, kind, limit, color = "api", "API nội bộ", "webhook", 100_000, "#5B6B79"
    fields = []
    setup = [
        "Tạo kênh và gắn một chatbot. AgentX hiện một địa chỉ bí mật: ai có địa chỉ đó đều hỏi được chatbot, nên chỉ để ở máy chủ của bạn.",
        "Gửi POST tới địa chỉ đó với JSON {\"user_id\": \"nv-01\", \"text\": \"câu hỏi\", \"user_name\": \"An\"}.",
        "AgentX trả {\"reply\": \"…\"} khi chatbot trả lời xong (chờ tối đa 2 phút). Nếu chưa xong hoặc đang chờ người duyệt, reply là null; câu trả lời vẫn nằm trong Hộp thư khách.",
        "Mỗi user_id là một cuộc trò chuyện riêng, giữ được ngữ cảnh. Tối đa 30 câu hỏi mỗi phút cho mỗi kênh.",
    ]
    WAIT = 120

    def __init__(self) -> None:
        self._waiting: dict[tuple[int, str], asyncio.Future] = {}
        self._hits: dict[int, deque] = defaultdict(deque)

    async def send(self, account: dict[str, Any], chat_id: str, text: str, meta: dict[str, Any]) -> str:
        fut = self._waiting.get((int(account["id"]), chat_id))
        if fut and not fut.done():
            fut.set_result(text)
        return ""

    async def webhook(self, account: dict[str, Any], method: str, headers: dict[str, str], query: dict[str, str],
                      body: bytes, emit: Emit) -> tuple[int, str | dict[str, Any]]:
        if method != "POST":
            return 405, {"error": "dùng POST với JSON {user_id, text}"}
        if not account.get("enabled"):
            return 409, {"error": "kênh này đang tắt"}
        hits, now = self._hits[int(account["id"])], time.time()
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= 30:
            return 429, {"error": "quá 30 câu hỏi mỗi phút"}
        hits.append(now)
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            return 400, {"error": "body phải là JSON"}
        user, text = str(data.get("user_id") or "").strip(), str(data.get("text") or "").strip()
        if not user or not text or len(user) > 120 or len(text) > 8000:
            return 400, {"error": "cần user_id (tối đa 120 ký tự) và text (tối đa 8000 ký tự)"}
        if not account.get("bot_id"):
            return 409, {"error": "kênh này chưa gắn chatbot"}
        key = (int(account["id"]), user)
        if key in self._waiting and not self._waiting[key].done():
            return 409, {"error": "câu hỏi trước của user_id này chưa trả lời xong"}
        fut = self._waiting[key] = asyncio.get_running_loop().create_future()
        try:
            await emit(Inbound(user, user, text, str(data.get("user_name") or "")[:80], str(data.get("id") or "")[:120]))
            reply = await asyncio.wait_for(fut, self.WAIT)
            return 200, {"reply": reply}
        except asyncio.TimeoutError:
            return 200, {"reply": None, "status": "pending"}
        finally:
            self._waiting.pop(key, None)
