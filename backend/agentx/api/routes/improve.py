"""Verified self-improvement: test cases per agent or skill, experiments, apply and revert."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agentx.api.deps import brain_name, current_user, get_container
from agentx.container import Container

router = APIRouter(prefix="/api/improve", tags=["improve"], dependencies=[Depends(current_user)])

Kind = Literal["agent", "skill"]


class Case(BaseModel):
    id: str | None = Field(None, max_length=40)
    prompt: str = Field(max_length=4000)
    criteria: list[str] = Field(default_factory=list, max_length=8)
    source: str = Field("owner", max_length=20)


class CasesBody(BaseModel):
    cases: list[Case] = Field(max_length=30)


class RunBody(BaseModel):
    kind: Kind
    slug: str = Field(min_length=1, max_length=120)
    goal: str = Field("", max_length=1000)


class RevertBody(BaseModel):
    force: bool = False


@router.get("/targets")
def targets(brain: str | None = None, c: Container = Depends(get_container)):
    return c.improver.targets(brain_name(c, brain))


@router.get("/cases/{kind}/{slug}")
def cases(kind: Kind, slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    b = brain_name(c, brain)
    t = c.improver.target(b, kind, slug)
    return {"name": t["name"], "text": t["text"], "cases": c.improver.cases(b, kind, slug)}


@router.put("/cases/{kind}/{slug}")
def save_cases(kind: Kind, slug: str, body: CasesBody, brain: str | None = None, c: Container = Depends(get_container)):
    return c.improver.save_cases(brain_name(c, brain), kind, slug, [x.model_dump() for x in body.cases])


@router.post("/cases/{kind}/{slug}/suggest")
async def suggest(kind: Kind, slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    return await c.improver.suggest_cases(brain_name(c, brain), kind, slug)


@router.get("/experiments")
def experiments(kind: Kind | None = None, slug: str = "", brain: str | None = None, c: Container = Depends(get_container)):
    return c.improver.list(brain_name(c, brain), kind or "", slug)


@router.post("/experiments")
async def run(body: RunBody, brain: str | None = None, c: Container = Depends(get_container)):
    return c.improver.start(brain_name(c, brain), body.kind, body.slug, body.goal)


@router.get("/experiments/{eid}")
def experiment(eid: int, c: Container = Depends(get_container)):
    return c.improver.get(eid)


@router.delete("/experiments/{eid}")
def delete(eid: int, c: Container = Depends(get_container)):
    c.improver.delete(eid)
    return {"ok": True}


@router.post("/experiments/{eid}/cancel")
def cancel(eid: int, c: Container = Depends(get_container)):
    c.improver.cancel(eid)
    return {"ok": True}


@router.post("/experiments/{eid}/apply")
def apply(eid: int, c: Container = Depends(get_container)):
    return c.improver.apply(eid)


@router.post("/experiments/{eid}/revert")
def revert(eid: int, body: RevertBody, c: Container = Depends(get_container)):
    return c.improver.revert(eid, body.force)
