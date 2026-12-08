"""Agent management: budget, live status, the task judge and lessons learned from feedback.

AgentX keeps one ledger (``agent_runs``), one lesson file per agent in the brain, and one
judge that scores finished tasks against a fixed rubric. Every limit is set by the owner only: nothing the agent
says or learns can raise its own budget.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import TYPE_CHECKING, Any

from agentx.brain.knowledge import AgentStore, LessonStore
from agentx.core.errors import NotFound
from agentx.services import feedback

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.agents")
ERROR_WINDOW = 24 * 3600
LESSON_SCORE = 8   # a judged task below this may teach a lesson

JUDGE_PROMPT = """You are a strict reviewer. Score how well an AI agent completed a task for its owner.

Rubric (each counts):
1. Goal: did the result do what the task asked, fully?
2. Accuracy: are the facts and actions correct, with nothing made up?
3. Completeness: are needed details, results and next steps there?
4. Clarity: is the report short, structured and easy to act on?

Agent: {agent} ({role})
Task: {title}
Goal:
{goal}

Agent's result:
{result}

Answer ONLY with JSON:
{{"score": <integer 1-10>, "notes": "<2-4 short sentences in Vietnamese: what is good, what is missing or wrong>",
"lesson": "<one general rule in Vietnamese the agent should follow next time, or empty if none>"}}"""

FEEDBACK_PROMPT = """The owner reacted badly to an answer from their AI agent "{agent}".

Owner's message:
{question}

Agent's answer:
{answer}

Owner's feedback: {feedback}

Write ONE short, general rule in Vietnamese the agent should follow from now on so this does not happen again
(not about this one question). Answer ONLY with JSON: {{"lesson": "..."}} or {{"lesson": ""}} if nothing general."""


def _json(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


class AgentService:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self._noticed: set[tuple[str, str, str]] = set()
        self._jobs: set[asyncio.Task] = set()

    def spawn(self, coro) -> asyncio.Task:
        """Run housekeeping off the request; the set keeps the task alive until it ends."""
        job = asyncio.get_running_loop().create_task(coro)
        self._jobs.add(job)
        job.add_done_callback(self._jobs.discard)
        return job

    def get_agent(self, brain: str, slug: str) -> dict[str, Any] | None:
        try:
            return AgentStore(self.c.brains.get(brain)).get(slug)
        except NotFound:
            return None

    # ---- budget ------------------------------------------------------------------------------
    def over_budget(self, brain: str, agent: dict[str, Any]) -> str:
        """Why the agent may not run now, or '' when it may. 0 in a limit means no limit."""
        b = agent.get("budget") or {}
        spend = self.c.agent_runs.spend(brain, agent["slug"])
        if b.get("daily_tokens") and spend["tokens_today"] >= b["daily_tokens"]:
            return (f"Trợ lý {agent['name']} đã dùng hết ngân sách hôm nay "
                    f"({spend['tokens_today']:,}/{b['daily_tokens']:,} token).")
        if b.get("monthly_usd") and spend["cost_month"] >= b["monthly_usd"]:
            return (f"Trợ lý {agent['name']} đã dùng hết ngân sách tháng này "
                    f"(${spend['cost_month']:.2f}/${b['monthly_usd']:.2f}).")
        return ""

    def check_budget(self, brain: str, agent: dict[str, Any]) -> str:
        """Like ``over_budget``, and tells the owner once a day per agent when the limit is hit."""
        reason = self.over_budget(brain, agent)
        if reason:
            key = (brain, agent["slug"], time.strftime("%Y-%m-%d"))
            if key not in self._noticed:
                self._noticed.add(key)
                self.c.notify("budget", f"{agent['name']} đã hết ngân sách", reason +
                              " Tăng hạn mức ở trang Trợ lý nếu muốn trợ lý làm tiếp.", f"/agents?agent={agent['slug']}")
            return reason + " Tăng ngân sách ở trang Trợ lý & Quy trình."
        return ""

    # ---- live status -------------------------------------------------------------------------
    def status(self, brain: str) -> dict[str, dict[str, Any]]:
        """One state per agent, most urgent first: working > over_budget > needs_you > waiting > error > idle."""
        agents = AgentStore(self.c.brains.get(brain)).list()
        running = self.c.db.query(
            "SELECT agent, source, title FROM agent_runs WHERE brain=? AND status='running' ORDER BY id DESC", (brain,))
        tasks = self.c.db.query(
            "SELECT agent, status, COUNT(*) n FROM tasks WHERE brain=? AND agent IS NOT NULL AND status IN "
            "('queued','review') GROUP BY agent, status", (brain,))
        stats = self.c.agent_runs.stats(brain)
        out: dict[str, dict[str, Any]] = {}
        now = time.time()
        for a in agents:
            slug = a["slug"]
            mine = [r for r in running if r["agent"] == slug]
            review = sum(t["n"] for t in tasks if t["agent"] == slug and t["status"] == "review")
            queued = sum(t["n"] for t in tasks if t["agent"] == slug and t["status"] == "queued")
            last = (stats.get(slug) or {}).get("last") or {}
            budget = self.over_budget(brain, a)
            if mine:
                state, detail = "working", f"{len(mine)} việc · {mine[0]['title'][:80]}"
            elif budget:
                state, detail = "over_budget", budget
            elif review:
                state, detail = "needs_you", f"{review} việc chờ bạn duyệt"
            elif queued:
                state, detail = "waiting", f"{queued} việc đang chờ chạy"
            elif last.get("status") == "failed" and now - (last.get("finished_at") or 0) < ERROR_WINDOW:
                state, detail = "error", last.get("error") or "Lần chạy gần nhất bị lỗi"
            else:
                state, detail = "idle", ""
            out[slug] = {"state": state, "detail": detail, "running": len(mine), "review": review, "queued": queued}
        return out

    def changed(self, agent: str | None = None) -> None:
        self.c.bus.publish("agents.changed", {"agent": agent})

    # ---- judge -------------------------------------------------------------------------------
    async def judge_task(self, task: dict[str, Any], result: str, agent: dict[str, Any]) -> dict[str, Any] | None:
        """Score a finished task with the background model. None when the judge could not answer."""
        prompt = JUDGE_PROMPT.format(agent=agent["name"], role=agent.get("role", ""), title=task["title"],
                                     goal=task["goal"][:6000], result=result[:12000])
        ok, text = await self.c.chat_service.complete(prompt, task["brain"], None, "judge", f"judge:task:{task['id']}",
                                                      mode="suggest", background=True, use_tools=False)
        data = _json(text) if ok else None
        if not data:
            log.info("judge gave no usable answer for task %s: %s", task["id"], (text or "")[:200])
            return None
        try:
            score = min(10, max(1, int(round(float(data.get("score"))))))
        except (TypeError, ValueError):
            return None
        verdict = {"score": score, "notes": str(data.get("notes") or "").strip()[:1000],
                   "lesson": str(data.get("lesson") or "").strip()}
        run = self.c.agent_runs.latest_for_ref(f"task:{task['id']}")
        if run:
            self.c.agent_runs.judge(run["id"], score, verdict["notes"])
        if verdict["lesson"] and score < LESSON_SCORE:
            lessons = LessonStore(self.c.brains.get(task["brain"]), agent["slug"])
            with self.c.learn_rounds.round(task["brain"], "lesson", f"{agent['name']}: {verdict['lesson']}", lessons.rel,
                                           agent["slug"]):
                lessons.add(verdict["lesson"], "judge")
        return verdict

    # ---- lessons from the owner's reactions --------------------------------------------------
    async def learn_from_feedback(self, brain: str, slug: str, question: str, answer: str,
                                  reaction: dict[str, Any]) -> dict[str, Any] | None:
        agent = self.get_agent(brain, slug)
        if not agent:
            return None
        prompt = FEEDBACK_PROMPT.format(agent=agent["name"], question=question[:3000], answer=answer[:6000],
                                        feedback=feedback.describe(reaction))
        ok, text = await self.c.chat_service.complete(prompt, brain, None, "learn", f"lesson:{slug}",
                                                      mode="suggest", background=True, use_tools=False)
        data = _json(text) if ok else None
        lesson = str((data or {}).get("lesson") or "").strip()
        if not lesson:
            return None
        lessons = LessonStore(self.c.brains.get(brain), slug)
        with self.c.learn_rounds.round(brain, "lesson", f"{agent['name']}: {lesson}", lessons.rel, slug):
            item = lessons.add(lesson, "feedback")
        if item:
            self.c.notify("learn", f"{agent['name']} rút ra bài học mới", lesson, f"/agents?agent={slug}&tab=lessons")
            self.changed(slug)
        return item
