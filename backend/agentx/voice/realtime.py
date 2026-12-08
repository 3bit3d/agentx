"""Live voice calls with a speech-to-speech model: OpenAI Realtime or Gemini Live.

AgentX sits in the middle. The browser sends microphone audio (16-bit PCM, mono) to AgentX over a WebSocket, and
AgentX relays it to the provider with the owner's API key, which never reaches the browser. What comes back is
turned into one small set of events, whatever the provider:

    {"type": "audio", "data": bytes}            answer audio, 16-bit PCM at ``out_rate``
    {"type": "user", "text"}                    what the owner said
    {"type": "assistant", "text", "final"}      what the model is saying (pieces, then the whole line)
    {"type": "interrupt"}                       the owner talked over the answer: stop playing it
    {"type": "tool_call", "id", "name", "args"}
    {"type": "turn_done"}
    {"type": "error", "message"}

The message builders and parsers are plain functions so they can be tested without a network.
"""
from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

Event = dict[str, Any]


class RealtimeError(Exception):
    pass


@dataclass(frozen=True)
class RealtimeDef:
    id: str
    name: str
    key_provider: str     # whose API key it uses (the provider id on the Models page)
    in_rate: int
    out_rate: int
    models: tuple[str, ...]
    voices: tuple[str, ...]


OPENAI = RealtimeDef("openai", "OpenAI Realtime", "openai", 24000, 24000,
                     ("gpt-realtime-2.1", "gpt-realtime-2", "gpt-realtime"),
                     ("marin", "cedar", "alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse"))
GEMINI = RealtimeDef("gemini", "Gemini Live", "gemini", 16000, 24000,
                     ("gemini-4-live", "gemini-3.8-live", "gemini-2.5-flash-native-audio-preview-12-2025"),
                     ("Kore", "Puck", "Aoede", "Charon", "Fenrir", "Leda", "Orus", "Zephyr"))
REALTIME = {d.id: d for d in (OPENAI, GEMINI)}

OPENAI_URL = "wss://api.openai.com/v1/realtime?model={model}"
GEMINI_URL = ("wss://generativelanguage.googleapis.com/ws/"
              "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={key}")


@dataclass
class ToolDef:
    name: str
    description: str
    parameters: dict[str, Any]


# ---- OpenAI Realtime ---------------------------------------------------------------------------------
def openai_session(instructions: str, voice: str, tools: list[ToolDef]) -> dict[str, Any]:
    return {"type": "session.update", "session": {
        "type": "realtime",
        "output_modalities": ["audio"],
        "instructions": instructions,
        "audio": {
            "input": {"format": {"type": "audio/pcm", "rate": OPENAI.in_rate},
                      "transcription": {"model": "gpt-4o-mini-transcribe"},
                      "turn_detection": {"type": "semantic_vad"}},
            "output": {"format": {"type": "audio/pcm", "rate": OPENAI.out_rate}, "voice": voice},
        },
        "tools": [{"type": "function", "name": t.name, "description": t.description, "parameters": t.parameters}
                  for t in tools],
        "tool_choice": "auto",
    }}


def openai_audio(pcm: bytes) -> dict[str, Any]:
    return {"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode()}


def openai_tool_result(call_id: str, result: str) -> list[dict[str, Any]]:
    return [{"type": "conversation.item.create",
             "item": {"type": "function_call_output", "call_id": call_id, "output": result}},
            {"type": "response.create"}]


def openai_parse(msg: dict[str, Any]) -> list[Event]:
    kind = msg.get("type", "")
    # the GA names first, then the names of the earlier beta, which some accounts may still get
    if kind in ("response.output_audio.delta", "response.audio.delta"):
        return [{"type": "audio", "data": base64.b64decode(msg.get("delta") or "")}]
    if kind in ("response.output_audio_transcript.delta", "response.audio_transcript.delta"):
        return [{"type": "assistant", "text": msg.get("delta", ""), "final": False}]
    if kind in ("response.output_audio_transcript.done", "response.audio_transcript.done"):
        return [{"type": "assistant", "text": msg.get("transcript", ""), "final": True}]
    if kind == "conversation.item.input_audio_transcription.completed":
        text = (msg.get("transcript") or "").strip()
        return [{"type": "user", "text": text}] if text else []
    if kind == "input_audio_buffer.speech_started":
        return [{"type": "interrupt"}]
    if kind == "response.function_call_arguments.done":
        try:
            args = json.loads(msg.get("arguments") or "{}")
        except ValueError:
            args = {}
        return [{"type": "tool_call", "id": msg.get("call_id", ""), "name": msg.get("name", ""), "args": args}]
    if kind == "response.done":
        return [{"type": "turn_done"}]
    if kind == "error":
        err = msg.get("error") or {}
        message = err.get("message") if isinstance(err, dict) else str(err)
        # cancelling a response that already ended is harmless
        if isinstance(err, dict) and err.get("code") == "response_cancel_not_active":
            return []
        return [{"type": "error", "message": message or "OpenAI Realtime báo lỗi"}]
    return []


# ---- Gemini Live -------------------------------------------------------------------------------------
def gemini_setup(model: str, instructions: str, voice: str, tools: list[ToolDef]) -> dict[str, Any]:
    setup: dict[str, Any] = {
        "model": model if model.startswith("models/") else f"models/{model}",
        "generationConfig": {"responseModalities": ["AUDIO"],
                             "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
        "systemInstruction": {"parts": [{"text": instructions}]},
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
    }
    if tools:
        setup["tools"] = [{"functionDeclarations": [
            {"name": t.name, "description": t.description, "parameters": t.parameters} for t in tools]}]
    return {"setup": setup}


def gemini_audio(pcm: bytes) -> dict[str, Any]:
    return {"realtimeInput": {"audio": {"data": base64.b64encode(pcm).decode(),
                                        "mimeType": f"audio/pcm;rate={GEMINI.in_rate}"}}}


def gemini_tool_result(call_id: str, name: str, result: str) -> dict[str, Any]:
    return {"toolResponse": {"functionResponses": [{"id": call_id, "name": name, "response": {"result": result}}]}}


class GeminiTurn:
    """Gemini sends transcripts in pieces with no closing line: collect them until the turn ends."""

    def __init__(self) -> None:
        self.user: list[str] = []
        self.said: list[str] = []

    def parse(self, msg: dict[str, Any]) -> list[Event]:
        out: list[Event] = []
        if "setupComplete" in msg:
            return [{"type": "ready"}]
        content = msg.get("serverContent") or {}
        if content:
            heard = (content.get("inputTranscription") or {}).get("text")
            if heard:
                self.user.append(heard)
            for part in (content.get("modelTurn") or {}).get("parts") or []:
                data = (part.get("inlineData") or {}).get("data")
                if data:
                    if self.user:  # the owner finished talking once the answer starts
                        out.append({"type": "user", "text": "".join(self.user).strip()})
                        self.user = []
                    out.append({"type": "audio", "data": base64.b64decode(data)})
            said = (content.get("outputTranscription") or {}).get("text")
            if said:
                self.said.append(said)
                out.append({"type": "assistant", "text": said, "final": False})
            if content.get("interrupted"):
                out.append({"type": "interrupt"})
            if content.get("turnComplete"):
                if self.user:
                    out.append({"type": "user", "text": "".join(self.user).strip()})
                    self.user = []
                if self.said:
                    out.append({"type": "assistant", "text": "".join(self.said).strip(), "final": True})
                    self.said = []
                out.append({"type": "turn_done"})
        for call in (msg.get("toolCall") or {}).get("functionCalls") or []:
            out.append({"type": "tool_call", "id": call.get("id", ""), "name": call.get("name", ""),
                        "args": call.get("args") or {}})
        if "goAway" in msg:
            out.append({"type": "error", "message": "Gemini sắp đóng cuộc gọi (hết thời lượng phiên)"})
        return out


# ---- connection --------------------------------------------------------------------------------------
class Connection:
    """One call to the provider. ``connect`` must be awaited before anything else."""

    def __init__(self, provider: str, model: str, voice: str, key: str, instructions: str,
                 tools: list[ToolDef]) -> None:
        if provider not in REALTIME:
            raise RealtimeError(f"Không có nhà cung cấp gọi thoại: {provider}")
        if not key:
            raise RealtimeError(f"Chưa có API key {REALTIME[provider].name}. Thêm ở trang Mô hình AI.")
        self.d = REALTIME[provider]
        self.model = model or self.d.models[0]
        self.voice = voice if voice in self.d.voices else self.d.voices[0]
        self.key, self.instructions, self.tools = key, instructions, tools
        self.ws: Any = None
        self.gemini = GeminiTurn()

    async def connect(self) -> None:
        import websockets  # comes with uvicorn[standard]
        try:
            if self.d.id == "openai":
                self.ws = await websockets.connect(OPENAI_URL.format(model=self.model), max_size=None,
                                                   additional_headers={"Authorization": f"Bearer {self.key}"})
                await self._send(openai_session(self.instructions, self.voice, self.tools))
            else:
                self.ws = await websockets.connect(GEMINI_URL.format(key=self.key), max_size=None)
                await self._send(gemini_setup(self.model, self.instructions, self.voice, self.tools))
        except Exception as exc:
            raise RealtimeError(f"Không kết nối được {self.d.name}: {_reason(exc)}") from exc

    async def _send(self, msg: dict[str, Any]) -> None:
        await self.ws.send(json.dumps(msg))

    async def audio(self, pcm: bytes) -> None:
        await self._send(openai_audio(pcm) if self.d.id == "openai" else gemini_audio(pcm))

    async def tool_result(self, call_id: str, name: str, result: str) -> None:
        if self.d.id == "openai":
            for m in openai_tool_result(call_id, result):
                await self._send(m)
        else:
            await self._send(gemini_tool_result(call_id, name, result))

    async def events(self) -> AsyncIterator[Event]:
        try:
            async for raw in self.ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                for ev in (openai_parse(msg) if self.d.id == "openai" else self.gemini.parse(msg)):
                    yield ev
        except Exception as exc:
            yield {"type": "error", "message": f"{self.d.name} ngắt kết nối: {_reason(exc)}"}

    async def close(self) -> None:
        if self.ws is not None:
            try:
                await self.ws.close()
            except Exception:
                pass


def _reason(exc: Exception) -> str:
    """The provider's own words when it refused the connection (a bad key, an unknown model)."""
    rcvd = getattr(exc, "rcvd", None)
    if rcvd is not None and getattr(rcvd, "reason", ""):
        return rcvd.reason[:300]
    response = getattr(exc, "response", None)
    body = getattr(response, "body", b"") or b""
    if body:
        try:
            data = json.loads(body)
            return str((data.get("error") or {}).get("message") or data)[:300]
        except ValueError:
            return body.decode("utf-8", "replace")[:300]
    return str(exc)[:300] or exc.__class__.__name__
