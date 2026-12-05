"""Ears: speech to text. Cloud ears use the API keys saved on the Models page; the local ear runs Whisper on this machine."""
from __future__ import annotations

import asyncio
import base64
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

LOCAL_MODELS = ("tiny", "base", "small", "medium")
MAX_AUDIO = 24 * 1024 * 1024


class EarError(Exception):
    pass


@dataclass
class Heard:
    text: str
    ear: str
    language: str = ""


class Ear(Protocol):
    id: str
    name: str

    async def transcribe(self, audio: bytes, filename: str, language: str | None, hint: str) -> Heard: ...


def whisper_prompt(names: str, language: str | None) -> str:
    """Whisper copies the style of its prompt: bare names make it Title Case short phrases, a full sentence keeps
    normal casing and diacritics while still teaching it how the names are spelled."""
    if not names:
        return ""
    if language == "en":
        return f"A message to the assistant {names}, written with correct spelling and punctuation."
    return f"Câu nói gửi trợ lý {names}, viết đúng chính tả tiếng Việt có dấu."


def _mime(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower()
    return {"webm": "audio/webm", "ogg": "audio/ogg", "oga": "audio/ogg", "mp3": "audio/mpeg", "m4a": "audio/mp4",
            "mp4": "audio/mp4", "wav": "audio/wav"}.get(ext, "application/octet-stream")


class WhisperApiEar:
    """OpenAI-style /audio/transcriptions (Groq and OpenAI speak the same protocol)."""

    def __init__(self, id: str, name: str, url: str, model: str, key: str) -> None:
        self.id, self.name, self.url, self.model, self.key = id, name, url, model, key

    async def transcribe(self, audio: bytes, filename: str, language: str | None, hint: str) -> Heard:
        data: dict[str, Any] = {"model": self.model, "response_format": "json", "temperature": "0"}
        if language:
            data["language"] = language
        if hint:
            data["prompt"] = whisper_prompt(hint, language)
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(self.url, headers={"Authorization": f"Bearer {self.key}"}, data=data,
                                  files={"file": (filename, audio, _mime(filename))})
        if r.status_code != 200:
            raise EarError(f"{self.name} HTTP {r.status_code}: {r.text[:200]}")
        return Heard(r.json().get("text", "").strip(), self.id, language or "")


class GeminiEar:
    id, name = "gemini", "Gemini"

    def __init__(self, key: str) -> None:
        self.key = key

    async def transcribe(self, audio: bytes, filename: str, language: str | None, hint: str) -> Heard:
        ask = ("Transcribe this recording exactly as spoken, in the language spoken. Output only the transcript, "
               "nothing else. If nobody speaks, output nothing.")
        if hint:
            ask += f" Names that may appear: {hint}."
        body = {"contents": [{"parts": [{"inline_data": {"mime_type": _mime(filename), "data": base64.b64encode(audio).decode()}},
                                        {"text": ask}]}],
                "generationConfig": {"temperature": 0}}
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
                                  headers={"x-goog-api-key": self.key}, json=body)
        if r.status_code != 200:
            raise EarError(f"Gemini HTTP {r.status_code}: {r.text[:200]}")
        parts = (r.json().get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        return Heard("".join(p.get("text", "") for p in parts).strip(), self.id, language or "")


def local_installed() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def decode_audio(path_or_bytes: Any):
    """Any container (webm, ogg, mp3, m4a, wav) to 16 kHz mono float32, as Whisper wants it.

    Done here rather than by faster-whisper, whose own decoder breaks on newer PyAV releases."""
    import io

    import av
    import numpy as np

    src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, bytes) else str(path_or_bytes)
    with av.open(src) as container:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        frames = []
        for frame in container.decode(audio=0):
            frames += [f.to_ndarray() for f in resampler.resample(frame)]
        frames += [f.to_ndarray() for f in resampler.resample(None)]
    if not frames:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(frames, axis=1).flatten().astype(np.float32) / 32768.0


class LocalEar:
    """faster-whisper on the CPU. One model stays loaded; one transcription at a time so a weak machine is not swamped."""
    id, name = "local", "Whisper trên máy"
    _models: dict[str, Any] = {}
    _lock = threading.Lock()

    def __init__(self, root: Path, size: str = "small") -> None:
        self.root, self.size = root, size if size in LOCAL_MODELS else "small"

    def model_ready(self) -> bool:
        snap = self.root / f"models--Systran--faster-whisper-{self.size}" / "snapshots"
        return any(snap.glob("*/model.bin")) if snap.exists() else False

    def load(self):
        with self._lock:
            if self.size not in self._models:
                from faster_whisper import WhisperModel
                self._models.clear()  # switching size: free the old one first
                self._models[self.size] = WhisperModel(self.size, device="cpu", compute_type="int8",
                                                       download_root=str(self.root))
            return self._models[self.size]

    def _run(self, audio: bytes, language: str | None, hint: str) -> Heard:
        try:
            samples = decode_audio(audio)
        except Exception as exc:
            raise EarError(f"Không đọc được file âm thanh: {exc}") from exc
        if len(samples) < 1600:  # under 0.1 s
            return Heard("", self.id, language or "")
        model = self.load()
        with self._lock:
            segments, info = model.transcribe(samples, language=language, beam_size=5, vad_filter=True,
                                              initial_prompt=whisper_prompt(hint, language) or None, condition_on_previous_text=False)
            text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.8)
        return Heard(text.strip(), self.id, info.language)

    async def transcribe(self, audio: bytes, filename: str, language: str | None, hint: str) -> Heard:
        return await asyncio.to_thread(self._run, audio, language, hint)
