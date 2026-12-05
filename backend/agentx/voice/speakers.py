"""Speakers: text to speech. Microsoft Edge voices need no account; OpenAI voices use the saved API key."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

import httpx


class SpeakError(Exception):
    pass


@dataclass(frozen=True)
class VoiceDef:
    id: str
    name: str
    lang: str  # vi | en | multi
    gender: str  # female | male


EDGE_VOICES = [
    VoiceDef("vi-VN-HoaiMyNeural", "Hoài My", "vi", "female"),
    VoiceDef("vi-VN-NamMinhNeural", "Nam Minh", "vi", "male"),
    VoiceDef("en-US-EmmaMultilingualNeural", "Emma", "multi", "female"),
    VoiceDef("en-US-AvaMultilingualNeural", "Ava", "multi", "female"),
    VoiceDef("en-US-AndrewMultilingualNeural", "Andrew", "multi", "male"),
    VoiceDef("en-US-BrianMultilingualNeural", "Brian", "multi", "male"),
]
OPENAI_VOICES = [VoiceDef(v, v.title(), "multi", g) for v, g in (
    ("alloy", "female"), ("ash", "male"), ("ballad", "male"), ("coral", "female"), ("echo", "male"), ("fable", "male"),
    ("nova", "female"), ("onyx", "male"), ("sage", "female"), ("shimmer", "female"), ("verse", "male"))]
# "auto" picks by the language of each answer, keeping the gender of the voice you chose.
EDGE_AUTO = {("vi", "female"): "vi-VN-HoaiMyNeural", ("vi", "male"): "vi-VN-NamMinhNeural",
             ("en", "female"): "en-US-EmmaMultilingualNeural", ("en", "male"): "en-US-AndrewMultilingualNeural"}


async def edge_speak(text: str, voice: str, rate: float, timeout: float = 25) -> bytes:
    import edge_tts

    pct = round((rate - 1) * 100)
    last: Exception | None = None
    for attempt in range(2):  # the service drops a connection now and then; one retry with the same voice
        try:
            async def run() -> bytes:
                out = bytearray()
                async for chunk in edge_tts.Communicate(text, voice, rate=f"{pct:+d}%").stream():
                    if chunk["type"] == "audio":
                        out += chunk["data"]
                return bytes(out)
            data = await asyncio.wait_for(run(), timeout)
            if data:
                return data
            last = SpeakError("Edge trả về âm thanh rỗng")
        except Exception as exc:  # noqa: BLE001 - network, rate limit or a voice the service refuses
            last = exc
        if attempt == 0:
            await asyncio.sleep(0.4)
    raise SpeakError(f"Giọng Edge lỗi: {last}")


async def openai_speak(text: str, voice: str, rate: float, key: str) -> bytes:
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post("https://api.openai.com/v1/audio/speech", headers={"Authorization": f"Bearer {key}"},
                              json={"model": "gpt-4o-mini-tts", "voice": voice or "alloy", "input": text,
                                    "response_format": "mp3", "speed": max(0.5, min(rate, 2.0))})
    if r.status_code != 200:
        raise SpeakError(f"OpenAI TTS HTTP {r.status_code}: {r.text[:200]}")
    return r.content
