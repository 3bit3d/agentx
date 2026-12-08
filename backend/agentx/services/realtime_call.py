"""A live voice call in a chat, with a speech-to-speech model (OpenAI Realtime or Gemini Live).

The voice model does the talking: it hears the owner, answers at once and can be interrupted. For anything that
needs AgentX itself (memory, files, the web, tasks, tools) it calls ``ask_agentx``, which runs an ordinary chat turn
in the same conversation with the chat's own model, tools and permissions, and then says the result.
What both sides said is saved in the chat, so the call can be read back later.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from typing import TYPE_CHECKING, Any

from fastapi import WebSocket, WebSocketDisconnect

from agentx.brain.knowledge import AgentStore
from agentx.core.errors import NotFound
from agentx.services.prompt import build_system_prompt
from agentx.voice import realtime as R

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.realtime")

MAX_SECONDS = 30 * 60
MAX_CALLS = 2
PROMPT_MAX = 12_000
ASK = R.ToolDef(
    "ask_agentx",
    "Hand a request to AgentX, which can use the owner's memory and brain files, the web, tasks, schedules, "
    "connected apps and every other tool, and knows this chat. Use it for anything beyond small talk or "
    "general knowledge. Returns AgentX's written answer.",
    {"type": "object", "properties": {"request": {
        "type": "string",
        "description": "The full request in the owner's language, complete on its own (names, dates, numbers)."}},
     "required": ["request"]})

CALL_PROMPT = """

# LIVE VOICE CALL
You are talking with the owner on a live voice call. Everything you say is spoken aloud.
- Speak naturally and briefly: one to three short sentences. No markdown, lists, links or code.
- Answer in the language the owner speaks (Vietnamese unless they speak another language).
- On this call you cannot see the owner's files, memory, tasks, the web or any tool yourself. When the owner asks
  for something that needs them (look up, check, remember, save, search, send, create, schedule, read a file),
  say one short line such as "Để mình xem nhé", then call ask_agentx with a complete request.
- Then tell the owner the outcome in a sentence or two. Do not read long lists or web addresses aloud; say the
  full answer is in the chat.
- The owner's words come from speech recognition and may be misheard. Before asking AgentX to change, send or
  delete anything, repeat what you understood and wait for a yes.
"""


class RealtimeCalls:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.active = 0

    def instructions(self, session: dict[str, Any]) -> str:
        vault = self.c.brains.get(session["brain"])
        agent = None
        if session.get("agent"):
            with contextlib.suppress(NotFound):
                agent = AgentStore(vault).get(session["agent"])
        base = build_system_prompt(vault, self.c.settings.get("assistant_name"), agent, "web",
                                   set(self.c.settings.get("skills.disabled") or []))[:PROMPT_MAX]
        recent = [m for m in self.c.chat.messages(session["id"]) if m["role"] in ("user", "assistant") and m["content"]]
        if recent:
            lines = [f"{'OWNER' if m['role'] == 'user' else 'YOU'}: {m['content'][:400]}" for m in recent[-10:]]
            base += "\n\n# THIS CHAT SO FAR (latest messages)\n" + "\n".join(lines)
        return base + CALL_PROMPT

    async def ask(self, sid: str, request: str, mode: str) -> str:
        """One ordinary chat turn on the owner's behalf; its full answer stays in the chat."""
        text, errors = "", []
        async for ev in self.c.chat_service.stream_turn(sid, request, mode=mode):
            if ev["type"] == "final":
                text = ev.get("text", "")
            elif ev["type"] == "error":
                errors.append(ev.get("message", ""))
        if errors and not text:
            return "AgentX gặp lỗi: " + "; ".join(errors)[:600]
        return text[:6000] or "(AgentX không trả lời gì)"

    async def run(self, ws: WebSocket, sid: str, mode: str) -> None:
        session = self.c.chat.get_session(sid)
        if not session:
            await ws.send_json({"type": "error", "message": "Không tìm thấy cuộc trò chuyện"})
            return
        if self.active >= MAX_CALLS:
            await ws.send_json({"type": "error", "message": "Đang có quá nhiều cuộc gọi cùng lúc"})
            return
        conf = self.c.voice.conf()
        d = R.REALTIME.get(conf["rt_provider"], R.OPENAI)
        try:
            conn = R.Connection(d.id, conf.get(f"rt_model_{d.id}", ""), conf.get(f"rt_voice_{d.id}", ""),
                                self.c.voice._key(d.key_provider), self.instructions(session), [ASK])
            await conn.connect()
        except R.RealtimeError as exc:
            await ws.send_json({"type": "error", "message": str(exc)})
            return
        self.active += 1
        started = time.monotonic()
        await ws.send_json({"type": "ready", "provider": d.name, "model": conn.model, "voice": conn.voice,
                            "in_rate": d.in_rate, "out_rate": d.out_rate})
        tasks: set[asyncio.Task] = set()
        meta = {"voice": True, "realtime": d.id}

        async def run_tool(ev: dict[str, Any]) -> None:
            request = str((ev.get("args") or {}).get("request") or "").strip()
            if ev.get("name") != ASK.name or not request:
                result = "Unknown tool or empty request."
            else:
                await ws.send_json({"type": "tool", "status": "running", "request": request[:300]})
                try:
                    result = await self.ask(sid, request, mode)
                except Exception as exc:  # the call goes on even if the turn broke
                    log.warning("realtime ask failed: %s", exc)
                    result = f"AgentX gặp lỗi: {exc}"
            # the call may have ended meanwhile: the turn still finishes and stays in the chat
            with contextlib.suppress(Exception):
                await ws.send_json({"type": "tool", "status": "done"})
                await conn.tool_result(ev.get("id", ""), ev.get("name", ""), result)

        async def upstream() -> None:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    return
                if msg.get("bytes"):
                    await conn.audio(msg["bytes"])
                elif msg.get("text"):
                    with contextlib.suppress(ValueError):
                        if json.loads(msg["text"]).get("type") == "stop":
                            return
                if time.monotonic() - started > MAX_SECONDS:
                    await ws.send_json({"type": "error", "message": "Cuộc gọi đã dài 30 phút, AgentX tự kết thúc"})
                    return

        async def downstream() -> None:
            async for ev in conn.events():
                kind = ev["type"]
                if kind == "audio":
                    if ev["data"]:
                        await ws.send_bytes(ev["data"])
                elif kind == "tool_call":
                    task = asyncio.create_task(run_tool(ev))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
                elif kind == "user":
                    self.c.chat.add_message(sid, "user", ev["text"], meta)
                    await ws.send_json(ev)
                elif kind == "assistant" and ev.get("final"):
                    if ev["text"].strip():
                        self.c.chat.add_message(sid, "assistant", ev["text"].strip(),
                                                {**meta, "provider": d.id, "model": conn.model})
                    await ws.send_json(ev)
                elif kind == "error":
                    await ws.send_json(ev)
                    return
                elif kind != "ready":
                    await ws.send_json(ev)

        up, down = asyncio.create_task(upstream()), asyncio.create_task(downstream())
        try:
            await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            for t in (up, down):
                t.cancel()
            await conn.close()
            self.active -= 1
            if not session["title"] and self.c.chat.messages(sid):
                with contextlib.suppress(Exception):
                    self.c.chat.update_session(sid, title="Cuộc gọi thoại")
            with contextlib.suppress(Exception):
                await ws.send_json({"type": "ended"})
