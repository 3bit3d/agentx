"""Owner channel: Telegram bot via long polling (no public URL needed).

Only chat ids on the allow-list are answered; anyone else gets their id back so the owner
can add it. Each Telegram chat maps to one AgentX chat session.
"""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

import httpx

from agentx.services import cards

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.telegram")
API = "https://api.telegram.org/bot{token}/{method}"


async def tg_call(token: str, method: str, **params: Any) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=70) as client:
        r = await client.post(API.format(token=token, method=method), json=params)
        data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", "Telegram error"))
    return data["result"]


class TelegramChannel:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.offset = 0
        self.status = "off"

    def conf(self) -> dict[str, Any]:
        return self.c.settings.get("channels.telegram") or {}

    async def send(self, chat_id: int, text: str) -> None:
        token = self.conf().get("token")
        for i in range(0, max(len(text), 1), 4000):
            await tg_call(token, "sendMessage", chat_id=chat_id, text=text[i:i + 4000] or "…")

    async def hear(self, chat_id: int, media: dict[str, Any]) -> str:
        """A voice note or audio file to text. Errors are told to you in the chat rather than swallowed."""
        token = self.conf().get("token")
        if media.get("file_size", 0) > 20 * 1024 * 1024:  # Bot API download limit
            await self.send(chat_id, "Tin thoại dài quá (tối đa 20 MB).")
            return ""
        try:
            info = await tg_call(token, "getFile", file_id=media["file_id"])
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.get(f"https://api.telegram.org/file/bot{token}/{info['file_path']}")
                r.raise_for_status()
            heard = await self.c.voice.transcribe(r.content, info["file_path"].rsplit("/", 1)[-1] or "voice.ogg")
        except Exception as exc:  # noqa: BLE001
            await self.send(chat_id, f"⚠️ Không nghe được tin thoại: {getattr(exc, 'message', exc)}")
            return ""
        if not heard.text:
            await self.send(chat_id, "Mình không nghe thấy lời nào trong tin thoại.")
        return heard.text

    async def send_voice(self, chat_id: int, text: str) -> None:
        """The answer as a voice note (Telegram plays MP3 in a voice bubble). Silently skipped if speech fails."""
        try:
            audio, _ = await self.c.voice.speak(text[:1200])
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.post(API.format(token=self.conf().get("token"), method="sendVoice"),
                                      data={"chat_id": str(chat_id)}, files={"voice": ("reply.mp3", audio, "audio/mpeg")})
            if not r.json().get("ok"):
                log.warning("telegram sendVoice failed: %s", r.text[:200])
        except Exception as exc:  # noqa: BLE001 - the text answer was already sent
            log.warning("telegram voice reply failed: %s", exc)

    async def handle(self, msg: dict[str, Any]) -> None:
        chat_id = msg["chat"]["id"]
        text = (msg.get("text") or msg.get("caption") or "").strip()
        allowed = {int(x) for x in self.conf().get("allowed_chat_ids", []) if str(x).lstrip("-").isdigit()}
        if chat_id not in allowed:
            await self.send(chat_id, f"Not allowed. Your chat id is {chat_id}. Add it in AgentX › Channels.")
            return
        media = msg.get("voice") or msg.get("audio") or msg.get("video_note")
        spoken = False
        if media and not text:
            text = await self.hear(chat_id, media)
            if not text:
                return
            spoken = True
            await self.send(chat_id, f"🎤 {text}")  # what was heard, so a mishearing is caught before it matters
        if not text:
            return
        key = f"telegram.session.{chat_id}"
        sid = self.c.settings.get(key)
        if text in ("/new", "/reset") or not sid or not self.c.chat.get_session(sid):
            sid = self.c.chat.create_session(self.c.settings.get("active_brain"), title="Telegram")["id"]
            self.c.settings.set(key, sid)
            if text in ("/new", "/reset"):
                await self.send(chat_id, "Đã bắt đầu cuộc trò chuyện mới.")
                return
        reply, errors = "", []
        async for ev in self.c.chat_service.stream_turn(sid, text, channel="telegram", voice=spoken):
            if ev["type"] == "final":
                reply = ev["text"]
            elif ev["type"] == "error":
                errors.append(ev["message"])
        await self.send(chat_id, cards.to_text(reply) or ("⚠️ " + "; ".join(errors)) or "(không có câu trả lời)")
        if spoken and reply and self.c.voice.conf()["telegram_reply"]:
            await self.send_voice(chat_id, reply)

    async def loop(self) -> None:
        while True:
            conf = self.conf()
            if not conf.get("enabled") or not conf.get("token"):
                self.status = "off"
                await asyncio.sleep(5)
                continue
            try:
                updates = await tg_call(conf["token"], "getUpdates", offset=self.offset, timeout=50)
                self.status = "connected"
                for u in updates:
                    self.offset = u["update_id"] + 1
                    if "message" in u:
                        asyncio.create_task(self.handle(u["message"]))
            except Exception as exc:
                self.status = f"error: {exc}"
                log.warning("telegram poll failed: %s", exc)
                await asyncio.sleep(10)
