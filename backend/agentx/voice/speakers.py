"""Speakers: text to speech. Microsoft Edge voices need no account; OpenAI and ElevenLabs voices use a saved API key."""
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


# ---- ElevenLabs --------------------------------------------------------------------------------
ELEVEN_API = "https://api.elevenlabs.io"
ELEVEN_DEFAULT_VOICE = "21m00Tcm4TlvDq8ikWAM"  # a premade voice every account has
# model id -> speaks Vietnamese. Flash v2.5 is fast, cheap and covers Vietnamese; Multilingual v2 does not.
ELEVEN_MODELS = {"eleven_flash_v2_5": True, "eleven_v3": True, "eleven_turbo_v2_5": True, "eleven_multilingual_v2": False}
ELEVEN_DEFAULT_MODEL = "eleven_flash_v2_5"


def eleven_model(model: str, vietnamese: bool) -> str:
    if model not in ELEVEN_MODELS or (vietnamese and not ELEVEN_MODELS[model]):
        return ELEVEN_DEFAULT_MODEL
    return model


async def eleven_voices(key: str) -> list[dict[str, str]]:
    """The account's voices: its own (cloned, designed) first, then premade, each by name."""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(f"{ELEVEN_API}/v1/voices", headers={"xi-api-key": key})
    except httpx.HTTPError as exc:
        raise SpeakError(f"Không kết nối được ElevenLabs: {exc}") from exc
    if r.status_code in (401, 403):
        raise SpeakError("Khoá ElevenLabs không đúng hoặc thiếu quyền đọc giọng (voices_read)")
    if r.status_code >= 400:
        raise SpeakError(f"ElevenLabs HTTP {r.status_code}: {r.text[:200]}")
    rows = []
    for x in (r.json() or {}).get("voices") or []:
        if isinstance(x, dict) and x.get("voice_id"):
            labels = x.get("labels") or {}
            rows.append({"id": str(x["voice_id"]), "name": str(x.get("name") or x["voice_id"]),
                         "lang": "multi", "gender": "male" if labels.get("gender") == "male" else "female",
                         "category": str(x.get("category") or "")})
    return sorted(rows, key=lambda v: (v["category"] == "premade", v["name"].lower()))


async def eleven_speak(text: str, voice: str, rate: float, key: str, model: str, vietnamese: bool) -> bytes:
    body = {"text": text, "model_id": eleven_model(model, vietnamese),
            "voice_settings": {"speed": max(0.7, min(rate, 1.2))}}
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{ELEVEN_API}/v1/text-to-speech/{voice or ELEVEN_DEFAULT_VOICE}",
                              headers={"xi-api-key": key, "accept": "audio/mpeg"}, json=body,
                              params={"output_format": "mp3_44100_128"})
    if r.status_code != 200:
        raise SpeakError(f"ElevenLabs HTTP {r.status_code}: {r.text[:200]}")
    return r.content
