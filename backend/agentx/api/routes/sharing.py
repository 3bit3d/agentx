"""Page watches, share links (and the public page a share link opens), brain backup to GitHub."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agentx.api.deps import current_user, get_container
from agentx.container import Container
from agentx.core.errors import NotFound

router = APIRouter(prefix="/api", tags=["sharing"], dependencies=[Depends(current_user)])
public = APIRouter(prefix="/api/public", tags=["public"])


class WatchBody(BaseModel):
    name: str = Field("", max_length=120)
    url: str = Field(min_length=8, max_length=2000)
    mode: Literal["change", "contains", "below"] = "change"
    target: str = Field("", max_length=200)
    interval_min: int = Field(60, ge=5, le=10080)


class WatchPatch(BaseModel):
    name: str | None = Field(None, max_length=120)
    url: str | None = Field(None, max_length=2000)
    mode: Literal["change", "contains", "below"] | None = None
    target: str | None = Field(None, max_length=200)
    interval_min: int | None = Field(None, ge=5, le=10080)
    enabled: bool | None = None


class ShareBody(BaseModel):
    kind: Literal["chat", "note"]
    id: str = Field(min_length=1, max_length=500)  # chat session id, or note path
    brain: str | None = None
    days: int = 7
    upto: int | None = None  # share a chat only up to this message


@router.get("/watches")
def watches(c: Container = Depends(get_container)):
    return c.watches.list()


@router.post("/watches")
async def create_watch(body: WatchBody, c: Container = Depends(get_container)):
    w = c.watches.create(body.name, body.url, body.mode, body.target, body.interval_min)
    await c.watches.check(w["id"])  # first visit sets the baseline and shows at once whether the page is reachable
    return next(x for x in c.watches.list() if x["id"] == w["id"])


@router.patch("/watches/{wid}")
def patch_watch(wid: int, body: WatchPatch, c: Container = Depends(get_container)):
    c.watches.update(wid, **body.model_dump(exclude_none=True))
    return next(x for x in c.watches.list() if x["id"] == wid)


@router.post("/watches/{wid}/check")
async def check_watch(wid: int, c: Container = Depends(get_container)):
    if not c.watches.get(wid):
        raise NotFound("Không tìm thấy")
    return await c.watches.check(wid)


@router.delete("/watches/{wid}")
def delete_watch(wid: int, c: Container = Depends(get_container)):
    c.watches.delete(wid)
    return {"ok": True}


@router.get("/shares")
def shares(c: Container = Depends(get_container)):
    return c.shares.list()


@router.post("/shares")
def create_share(body: ShareBody, c: Container = Depends(get_container)):
    if body.kind == "chat":
        return c.shares.share_chat(body.id, body.days, body.upto)
    return c.shares.share_note(body.brain or c.settings.get("active_brain"), body.id, body.days)


@router.delete("/shares/{token}")
def revoke_share(token: str, c: Container = Depends(get_container)):
    c.shares.revoke(token)
    return {"ok": True}


class BackupBody(BaseModel):
    repo: str = Field("", max_length=200)
    auto: bool = False


class RestoreBody(BaseModel):
    sha: str = Field(min_length=40, max_length=40)


@router.get("/backup")
def backup_status(c: Container = Depends(get_container)):
    return c.backup.status()


@router.put("/backup")
async def backup_configure(body: BackupBody, c: Container = Depends(get_container)):
    return await c.backup.configure(body.repo, body.auto)


@router.post("/backup/run")
async def backup_run(c: Container = Depends(get_container)):
    return {"results": await c.backup.backup_all(), **c.backup.status()}


@router.get("/backup/{brain}/versions")
async def backup_versions(brain: str, c: Container = Depends(get_container)):
    c.brains.get(brain)
    return await c.backup.versions(brain)


@router.post("/backup/{brain}/restore")
async def backup_restore(brain: str, body: RestoreBody, c: Container = Depends(get_container)):
    c.brains.get(brain)
    return await c.backup.restore(brain, body.sha)


@public.get("/share/{token}")
def open_share(token: str, c: Container = Depends(get_container)):
    return c.shares.open(token)
