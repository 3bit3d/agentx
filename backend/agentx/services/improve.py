"""Verified self-improvement of an agent's instructions or a skill.

The loop, for one target:
1. The owner keeps a set of test cases in the brain (``evals/<kind>-<slug>.json``): a request and the things a good
   answer must do. AI can draft cases from the target and its lessons, but the owner accepts them.
2. An experiment answers every case with the current text and grades each answer against its criteria.
3. The improver sees only the *practice* cases it failed (never the held-out ones) and writes a new version.
4. The new version answers every case again. The verdict comes from the held-out cases: better only when the score
   rises clearly and no held-out case that used to pass now fails.
5. Nothing changes until the owner presses Apply, and only if the text was not edited meanwhile. Revert puts the old
   text back.

Nothing is applied automatically, the improver never sees the held-out cases or their criteria, and
answers run text-only (no tools), so an experiment cannot touch files or send anything.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from typing import TYPE_CHECKING, Any

from agentx.brain.knowledge import AgentStore, LessonStore, SkillStore
from agentx.core.errors import AppError, NotFound
from agentx.services.prompt import build_system_prompt

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.improve")

KINDS = ("agent", "skill")
MAX_CASES = 30
MIN_CASES = 3
PARALLEL = 3
CLEAR_GAIN = 0.1  # a tenth of the criteria, on average, before "better" is claimed
PLAN_CEILING = 90  # percent of a subscription window: no new experiment above this

ANSWER_NOTE = ("\n\n# TEST MODE\nYou are answering a test request. Tools are switched off: answer directly in text as "
               "well as you can without them.")

GRADE_PROMPT = """You grade one answer of an AI assistant. Be strict and literal; do not reward effort.

## Request
{prompt}

## Answer
{answer}

## Criteria (each must hold for the answer to pass it)
{criteria}

Answer ONLY with JSON: {{"checks": [true/false for each criterion, in order], "note": "one short sentence in
Vietnamese on the biggest problem, or empty"}}"""

IMPROVE_PROMPT = """You improve the {what} below. It was tested on practice requests; the ones it failed are listed with
the answer it gave and the criteria it missed.

## Current {what}
<current>
{text}
</current>
{goal}
## Failed practice cases
{failures}

Write an improved version that fixes the causes of these failures in a GENERAL way (it will also be tested on
other requests you do not see, so do not hard-code these examples). Keep everything that works, keep the language
and style of the original, and keep it about the same length (at most twice as long). Answer in exactly this form:
<new_text>
(the complete new {what}, nothing else)
</new_text>
<change>one or two sentences in Vietnamese on what you changed and why</change>"""

SUGGEST_PROMPT = """Draft test cases for the {what} below, so its quality can be measured.

<text>
{text}
</text>
{lessons}
Write {n} varied, realistic requests the owner might send that this {what} must handle well, including tricky ones.
For each, 2 to 4 concrete, checkable criteria a good answer must meet (in Vietnamese, each under 20 words).
Write the requests in the language the {what} is written in. Answer ONLY with JSON:
{{"cases": [{{"prompt": "...", "criteria": ["...", "..."]}}]}}"""


def text_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


def _json(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def split_cases(cases: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """(practice ids, held-out ids). Fixed by case id, so a case stays on its side between experiments.
    With fewer than 6 cases there is nothing to hold out: every case is both, and the verdict says so."""
    ids = [c["id"] for c in cases]
    if len(ids) < 6:
        return ids, ids
    held = [i for i in ids if int(hashlib.sha1(i.encode()).hexdigest(), 16) % 3 == 0]
    if len(held) < 2 or len(held) > len(ids) - 3:
        held = ids[1::3]
    return [i for i in ids if i not in held], held


def verdict(results: list[dict[str, Any]], held: list[str]) -> tuple[str, float, float, list[str]]:
    """(verdict, base score, candidate score, regressed case ids) over the held-out cases."""
    rows = [r for r in results if r["id"] in held and r.get("base") is not None and r.get("cand") is not None]
    if not rows:
        return "unknown", 0.0, 0.0, []
    base = sum(r["base"] for r in rows) / len(rows)
    cand = sum(r["cand"] for r in rows) / len(rows)
    regressed = [r["id"] for r in rows if r["base"] >= 0.999 and r["cand"] < 0.999 or r["cand"] < r["base"] - 0.34]
    if cand >= base + CLEAR_GAIN and not regressed:
        v = "better"
    elif cand <= base - CLEAR_GAIN or regressed:
        v = "worse"
    else:
        v = "same"
    return v, round(base, 3), round(cand, 3), regressed


class Improver:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self._tasks: dict[int, asyncio.Task] = {}
        c.db.execute("UPDATE experiments SET status='failed', error='Máy chủ khởi động lại khi đang chạy' "
                     "WHERE status='running'")

    # ---- targets and cases -----------------------------------------------------------------
    def _check_kind(self, kind: str) -> None:
        if kind not in KINDS:
            raise AppError("Loại không hợp lệ")

    def target(self, brain: str, kind: str, slug: str) -> dict[str, Any]:
        self._check_kind(kind)
        vault = self.c.brains.get(brain)
        if kind == "agent":
            a = AgentStore(vault).get(slug)
            return {"kind": kind, "slug": slug, "name": a["name"], "text": a["prompt"], "data": a}
        s = SkillStore(vault).get(slug)
        return {"kind": kind, "slug": slug, "name": s["name"], "text": s["body"].strip(), "data": s}

    def targets(self, brain: str) -> list[dict[str, Any]]:
        vault = self.c.brains.get(brain)
        last = {(r["kind"], r["target"]): r for r in self.c.db.query(
            "SELECT kind, target, id, status, verdict, created_at FROM experiments WHERE id IN "
            "(SELECT MAX(id) FROM experiments WHERE brain=? GROUP BY kind, target)", (brain,))}
        out = []
        for a in AgentStore(vault).list():
            out.append({"kind": "agent", "slug": a["slug"], "name": a["name"], "description": a.get("role", ""),
                        "avatar": a.get("avatar", ""), "color": a.get("color", ""),
                        "cases": len(self.cases(brain, "agent", a["slug"])), "last": last.get(("agent", a["slug"]))})
        for s in SkillStore(vault).list():
            out.append({"kind": "skill", "slug": s["slug"], "name": s["name"], "description": s["description"],
                        "cases": len(self.cases(brain, "skill", s["slug"])), "last": last.get(("skill", s["slug"]))})
        return out

    @staticmethod
    def _cases_path(kind: str, slug: str) -> str:
        return f"evals/{kind}-{slug}.json"

    def cases(self, brain: str, kind: str, slug: str) -> list[dict[str, Any]]:
        self._check_kind(kind)
        vault = self.c.brains.get(brain)
        rel = self._cases_path(kind, slug)
        if not vault.exists(rel):
            return []
        try:
            data = json.loads(vault.read(rel))
        except (json.JSONDecodeError, AppError):
            return []
        return [c for c in data.get("cases", []) if isinstance(c, dict) and c.get("id") and c.get("prompt")]

    def save_cases(self, brain: str, kind: str, slug: str, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.target(brain, kind, slug)
        if len(cases) > MAX_CASES:
            raise AppError(f"Tối đa {MAX_CASES} ca kiểm thử")
        clean = []
        for c in cases:
            prompt = str(c.get("prompt") or "").strip()
            criteria = [str(x).strip()[:300] for x in c.get("criteria") or [] if str(x).strip()][:8]
            if not prompt:
                continue
            if not criteria:
                raise AppError("Mỗi ca cần ít nhất một tiêu chí")
            clean.append({"id": str(c.get("id") or uuid.uuid4().hex[:10])[:40], "prompt": prompt[:4000],
                          "criteria": criteria, "source": str(c.get("source") or "owner")[:20]})
        self.c.brains.get(brain).write(self._cases_path(kind, slug),
                                       json.dumps({"cases": clean}, ensure_ascii=False, indent=2) + "\n")
        return clean

    async def suggest_cases(self, brain: str, kind: str, slug: str, n: int = 6) -> list[dict[str, Any]]:
        t = self.target(brain, kind, slug)
        lessons = ""
        if kind == "agent":
            got = LessonStore(self.c.brains.get(brain), slug).prompt_text()
            if got:
                lessons = "\nLessons learned from the owner's feedback (make some cases test these):\n" + got + "\n"
        what = "agent instructions" if kind == "agent" else "skill"
        ok, text = await self.c.chat_service.complete(
            SUGGEST_PROMPT.format(what=what, text=t["text"][:12000], lessons=lessons, n=max(3, min(10, n))),
            brain, None, "improve", f"improve:suggest:{kind}:{slug}", mode="suggest", use_tools=False)
        data = _json(text) if ok else None
        if not data:
            raise AppError("Model không soạn được ca kiểm thử" + (f": {text[:200]}" if not ok else ""))
        out = []
        for c in data.get("cases") or []:
            if isinstance(c, dict) and c.get("prompt") and c.get("criteria"):
                out.append({"id": uuid.uuid4().hex[:10], "prompt": str(c["prompt"])[:4000],
                            "criteria": [str(x)[:300] for x in c["criteria"]][:6], "source": "ai"})
        return out

    # ---- experiments -----------------------------------------------------------------------
    @staticmethod
    def _row(r: dict[str, Any] | None, full: bool = False) -> dict[str, Any] | None:
        if not r:
            return None
        r = dict(r)
        r["cases"] = json.loads(r["cases"] or "[]")
        r["results"] = json.loads(r["results"] or "[]")
        practice, held = split_cases(r["cases"])
        r["held_out"] = held if held != practice else []
        if not full:
            r.pop("base_text", None)
            r.pop("candidate_text", None)
            for x in r["results"]:
                x.pop("base_answer", None)
                x.pop("cand_answer", None)
        return r

    def list(self, brain: str, kind: str = "", slug: str = "") -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM experiments WHERE brain=?", [brain]
        if kind:
            sql, args = sql + " AND kind=? AND target=?", [*args, kind, slug]
        return [self._row(r) for r in self.c.db.query(sql + " ORDER BY id DESC LIMIT 50", tuple(args))]

    def get(self, eid: int) -> dict[str, Any]:
        r = self._row(self.c.db.one("SELECT * FROM experiments WHERE id=?", (eid,)), full=True)
        if not r:
            raise NotFound("Không tìm thấy thí nghiệm")
        return r

    def _set(self, eid: int, **f: Any) -> None:
        for k in ("cases", "results"):
            if k in f:
                f[k] = json.dumps(f[k], ensure_ascii=False)
        self.c.db.execute(f"UPDATE experiments SET {', '.join(k + '=?' for k in f)} WHERE id=?", (*f.values(), eid))
        self.c.bus.publish("improve.changed", {"id": eid})

    def _plan_too_full(self) -> str:
        for snap in self.c.plan.current().values():
            for w in snap.get("windows", []):
                if w.get("used", 0) >= PLAN_CEILING:
                    return f"Gói đăng ký đã dùng {w['used']:.0f}% hạn mức, để dành cho việc chính. Thử lại sau."
        return ""

    def start(self, brain: str, kind: str, slug: str, goal: str = "") -> dict[str, Any]:
        t = self.target(brain, kind, slug)
        cases = self.cases(brain, kind, slug)
        if len(cases) < MIN_CASES:
            raise AppError(f"Cần ít nhất {MIN_CASES} ca kiểm thử")
        if not t["text"]:
            raise AppError("Nội dung đang trống, chưa có gì để cải tiến")
        if self.c.db.one("SELECT id FROM experiments WHERE status='running'"):
            raise AppError("Đang có một thí nghiệm chạy, chờ nó xong")
        full = self._plan_too_full()
        if full:
            raise AppError(full)
        eid = self.c.db.execute(
            "INSERT INTO experiments(brain, kind, target, goal, base_text, base_hash, cases, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)", (brain, kind, slug, goal.strip()[:1000], t["text"], text_hash(t["text"]),
                                        json.dumps(cases, ensure_ascii=False), time.time()))
        self._tasks[eid] = asyncio.create_task(self._run(eid))
        self.c.bus.publish("improve.changed", {"id": eid})
        return self.get(eid)

    def cancel(self, eid: int) -> None:
        task = self._tasks.get(eid)
        if task and not task.done():
            task.cancel()
        else:
            self.c.db.execute("UPDATE experiments SET status='cancelled' WHERE id=? AND status='running'", (eid,))

    def delete(self, eid: int) -> None:
        """Remove an experiment from the history. A running one has to be cancelled first."""
        if self.get(eid)["status"] == "running":
            raise AppError("Thí nghiệm đang chạy, dừng nó trước rồi mới xoá")
        self.c.db.execute("DELETE FROM experiments WHERE id=?", (eid,))
        self.c.bus.publish("improve.changed", {"id": eid})

    def _system(self, brain: str, t: dict[str, Any], text: str) -> str:
        vault = self.c.brains.get(brain)
        name = self.c.settings.get("assistant_name") or "AgentX"
        disabled = set(self.c.settings.get("skills.disabled") or [])
        if t["kind"] == "agent":
            return build_system_prompt(vault, name, {**t["data"], "prompt": text}, "test", disabled) + ANSWER_NOTE
        return (build_system_prompt(vault, name, None, "test", disabled)
                + f"\n\n# SKILL IN USE: {t['name']}\nFollow these instructions for this request:\n\n{text}" + ANSWER_NOTE)

    async def _answer(self, brain: str, system: str, case: dict[str, Any], eid: int) -> tuple[bool, str]:
        return await self.c.chat_service.complete(case["prompt"], brain, None, "improve", f"improve:{eid}",
                                                  mode="suggest", use_tools=False, system_override=system)

    async def _grade(self, brain: str, case: dict[str, Any], answer: str, eid: int) -> tuple[float | None, list, str]:
        criteria = "\n".join(f"{i + 1}. {c}" for i, c in enumerate(case["criteria"]))
        ok, text = await self.c.chat_service.complete(
            GRADE_PROMPT.format(prompt=case["prompt"][:4000], answer=answer[:8000], criteria=criteria), brain, None,
            "improve", f"improve:{eid}:grade", mode="suggest", background=True, use_tools=False)
        data = _json(text) if ok else None
        checks = data.get("checks") if data else None
        if not isinstance(checks, list) or not checks:
            return None, [], "Không chấm được"
        checks = [bool(x) for x in checks[:len(case["criteria"])]]
        checks += [False] * (len(case["criteria"]) - len(checks))
        return round(sum(checks) / len(checks), 3), checks, str(data.get("note") or "")[:300]

    async def _measure(self, brain: str, eid: int, system: str, cases: list[dict[str, Any]], side: str,
                       results: dict[str, dict[str, Any]], label: str) -> None:
        sem = asyncio.Semaphore(PARALLEL)
        done = 0

        async def one(case: dict[str, Any]) -> None:
            nonlocal done
            async with sem:
                ok, answer = await self._answer(brain, system, case, eid)
                if ok:
                    score, checks, note = await self._grade(brain, case, answer, eid)
                else:
                    score, checks, note = None, [], f"Lỗi model: {answer[:200]}"
                r = results[case["id"]]
                r[side], r[f"{side}_checks"], r[f"{side}_note"], r[f"{side}_answer"] = score, checks, note, answer[:6000]
                done += 1
                self._set(eid, progress=f"{label} {done}/{len(cases)}", results=list(results.values()))

        await asyncio.gather(*(one(c) for c in cases))
        failed = sum(1 for c in cases if results[c["id"]].get(side) is None)
        if failed > len(cases) // 3:
            raise AppError(f"{failed}/{len(cases)} ca không chạy hoặc không chấm được; dừng để không kết luận sai")

    async def _run(self, eid: int) -> None:
        e = self.get(eid)
        brain, cases = e["brain"], e["cases"]
        try:
            t = self.target(brain, e["kind"], e["target"])
            practice, held = split_cases(cases)
            results = {c["id"]: {"id": c["id"], "practice": c["id"] in practice, "held": c["id"] in held}
                       for c in cases}
            await self._measure(brain, eid, self._system(brain, t, e["base_text"]), cases, "base", results,
                                "Đo bản hiện tại")
            fails = [c for c in cases if c["id"] in practice and (results[c["id"]].get("base") or 0) < 0.999]
            if not fails and not e["goal"]:
                self._set(eid, status="done", verdict="nothing", progress="", finished_at=time.time(),
                          base_score=verdict(list(results.values()), held)[1],
                          change_note="Bản hiện tại đã đạt mọi ca luyện tập, không có gì để sửa. Thêm ca khó hơn hoặc ghi mục tiêu.")
                return
            self._set(eid, progress="Viết bản cải tiến")
            candidate, note = await self._propose(brain, eid, t, e["base_text"], e["goal"], fails, results)
            self._set(eid, candidate_text=candidate, change_note=note)
            await self._measure(brain, eid, self._system(brain, t, candidate), cases, "cand", results,
                                "Đo bản cải tiến")
            v, base, cand, regressed = verdict(list(results.values()), held)
            for rid in regressed:
                results[rid]["regressed"] = True
            self._set(eid, status="done", verdict=v, base_score=base, cand_score=cand, progress="",
                      results=list(results.values()), finished_at=time.time())
            name = t["name"]
            msg = {"better": f"Bản cải tiến của “{name}” tốt hơn ({base:.0%} → {cand:.0%}). Xem và bấm Áp dụng nếu muốn.",
                   "same": f"Bản cải tiến của “{name}” không tốt hơn rõ rệt ({base:.0%} → {cand:.0%}).",
                   "worse": f"Bản cải tiến của “{name}” kém hơn ({base:.0%} → {cand:.0%}), giữ nguyên bản cũ."}.get(v, "")
            if msg:
                self.c.notify("improve", "Thí nghiệm cải tiến đã xong", msg, f"/improve?kind={t['kind']}&slug={t['slug']}")
        except asyncio.CancelledError:
            self._set(eid, status="cancelled", progress="", finished_at=time.time())
        except Exception as exc:  # noqa: BLE001 - the experiment records why it stopped
            log.exception("experiment %s failed", eid)
            self._set(eid, status="failed", progress="", error=(getattr(exc, "message", "") or str(exc))[:500],
                      finished_at=time.time())
        finally:
            self._tasks.pop(eid, None)

    async def _propose(self, brain: str, eid: int, t: dict[str, Any], text: str, goal: str,
                       fails: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> tuple[str, str]:
        parts = []
        for c in fails[:12]:
            r = results[c["id"]]
            missed = [cr for cr, ok in zip(c["criteria"], r.get("base_checks") or []) if not ok] or c["criteria"]
            parts.append(f"### Request\n{c['prompt'][:2000]}\n### Answer given\n{(r.get('base_answer') or '')[:2500]}\n"
                         f"### Missed\n" + "\n".join(f"- {m}" for m in missed)
                         + (f"\n### Grader note\n{r.get('base_note')}" if r.get("base_note") else ""))
        what = "agent instructions" if t["kind"] == "agent" else "skill"
        goal_txt = f"\n## The owner's goal for this change\n{goal}\n" if goal else ""
        ok, out = await self.c.chat_service.complete(
            IMPROVE_PROMPT.format(what=what, text=text[:15000], goal=goal_txt,
                                  failures="\n\n".join(parts) or "(none: follow the owner's goal)"),
            brain, None, "improve", f"improve:{eid}:propose", mode="suggest", use_tools=False)
        if not ok:
            raise AppError(f"Model không viết được bản cải tiến: {out[:200]}")
        m = re.search(r"<new_text>\s*(.*?)\s*</new_text>", out, flags=re.S)
        if not m or not m.group(1).strip():
            raise AppError("Model trả về sai định dạng, không có bản cải tiến")
        new = m.group(1).strip()
        if text_hash(new) == text_hash(text):
            raise AppError("Model trả về y hệt bản cũ")
        if len(new) > max(2 * len(text), len(text) + 3000):
            raise AppError("Bản cải tiến dài gấp đôi bản cũ, bỏ qua để tránh phình lời nhắc")
        note = re.search(r"<change>\s*(.*?)\s*</change>", out, flags=re.S)
        return new, (note.group(1).strip()[:600] if note else "")

    # ---- apply / revert --------------------------------------------------------------------
    def _write(self, brain: str, t: dict[str, Any], text: str) -> None:
        vault = self.c.brains.get(brain)
        if t["kind"] == "agent":
            AgentStore(vault).save({**t["data"], "prompt": text})
            self.c.agent_service.changed(t["slug"])
        else:
            s = t["data"]
            SkillStore(vault).save(s["slug"], s["name"], s["description"], text.rstrip() + "\n")
        self.c.bus.publish("brain.changed", {"brain": brain})

    def apply(self, eid: int) -> dict[str, Any]:
        e = self.get(eid)
        if e["status"] != "done" or not e["candidate_text"]:
            raise AppError("Thí nghiệm này chưa có bản cải tiến để áp dụng")
        if e["verdict"] == "worse":
            raise AppError("Bản cải tiến kém hơn bản cũ, không áp dụng")
        t = self.target(e["brain"], e["kind"], e["target"])
        if text_hash(t["text"]) != e["base_hash"]:
            raise AppError("Nội dung đã bị sửa sau khi thí nghiệm bắt đầu. Chạy thí nghiệm mới trên bản hiện tại.", 409)
        self._write(e["brain"], t, e["candidate_text"])
        self._set(eid, status="applied", applied_at=time.time())
        return self.get(eid)

    def revert(self, eid: int, force: bool = False) -> dict[str, Any]:
        e = self.get(eid)
        if e["status"] != "applied":
            raise AppError("Thí nghiệm này chưa được áp dụng")
        t = self.target(e["brain"], e["kind"], e["target"])
        if text_hash(t["text"]) != text_hash(e["candidate_text"]) and not force:
            raise AppError("Nội dung đã được sửa thêm sau khi áp dụng; hoàn tác sẽ mất phần sửa đó.", 409)
        self._write(e["brain"], t, e["base_text"])
        self._set(eid, status="reverted", reverted_at=time.time())
        return self.get(eid)
