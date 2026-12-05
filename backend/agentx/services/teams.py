"""Teams: several agents working on one job.

    owner gives a job ─▶ lead plans the steps ─▶ (owner approves the plan, if the team asks for it)
        ─▶ members work the steps (in parallel where the plan allows) ─▶ lead scores each step, a weak step is
        redone with the lead's notes ─▶ lead writes the final result ─▶ done, or "review" when a step stayed weak

Kept simple on purpose: one run table, one step table, one loop. Everything an agent does goes through
``ChatService.complete``, so budgets, the run ledger and agent status work for team steps the same as for tasks.
Nothing the agents write can change the team's limits: step count, score and retries come from the team settings.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import TYPE_CHECKING, Any

from agentx.brain.knowledge import AgentStore, TeamStore
from agentx.core.errors import AppError, NotFound
from agentx.repositories.team_repo import FINISHED_STEP

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.teams")
PARALLEL = 3          # steps of one run working at the same time
OUTPUT_CHARS = 6000   # how much of an earlier step's output a later step sees

PLAN_PROMPT = """You lead the team "{team}". Split the owner's job into steps for your team members.

Team members (use these ids exactly):
{members}
{notes}
Rules:
- At most {max_steps} steps; fewer is better when the job is small. One member per step.
- Give each step to the member whose role fits it best. You may give steps to yourself.
- Instructions must stand on their own: the member sees the job, their step and the results of the steps it waits for.
- "after" lists the numbers of earlier steps whose results this step needs. Steps that need nothing from each other
  have no "after" between them and run at the same time.
- Do not add a final "combine everything" step: you write the final result yourself from all step results.
- Write titles and instructions in the same language as the job.

The owner's job:
{goal}

Answer ONLY with JSON:
{{"steps": [{{"title": "...", "agent": "<member id>", "instructions": "...", "after": [<step numbers>]}}]}}"""

STEP_PROMPT = """# Team job: {title}
You are working in the team "{team}" (lead: {lead}). The whole job, for context:
{goal}

# Your step {idx} of {total}: {step_title}
{instructions}
{inputs}
Do only your step, completely. End with your result in a form the lead can use directly."""

REVIEW_PROMPT = """You lead the team "{team}". Review the work a member did on one step of the owner's job.

The owner's job:
{goal}

Step {idx}: {step_title} (done by {agent})
Instructions:
{instructions}

The member's result:
{output}

Score how well the result does what the step asked: complete, correct, nothing made up, usable for the next steps.
Answer ONLY with JSON:
{{"score": <integer 1-10>, "notes": "<2-3 short sentences in Vietnamese: what is good and exactly what to fix>"}}"""

FINAL_PROMPT = """You lead the team "{team}". Your team has finished all steps of the owner's job.
Write the final result for the owner from the step results below: one complete, well-structured answer that does
what the job asked (not a summary of who did what). Keep the real content: numbers, names, findings, text.
{weak}
The owner's job:
{goal}

# Step results
{results}"""


def parse_json(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def clean_plan(raw: Any, members: set[str], lead: str, max_steps: int) -> list[dict[str, Any]]:
    """Make a plan safe to run: known members only, at most ``max_steps``, and "after" pointing only at earlier
    steps (so a plan can never wait on itself). Raises AppError when nothing usable is left."""
    items = raw.get("steps") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise AppError("Kế hoạch không có bước nào")
    steps: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        instructions = str(item.get("instructions") or "").strip()
        title = str(item.get("title") or "").strip() or instructions[:60]
        if not instructions:
            continue
        agent = str(item.get("agent") or "").strip()
        n = len(steps) + 1
        after = []
        for a in item.get("after") or []:
            try:
                k = int(a)
            except (TypeError, ValueError):
                continue
            if 1 <= k < n and k not in after:
                after.append(k)
        steps.append({"title": title[:120], "instructions": instructions[:8000],
                      "agent": agent if agent in members else lead, "after": after})
        if len(steps) >= max_steps:
            break
    if not steps:
        raise AppError("Kế hoạch không có bước nào dùng được")
    return steps


class TeamService:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.jobs: dict[int, asyncio.Task] = {}

    # ---- helpers -----------------------------------------------------------------------------
    def team(self, brain: str, slug: str) -> dict[str, Any]:
        team = TeamStore(self.c.brains.get(brain)).get(slug)
        agents = {a["slug"]: a for a in AgentStore(self.c.brains.get(brain)).list()}
        if team["lead"] not in agents:
            raise AppError(f"Trưởng nhóm “{team['lead']}” không còn trong danh sách trợ lý")
        team["members"] = [m for m in team["members"] if m["agent"] in agents]
        team["agents"] = agents
        return team

    def changed(self, rid: int) -> None:
        self.c.bus.publish("teams.changed", {"id": rid})

    def _spawn(self, rid: int, coro) -> None:
        old = self.jobs.get(rid)
        if old and not old.done():
            raise AppError("Việc này đang chạy")
        job = asyncio.get_running_loop().create_task(coro)
        self.jobs[rid] = job
        job.add_done_callback(lambda _: self.jobs.pop(rid, None) if self.jobs.get(rid) is job else None)

    def _run(self, rid: int) -> dict[str, Any]:
        run = self.c.team_runs.get(rid, steps=True)
        if not run:
            raise NotFound("Không tìm thấy việc của đội")
        return run

    def _finish(self, rid: int, status: str, **fields: Any) -> None:
        self.c.team_runs.update(rid, status=status, finished_at=time.time(), **fields)
        self.changed(rid)

    # ---- public actions ----------------------------------------------------------------------
    def start(self, brain: str, slug: str, goal: str, title: str = "") -> dict[str, Any]:
        team = self.team(brain, slug)
        goal = goal.strip()
        if not goal:
            raise AppError("Hãy mô tả việc cần làm")
        title = (title.strip() or goal.splitlines()[0])[:120]
        run = self.c.team_runs.create(brain, slug, team["name"], title, goal)
        self._spawn(run["id"], self._plan_and_go(run["id"]))
        self.changed(run["id"])
        return run

    def approve(self, rid: int, steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        run = self._run(rid)
        if run["status"] != "approval":
            raise AppError("Kế hoạch này không chờ duyệt")
        if steps is not None:
            team = self.team(run["brain"], run["team"])
            plan = clean_plan(steps, {m["agent"] for m in team["members"]}, team["lead"], team["max_steps"])
            self.c.team_runs.set_plan(rid, plan)
        self.c.team_runs.update(rid, status="running", error="")
        self._spawn(rid, self._work(rid))
        self.changed(rid)
        return self._run(rid)

    def cancel(self, rid: int) -> dict[str, Any]:
        run = self._run(rid)
        job = self.jobs.get(rid)
        if job and not job.done():
            job.cancel()
        if run["status"] in ("planning", "running", "approval", "interrupted"):
            for s in run["steps"]:
                if s["status"] == "running":
                    self.c.team_runs.update_step(s["id"], status="pending")
            self._finish(rid, "cancelled", error="Đã dừng theo yêu cầu của bạn")
        return self._run(rid)

    def resume(self, rid: int) -> dict[str, Any]:
        """Pick up an interrupted, failed or stopped job: finished steps are kept, the rest run again."""
        run = self._run(rid)
        if run["status"] not in ("interrupted", "failed", "cancelled"):
            raise AppError("Chỉ chạy tiếp được việc đã dừng hoặc bị lỗi")
        if not run["steps"]:
            self.c.team_runs.update(rid, status="planning", error="", finished_at=None)
            self._spawn(rid, self._plan_and_go(rid))
        else:
            for s in run["steps"]:
                if s["status"] not in FINISHED_STEP:
                    self.c.team_runs.update_step(s["id"], status="pending", error="")
            self.c.team_runs.update(rid, status="running", error="", finished_at=None)
            self._spawn(rid, self._work(rid))
        self.changed(rid)
        return self._run(rid)

    def redo_step(self, rid: int, idx: int, note: str) -> dict[str, Any]:
        """The owner asks for one step again, with their note. Steps that used its result run again too,
        and the lead writes a new final result."""
        run = self._run(rid)
        if run["status"] not in ("review", "done", "failed"):
            raise AppError("Chỉ yêu cầu làm lại khi việc đã xong hoặc đang chờ bạn duyệt")
        steps = {s["idx"]: s for s in run["steps"]}
        if idx not in steps:
            raise NotFound("Không có bước này")
        again = {idx}
        for s in run["steps"]:  # steps are in order, so one pass finds everything downstream
            if set(s["after"]) & again:
                again.add(s["idx"])
        for k in again:
            s = steps[k]
            fields: dict[str, Any] = {"status": "pending", "error": ""}
            if k == idx and note.strip():
                fields["instructions"] = f"{s['instructions']}\n\nGhi chú của chủ khi yêu cầu làm lại:\n{note.strip()}"
            self.c.team_runs.update_step(s["id"], **fields)
        self.c.team_runs.update(rid, status="running", error="", finished_at=None)
        self._spawn(rid, self._work(rid))
        self.changed(rid)
        return self._run(rid)

    def accept(self, rid: int) -> dict[str, Any]:
        run = self._run(rid)
        if run["status"] != "review":
            raise AppError("Việc này không chờ bạn duyệt")
        self._finish(rid, "done", note="Bạn đã duyệt kết quả")
        return self._run(rid)

    def delete(self, rid: int) -> None:
        job = self.jobs.get(rid)
        if job and not job.done():
            raise AppError("Dừng việc trước khi xoá")
        self.c.team_runs.delete(rid)
        self.changed(rid)

    # ---- the work ----------------------------------------------------------------------------
    async def _plan_and_go(self, rid: int) -> None:
        run = self._run(rid)
        try:
            team = self.team(run["brain"], run["team"])
        except (AppError, NotFound) as e:
            self._finish(rid, "failed", error=str(e))
            return
        agents = team["agents"]
        members = "\n".join(
            f"- `{m['agent']}`: {agents[m['agent']]['name']}"
            f"{' (lead)' if m['agent'] == team['lead'] else ''} — {agents[m['agent']].get('role') or 'no role set'}"
            f"{'; duty in this team: ' + m['duty'] if m['duty'] else ''}" for m in team["members"])
        notes = f"\nTeam notes from the owner:\n{team['notes']}\n" if team["notes"] else ""
        prompt = PLAN_PROMPT.format(team=team["name"], members=members, notes=notes,
                                    max_steps=team["max_steps"], goal=run["goal"])
        ok, text = await self.c.chat_service.complete(prompt, run["brain"], team["lead"], "team", f"team:{rid}:plan",
                                                      mode="suggest", use_tools=False)
        if not ok:
            self._finish(rid, "failed", error=f"Trưởng nhóm không lập được kế hoạch: {text[:500]}")
            self._notify(run, "failed", text[:500])
            return
        try:
            plan = clean_plan(parse_json(text), {m["agent"] for m in team["members"]}, team["lead"],
                              team["max_steps"])
        except AppError:
            # the lead answered but not with a plan: do the job as one step instead of failing it
            plan = [{"title": run["title"], "instructions": run["goal"], "agent": team["lead"], "after": []}]
        self.c.team_runs.set_plan(rid, plan)
        if team["approve_plan"]:
            self.c.team_runs.update(rid, status="approval")
            self.changed(rid)
            self.c.notify("team", f"{team['name']}: kế hoạch chờ bạn duyệt",
                          "\n".join(f"{i}. {s['title']} ({s['agent']})" for i, s in enumerate(plan, 1)),
                          f"/teams?run={rid}")
            return
        self.c.team_runs.update(rid, status="running")
        self.changed(rid)
        await self._work(rid)

    async def _work(self, rid: int) -> None:
        run = self._run(rid)
        try:
            team = self.team(run["brain"], run["team"])
        except (AppError, NotFound) as e:
            self._finish(rid, "failed", error=str(e))
            return
        limit = PARALLEL if team["parallel"] else 1
        active: dict[int, asyncio.Task] = {}
        try:
            while True:
                steps = self.c.team_runs.steps(rid)
                by_idx = {s["idx"]: s for s in steps}
                if any(s["status"] == "failed" for s in steps) and not active:
                    bad = next(s for s in steps if s["status"] == "failed")
                    self._finish(rid, "failed", error=f"Bước {bad['idx']} ({bad['title']}) bị lỗi: {bad['error'][:400]}")
                    self._notify(run, "failed", bad["error"][:400])
                    return
                failed = any(s["status"] == "failed" for s in steps)
                ready = [s for s in steps if s["status"] == "pending" and s["idx"] not in active and not failed
                         and all(by_idx.get(a, {}).get("status") in FINISHED_STEP for a in s["after"])]
                for s in ready[: max(0, limit - len(active))]:
                    self.c.team_runs.update_step(s["id"], status="running", started_at=time.time(), error="")
                    self.changed(rid)
                    active[s["idx"]] = asyncio.create_task(self._step(run, team, s, by_idx))
                if not active:
                    break
                done, _ = await asyncio.wait(active.values(), return_when=asyncio.FIRST_COMPLETED)
                for idx in [k for k, job in active.items() if job in done]:
                    active.pop(idx)
            steps = self.c.team_runs.steps(rid)
            if any(s["status"] == "pending" for s in steps):  # waits on a step that can never finish
                self._finish(rid, "failed", error="Kế hoạch có bước không chạy được vì chờ một bước khác")
                return
            await self._final(run, team, steps)
        except asyncio.CancelledError:
            for job in active.values():
                job.cancel()
            raise

    async def _step(self, run: dict[str, Any], team: dict[str, Any], step: dict[str, Any],
                    by_idx: dict[int, dict[str, Any]]) -> None:
        rid, agents = run["id"], team["agents"]
        inputs = ""
        latest = {s["idx"]: s for s in self.c.team_runs.steps(rid)}  # earlier steps may have finished since
        for k in step["after"]:
            prev = latest[k]
            who = agents.get(prev["agent"], {}).get("name", prev["agent"])
            inputs += f"\n## Result of step {k}: {prev['title']} ({who})\n{prev['output'][:OUTPUT_CHARS]}\n"
        if inputs:
            inputs = "\n# Results of the steps you build on\n" + inputs
        total = len(by_idx)
        prompt = STEP_PROMPT.format(title=run["title"], team=team["name"],
                                    lead=agents[team["lead"]]["name"], goal=run["goal"][:4000], idx=step["idx"],
                                    total=total, step_title=step["title"], instructions=step["instructions"],
                                    inputs=inputs)
        review = team["review"]
        attempts, text, verdict = 0, "", None
        while True:
            attempts += 1
            ask = prompt
            if verdict:  # redo with the lead's notes
                ask += (f"\n\n# A reviewer scored your previous attempt {verdict['score']}/10\n{verdict['notes']}\n\n"
                        f"# Your previous attempt\n{text[:OUTPUT_CHARS]}\n\nDo the step again and fix what the lead found.")
            ok, text = await self.c.chat_service.complete(ask, run["brain"], step["agent"], "team",
                                                          f"team:{rid}:{step['idx']}", mode=team["mode"])
            if not ok:
                self.c.team_runs.update_step(step["id"], status="failed", error=text[:2000], attempts=attempts,
                                             finished_at=time.time())
                self.changed(rid)
                return
            self.c.team_runs.update_step(step["id"], output=text, attempts=attempts)
            self.changed(rid)
            if not review["enabled"]:
                break
            verdict = await self._review(run, team, step, text) or verdict
            if not verdict or verdict["score"] >= review["min_score"] or attempts > review["retries"]:
                break
        passed = not review["enabled"] or not verdict or verdict["score"] >= review["min_score"]
        self.c.team_runs.update_step(step["id"], status="done" if passed else "weak", finished_at=time.time(),
                                     score=verdict["score"] if verdict else None,
                                     review_note=verdict["notes"] if verdict else "")
        self.changed(rid)

    async def _review(self, run: dict[str, Any], team: dict[str, Any], step: dict[str, Any],
                      output: str) -> dict[str, Any] | None:
        agents = team["agents"]
        prompt = REVIEW_PROMPT.format(team=team["name"], goal=run["goal"][:4000], idx=step["idx"],
                                      step_title=step["title"], agent=agents.get(step["agent"], {}).get("name", step["agent"]),
                                      instructions=step["instructions"][:4000], output=output[:12000])
        ok, text = await self.c.chat_service.complete(prompt, run["brain"], team["lead"], "team",
                                                      f"team:{run['id']}:{step['idx']}:review", mode="suggest",
                                                      use_tools=False)
        data = parse_json(text) if ok else None
        try:
            score = min(10, max(1, int(round(float((data or {}).get("score"))))))
        except (TypeError, ValueError):
            log.info("team review gave no score for run %s step %s", run["id"], step["idx"])
            return None
        return {"score": score, "notes": str(data.get("notes") or "").strip()[:1000]}

    async def _final(self, run: dict[str, Any], team: dict[str, Any], steps: list[dict[str, Any]]) -> None:
        rid, agents = run["id"], team["agents"]
        weak = [s for s in steps if s["status"] == "weak"]
        if len(steps) == 1 and not weak:
            result = steps[0]["output"]  # one step: its result already is the answer
        else:
            results = "\n".join(f"\n## Step {s['idx']}: {s['title']} ({agents.get(s['agent'], {}).get('name', s['agent'])})"
                                f"\n{s['output'][:OUTPUT_CHARS * 2]}" for s in steps)
            weak_note = ("\nThese steps stayed under the team's quality bar even after a retry; say plainly in the "
                         "result what may be missing: " + ", ".join(f"{s['idx']}. {s['title']}" for s in weak) + "\n"
                         if weak else "")
            prompt = FINAL_PROMPT.format(team=team["name"], goal=run["goal"], results=results, weak=weak_note)
            ok, result = await self.c.chat_service.complete(prompt, run["brain"], team["lead"], "team",
                                                            f"team:{rid}:final", mode="suggest", use_tools=False)
            if not ok:
                self._finish(rid, "failed", error=f"Trưởng nhóm không viết được kết quả cuối: {result[:500]}")
                self._notify(run, "failed", result[:500])
                return
        status = "review" if weak else "done"
        note = (f"{len(weak)} bước chưa đạt {team['review']['min_score']}/10 sau khi làm lại: bạn xem và quyết định."
                if weak else "")
        self._finish(rid, status, result=result, note=note, error="")
        self._notify(run, status, note or result[:600])

    def _notify(self, run: dict[str, Any], status: str, body: str) -> None:
        state = {"done": "đã xong", "review": "chờ bạn duyệt", "failed": "bị lỗi"}[status]
        self.c.notify("team", f"{run['team_name']} {state}: {run['title'][:80]}", body, f"/teams?run={run['id']}")
