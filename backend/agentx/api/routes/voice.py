"""Voice: options and settings, speech to text, text to speech, on-device Whisper install."""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from agentx.api.deps import current_user, get_container
from agentx.container import Container

router = APIRouter(prefix="/api/voice", tags=["voice"], dependencies=[Depends(current_user)])


class SpeakBody(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    voice: str | None = None
    rate: float | None = None


class SettingsBody(BaseModel):
    values: dict[str, Any]


@router.get("/options")
def options(c: Container = Depends(get_container)):
    return c.voice.options()


@router.put("/settings")
def update_settings(body: SettingsBody, c: Container = Depends(get_container)):
    c.voice.update(body.values)
    return c.voice.options()


@router.post("/stt")
async def stt(file: UploadFile = File(...), draft: str = Form(""), c: Container = Depends(get_container)):
    audio = await file.read()
    heard = await c.voice.transcribe(audio, file.filename or "audio.webm", draft)
    return {"text": heard.text, "ear": heard.ear, "language": heard.language}


@router.post("/tts")
async def tts(body: SpeakBody, c: Container = Depends(get_container)):
    """POST, not GET: answers can be long and should not sit in URLs and server logs."""
    data, voice = await c.voice.speak(body.text, body.voice, body.rate)
    return Response(data, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400", "X-Voice": voice})


@router.post("/local/install")
async def install_local(c: Container = Depends(get_container)):
    asyncio.create_task(c.voice.install_local())
    return c.voice.local_status() | {"state": "installing"}
