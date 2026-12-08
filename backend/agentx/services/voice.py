"""Voice settings, the choice of ear and voice, the speech cache and the on-device Whisper install."""
from __future__ import annotations

import asyncio
import hashlib
import re
import logging
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentx.core.errors import AppError
from agentx.voice import ears as E
from agentx.voice import realtime as R
from agentx.voice import speakers as S
from agentx.voice.text import drop_phantoms, is_vietnamese, speakable

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.voice")

DEFAULTS: dict[str, Any] = {
    "ear": "auto",          # auto | local | groq | openai | gemini | browser
    "lang": "vi",           # language you speak: vi | en | auto (Whisper guesses; unreliable on short clips)
    "tts": "edge",          # edge | openai | elevenlabs | browser
    "voice": "auto",        # auto (by the answer's language) or a voice id
    "gender": "female",     # used by "auto"
    "rate": 1.1,
    "local_model": "small",
    "auto_send": False,     # dictation: send as soon as the transcript is ready
    "telegram_reply": True,  # answer a Telegram voice message with a voice message too
    # live calls with a speech-to-speech model (voice.realtime)
    "call_mode": "turns",     # turns (hear, think with the chat model, speak) | realtime (a speech-to-speech model)
    "rt_provider": "openai",  # openai | gemini
    "rt_model_openai": "",    # "" = the first in the list
    "rt_model_gemini": "",
    "rt_voice_openai": "marin",
    "rt_voice_gemini": "Kore",
}
EARS = ("auto", "local", "groq", "openai", "gemini", "browser")
TTS = ("edge", "openai", "elevenlabs", "browser")
ELEVEN = "voice.elevenlabs"  # {"api_key", "model", "voices": [...]}: kept apart so the key is encrypted and never sent back
CACHE_FILES = 400


class VoiceService:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.whisper_dir: Path = c.config.data_dir / "whisper"
        self.cache_dir: Path = c.config.data_dir / "voice-cache"
        self.install: dict[str, Any] = {"state": "idle", "error": "", "started_at": 0}

    # ---- settings ------------------------------------------------------------------------------
    def conf(self) -> dict[str, Any]:
        return {**DEFAULTS, **(self.c.settings.get("voice") or {})}

    def update(self, values: dict[str, Any]) -> dict[str, Any]:
        conf = self.conf()
        for k, v in values.items():
            if k not in DEFAULTS:
                continue
            if k == "ear" and v not in EARS:
                raise AppError("Bộ nhận giọng nói không hợp lệ")
            if k == "lang" and v not in ("vi", "en", "auto"):
                raise AppError("Ngôn ngữ không hợp lệ")
            if k == "tts" and v not in TTS:
                raise AppError("Giọng đọc không hợp lệ")
            if k == "gender" and v not in ("female", "male"):
                raise AppError("Giới tính giọng không hợp lệ")
            if k == "local_model" and v not in E.LOCAL_MODELS:
                raise AppError("Model Whisper không hợp lệ")
            if k == "call_mode" and v not in ("turns", "realtime"):
                raise AppError("Kiểu cuộc gọi không hợp lệ")
            if k == "rt_provider" and v not in R.REALTIME:
                raise AppError("Nhà cung cấp gọi thoại không hợp lệ")
            if k.startswith("rt_model_"):
                v = str(v or "").strip()[:120]
                if v and not re.fullmatch(r"[\w./:-]+", v):
                    raise AppError("Tên model không hợp lệ")
            if k.startswith("rt_voice_") and v not in R.REALTIME[k.removeprefix("rt_voice_")].voices:
                raise AppError("Giọng không hợp lệ")
            if k == "rate":
                v = max(0.7, min(float(v), 1.6))
            if k in ("auto_send", "telegram_reply"):
                v = bool(v)
            conf[k] = v
        self.c.settings.set("voice", conf)
        return conf

    # ---- ElevenLabs ----------------------------------------------------------------------------
    def eleven(self) -> dict[str, Any]:
        return {"api_key": "", "model": S.ELEVEN_DEFAULT_MODEL, "voices": [], **(self.c.settings.get(ELEVEN) or {})}

    async def set_eleven(self, api_key: str | None, model: str | None) -> dict[str, Any]:
        """Save the key after checking it (the voice list proves it works), or only change the model."""
        conf = self.eleven()
        if api_key is not None:
            api_key = api_key.strip()
            if api_key:
                try:
                    conf["voices"] = await S.eleven_voices(api_key)
                except S.SpeakError as exc:
                    raise AppError(str(exc), 400) from exc
            else:
                conf["voices"] = []
                if self.conf()["tts"] == "elevenlabs":
                    self.update({"tts": "edge", "voice": "auto"})
            conf["api_key"] = api_key
        if model is not None:
            if model not in S.ELEVEN_MODELS:
                raise AppError("Model ElevenLabs không hợp lệ")
            conf["model"] = model
        self.c.settings.set(ELEVEN, conf)
        return self.options()

    def _key(self, provider: str) -> str:
        return ((self.c.settings.get("providers") or {}).get(provider) or {}).get("api_key", "")

    # ---- ears ----------------------------------------------------------------------------------
    def local_ear(self) -> E.LocalEar:
        return E.LocalEar(self.whisper_dir, self.conf()["local_model"])

    def available_ears(self) -> dict[str, Any]:
        ears: dict[str, Any] = {}
        if self._key("groq"):
            ears["groq"] = E.WhisperApiEar("groq", "Groq Whisper", "https://api.groq.com/openai/v1/audio/transcriptions",
                                           "whisper-large-v3", self._key("groq"))
        if self._key("openai"):
            ears["openai"] = E.WhisperApiEar("openai", "OpenAI", "https://api.openai.com/v1/audio/transcriptions",
                                             "gpt-4o-transcribe", self._key("openai"))
        if self._key("gemini"):
            ears["gemini"] = E.GeminiEar(self._key("gemini"))
        if E.local_installed():
            ears["local"] = self.local_ear()
        return ears

    def ear_order(self) -> list[Any]:
        """Your pick first, then the rest as fallbacks. Auto prefers fast cloud ears, then this machine."""
        choice = self.conf()["ear"]
        if choice == "browser":
            return []
        ears = self.available_ears()
        order = ["groq", "openai", "gemini", "local"]
        if choice in ears:
            order.remove(choice)
            order.insert(0, choice)
        return [ears[k] for k in order if k in ears]

    def hint(self) -> str:
        names = {self.c.settings.get("assistant_name") or "AgentX", "AgentX"}
        return ", ".join(sorted(names))

    async def transcribe(self, audio: bytes, filename: str = "audio.webm", draft: str = "") -> E.Heard:
        if not audio:
            raise AppError("Không có âm thanh")
        if len(audio) > E.MAX_AUDIO:
            raise AppError("File âm thanh quá lớn (tối đa 24 MB)")
        lang = self.conf()["lang"]
        language = None if lang == "auto" else lang
        errors = []
        for ear in self.ear_order():
            try:
                heard = await ear.transcribe(audio, filename, language, self.hint())
                heard.text = drop_phantoms(heard.text)
                if not heard.text and draft.strip():
                    return E.Heard(draft.strip(), "browser", language or "")
                return heard
            except Exception as exc:  # noqa: BLE001 - try the next ear
                log.warning("ear %s failed: %s", ear.id, exc)
                errors.append(f"{ear.name}: {exc}")
        if draft.strip():  # the browser already heard something: better than nothing
            return E.Heard(draft.strip(), "browser", language or "")
        if errors:
            raise AppError("Không nhận được giọng nói. " + "; ".join(errors)[:400], 502)
        raise AppError("Chưa có bộ nhận giọng nói trên máy chủ. Cài Whisper trên máy hoặc thêm khoá Groq/OpenAI/Gemini "
                       "ở Cài đặt › Giọng nói.", 409)

    # ---- speakers ------------------------------------------------------------------------------
    def pick_voice(self, text: str, voice: str | None = None) -> tuple[str, str]:
        """(engine, voice id) for this text."""
        conf = self.conf()
        engine = conf["tts"]
        if (engine == "openai" and not self._key("openai")) or (engine == "elevenlabs" and not self.eleven()["api_key"]):
            engine = "edge"
        chosen = voice or conf["voice"]
        if engine == "elevenlabs":
            ids = [v["id"] for v in self.eleven()["voices"]]
            return "elevenlabs", chosen if chosen in ids else (ids[0] if ids else S.ELEVEN_DEFAULT_VOICE)
        if engine == "openai":
            ids = {v.id for v in S.OPENAI_VOICES}
            return "openai", chosen if chosen in ids else "alloy"
        if chosen in {v.id for v in S.EDGE_VOICES}:
            return "edge", chosen
        lang = "vi" if is_vietnamese(text) else "en"
        return "edge", S.EDGE_AUTO[(lang, conf["gender"])]

    async def speak(self, text: str, voice: str | None = None, rate: float | None = None) -> tuple[bytes, str]:
        """MP3 for the text, from the cache when the same words were spoken before."""
        said = speakable(text)[:4000]
        if not said:
            raise AppError("Không có gì để đọc")
        rate = max(0.7, min(float(rate or self.conf()["rate"]), 1.6))
        engine, vid = self.pick_voice(said, voice)
        key = hashlib.sha1(f"{engine}|{vid}|{rate:.2f}|{said}".encode()).hexdigest()
        path = self.cache_dir / f"{key}.mp3"
        if path.exists():
            path.touch()
            return path.read_bytes(), vid
        try:
            if engine in ("openai", "elevenlabs"):
                try:
                    if engine == "openai":
                        data = await S.openai_speak(said, vid, rate, self._key("openai"))
                    else:
                        el = self.eleven()
                        data = await S.eleven_speak(said, vid, rate, el["api_key"], el["model"], is_vietnamese(said))
                except S.SpeakError as exc:  # a paid voice that fails falls back to a free one, same gender
                    log.warning("%s tts failed, using edge: %s", engine, exc)
                    engine, vid = "edge", S.EDGE_AUTO[("vi" if is_vietnamese(said) else "en", self.conf()["gender"])]
                    data = await S.edge_speak(said, vid, rate)
            else:
                data = await S.edge_speak(said, vid, rate)
        except S.SpeakError as exc:
            raise AppError(str(exc), 502) from exc
        key = hashlib.sha1(f"{engine}|{vid}|{rate:.2f}|{said}".encode()).hexdigest()  # the voice actually used
        self._store(self.cache_dir / f"{key}.mp3", data)
        return data, vid

    def _store(self, path: Path, data: bytes) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        files = sorted(self.cache_dir.glob("*.mp3"), key=lambda p: p.stat().st_mtime)
        for old in files[:-CACHE_FILES]:
            old.unlink(missing_ok=True)

    # ---- on-device Whisper ---------------------------------------------------------------------
    def local_status(self) -> dict[str, Any]:
        installed = E.local_installed()
        ear = self.local_ear()
        ready = installed and ear.model_ready()
        state = self.install["state"]
        if state in ("idle", "done"):
            state = "ready" if ready else ("installed" if installed else "missing")
        return {"installed": installed, "model": ear.size, "model_ready": ready, "state": state,
                "error": self.install["error"]}

    async def install_local(self) -> None:
        """pip install faster-whisper, then load the model once so it downloads now rather than on your first word."""
        if self.install["state"] in ("installing", "downloading"):
            return
        self.install = {"state": "installing", "error": "", "started_at": time.time()}
        self.c.bus.publish("voice.changed", {})
        try:
            if not E.local_installed():
                proc = await asyncio.create_subprocess_exec(sys.executable, "-m", "pip", "install", "-q", "faster-whisper",
                                                            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
                out, _ = await proc.communicate()
                if proc.returncode:
                    raise RuntimeError(out.decode(errors="replace")[-400:])
                import importlib
                importlib.invalidate_caches()
            self.install["state"] = "downloading"
            self.c.bus.publish("voice.changed", {})
            await asyncio.to_thread(self.local_ear().load)
            self.install["state"] = "done"
        except Exception as exc:  # noqa: BLE001
            log.warning("whisper install failed: %s", exc)
            self.install = {"state": "error", "error": str(exc)[:400], "started_at": 0}
        self.c.bus.publish("voice.changed", {})

    def options(self) -> dict[str, Any]:
        ears = self.available_ears()
        order = self.ear_order()
        return {
            "settings": self.conf(),
            "ears": [{"id": k, "name": v.name} for k, v in ears.items()],
            "active_ear": order[0].id if order else "browser",
            "keys": {**{p: bool(self._key(p)) for p in ("groq", "openai", "gemini")},
                     "elevenlabs": bool(self.eleven()["api_key"])},
            "local": self.local_status(),
            "voices": {"edge": [v.__dict__ for v in S.EDGE_VOICES], "openai": [v.__dict__ for v in S.OPENAI_VOICES],
                       "elevenlabs": self.eleven()["voices"]},
            "eleven_model": self.eleven()["model"],
            "eleven_models": [{"id": k, "vi": v} for k, v in S.ELEVEN_MODELS.items()],
            "models": list(E.LOCAL_MODELS),
            "realtime": [{"id": d.id, "name": d.name, "models": list(d.models), "voices": list(d.voices),
                          "ready": bool(self._key(d.key_provider))} for d in R.REALTIME.values()],
        }
