"""Teams: setup (stored in the brain) and the jobs given to them."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agentx.api.deps import brain_name, current_user, get_container
from agentx.brain.knowledge import TeamStore
from agentx.container import Container
from agentx.core.errors import NotFound

router = APIRouter(prefix="/api/teams", tags=["teams"], dependencies=[Depends(current_user)])


class Member(BaseModel):
    agent: str
    duty: str = ""


class Review(BaseModel):
    enabled: bool = True
    min_score: int = Field(7, ge=1, le=10)
    retries: int = Field(1, ge=0, le=3)


class TeamBody(BaseModel):
    slug: str = ""
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    lead: str
    members: list[Member] = []
    approve_plan: bool = False
    parallel: bool = True
    mode: str = Field("auto", pattern="^(suggest|auto|full)$")
    max_steps: int = Field(6, ge=1, le=10)
    review: Review = Review()
    notes: str = ""


class JobBody(BaseModel):
    goal: str = Field(min_length=1, max_length=20_000)
    title: str = Field("", max_length=120)


class PlanStep(BaseModel):
    title: str = ""
    agent: str
    instructions: str = Field(min_length=1)
    after: list[int] = []


class ApproveBody(BaseModel):
    steps: list[PlanStep] | None = None


class RedoBody(BaseModel):
    note: str = Field("", max_length=4000)


# ---- teams -------------------------------------------------------------------------------------
@router.get("")
def list_teams(brain: str | None = None, c: Container = Depends(get_container)) -> list[dict[str, Any]]:
    b = brain_name(c, brain)
    active = c.team_runs.counts(b)
    return [{**t, "active": active.get(t["slug"], 0)} for t in TeamStore(c.brains.get(b)).list()]


@router.post("")
def save_team(body: TeamBody, brain: str | None = None, c: Container = Depends(get_container)):
    return TeamStore(c.brains.get(brain_name(c, brain))).save(body.model_dump())


@router.delete("/{slug}")
def delete_team(slug: str, brain: str | None = None, c: Container = Depends(get_container)):
    TeamStore(c.brains.get(brain_name(c, brain))).delete(slug)
    return {"ok": True}


# ---- jobs --------------------------------------------------------------------------------------
@router.get("/runs")
def list_runs(team: str | None = None, brain: str | None = None, c: Container = Depends(get_container)):
    return c.team_runs.list(brain_name(c, brain), team)


@router.post("/{slug}/runs")
async def start_run(slug: str, body: JobBody, brain: str | None = None, c: Container = Depends(get_container)):
    return c.teams.start(brain_name(c, brain), slug, body.goal, body.title)


def _run(c: Container, rid: int) -> dict[str, Any]:
    run = c.team_runs.get(rid, steps=True)
    if not run:
        raise NotFound("Không tìm thấy việc của đội")
    return run


@router.get("/runs/{rid}")
def get_run(rid: int, c: Container = Depends(get_container)):
    return _run(c, rid)


@router.post("/runs/{rid}/approve")
async def approve(rid: int, body: ApproveBody, c: Container = Depends(get_container)):
    _run(c, rid)
    return c.teams.approve(rid, [s.model_dump() for s in body.steps] if body.steps is not None else None)


@router.post("/runs/{rid}/cancel")
async def cancel(rid: int, c: Container = Depends(get_container)):
    return c.teams.cancel(rid)


@router.post("/runs/{rid}/resume")
async def resume(rid: int, c: Container = Depends(get_container)):
    return c.teams.resume(rid)


@router.post("/runs/{rid}/accept")
async def accept(rid: int, c: Container = Depends(get_container)):
    return c.teams.accept(rid)


@router.post("/runs/{rid}/steps/{idx}/redo")
async def redo(rid: int, idx: int, body: RedoBody, c: Container = Depends(get_container)):
    return c.teams.redo_step(rid, idx, body.note)


@router.delete("/runs/{rid}")
async def delete_run(rid: int, c: Container = Depends(get_container)):
    c.teams.delete(rid)
    return {"ok": True}
