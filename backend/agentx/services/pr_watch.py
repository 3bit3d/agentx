"""Watch a pull request's CI on GitHub: tell the owner when it turns red or green, fix it, merge it.

Each watch belongs to a coding project whose origin is on GitHub. Every few minutes AgentX reads the PR and its
checks. When the checks fail and auto-fix is on, AgentX takes the PR branch into a separate folder, gives the AI the
failing logs in a chat of that folder, then pushes its commits back to the branch, at most ``max_fixes`` times per
watch. When the checks pass and auto-merge is on, AgentX merges the PR. A merged or closed PR ends the watch.
Everything is opt-in per PR, and every step lands in the owner's notifications.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from agentx.code.github import GitHubError, parse_repo
from agentx.code.gitcmd import GitError
from agentx.core.errors import AppError, NotFound

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger("agentx.prwatch")

KEY = "code.pr_watches"
EVERY = 120          # seconds between looks at one PR
MAX_WATCHES = 20
METHODS = ("squash", "merge", "rebase")
LOG_TAIL = 6000

FIX_PROMPT = """CI failed on pull request #{number} "{title}" (branch {head} into {base}).
This folder is that branch, freshly checked out from GitHub.

Failing checks:
{failing}

End of the failing logs:
{logs}

Find the cause and fix it here with the smallest correct change. Run the failing test or build locally if you can.
Then commit your changes with a clear message (git add and git commit in this folder). Do not push and do not
switch branches: AgentX pushes your commits to {head} when you finish. If the failure is not caused by the code
(an expired secret, a flaky runner, a missing permission), change nothing and explain what the owner must do."""


class PrWatch:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.busy: set[str] = set()     # watches being fixed or merged right now
        self._last: dict[str, float] = {}

    # ---- store --------------------------------------------------------------------------------
    def all(self) -> list[dict[str, Any]]:
        return list(self.c.settings.get(KEY) or [])

    def _save(self, rows: list[dict[str, Any]]) -> None:
        self.c.settings.set(KEY, rows)

    def _update(self, wid: str, **changes: Any) -> dict[str, Any] | None:
        rows = self.all()
        for r in rows:
            if r["id"] == wid:
                r.update(changes)
                self._save(rows)
                return r
        return None

    def of_project(self, pid: str) -> list[dict[str, Any]]:
        return [{**w, "busy": w["id"] in self.busy} for w in self.all() if w["project"] == pid]

    async def _repo(self, pid: str) -> tuple[str, str]:
        repo = parse_repo(await self.c.code.repo(pid).remote_url())
        if not repo:
            raise AppError("Remote origin của dự án không phải GitHub")
        return repo

    async def add(self, pid: str, number: int, auto_fix: bool, auto_merge: bool, method: str,
                  max_fixes: int = 3) -> dict[str, Any]:
        if method not in METHODS:
            raise AppError("Cách gộp không hợp lệ")
        if self.c.code.project(pid)["parent"]:
            raise AppError("Theo dõi pull request ở dự án gốc, không phải ở nhánh riêng")
        owner, name = await self._repo(pid)
        try:
            pr = await self.c.code.gh().pull(owner, name, number)
        except GitHubError as exc:
            raise AppError(str(exc)) from exc
        if pr["state"] != "open":
            raise AppError(f"Pull request #{number} đã đóng")
        rows = [r for r in self.all() if not (r["project"] == pid and r["number"] == number)]
        if len(rows) >= MAX_WATCHES:
            raise AppError(f"Tối đa {MAX_WATCHES} pull request được theo dõi cùng lúc")
        row = {"id": f"{pid}-{number}", "project": pid, "repo": f"{owner}/{name}", "number": number,
               "title": pr["title"], "url": pr["url"], "head": pr["head"], "base": pr["base"],
               "auto_fix": bool(auto_fix), "auto_merge": bool(auto_merge), "method": method,
               "max_fixes": max(0, min(int(max_fixes), 5)), "fixes": 0, "fixed_sha": "", "sha": "",
               "state": "", "checks": [], "note": "", "chat": "", "created": time.time(), "checked": 0}
        self._save([*rows, row])
        self._last.pop(row["id"], None)
        await self.check(row["id"])
        return next(r for r in self.all() if r["id"] == row["id"])

    def change(self, wid: str, **changes: Any) -> dict[str, Any]:
        allowed = {k: v for k, v in changes.items() if k in ("auto_fix", "auto_merge", "method", "max_fixes")
                   and v is not None}
        if allowed.get("method") and allowed["method"] not in METHODS:
            raise AppError("Cách gộp không hợp lệ")
        if "max_fixes" in allowed:
            allowed["max_fixes"] = max(0, min(int(allowed["max_fixes"]), 5))
        row = self._update(wid, **allowed)
        if not row:
            raise NotFound("Không có theo dõi này")
        return row

    def remove(self, wid: str) -> None:
        self._save([r for r in self.all() if r["id"] != wid])

    # ---- loop ---------------------------------------------------------------------------------
    async def tick(self) -> None:
        if not self.c.code.github_token():
            return
        now = time.time()
        for row in self.all():
            if row["id"] in self.busy or now - self._last.get(row["id"], 0) < EVERY:
                continue
            self._last[row["id"]] = now
            try:
                await self.check(row["id"])
            except Exception as exc:  # one broken watch must not stop the others
                log.warning("pr watch %s failed: %s", row["id"], exc)
                self._update(row["id"], note=str(exc)[:300])

    async def check(self, wid: str) -> None:
        row = next((r for r in self.all() if r["id"] == wid), None)
        if not row:
            return
        owner, name = row["repo"].split("/", 1)
        gh = self.c.code.gh()
        try:
            pr = await gh.pull(owner, name, row["number"])
            ci = await gh.checks(owner, name, pr["head_sha"]) if pr["state"] == "open" else {"state": "", "checks": []}
        except GitHubError as exc:
            self._update(wid, note=str(exc)[:300], checked=time.time())
            return
        label = f"PR #{row['number']} {row['title'][:60]}"
        if pr["merged"] or pr["state"] != "open":
            self.remove(wid)
            self.c.notify("code", f"{label}: {'đã gộp' if pr['merged'] else 'đã đóng'}, thôi theo dõi", "", "/code")
            return
        before, state = row["state"], ci["state"]
        row = self._update(wid, title=pr["title"], head=pr["head"], sha=pr["head_sha"], state=state,
                           checks=ci["checks"][:30], checked=time.time(), note="") or row
        if state != before and before:
            if state == "failure":
                self.c.notify("code", f"{label}: CI lỗi", ", ".join(c["name"] for c in ci["checks"]
                                                                   if c["state"] == "failure")[:300], "/code")
            elif state == "success":
                self.c.notify("code", f"{label}: CI đã xanh", "", "/code")
        if state == "failure" and row["auto_fix"] and row["fixed_sha"] != pr["head_sha"]:
            if not pr["same_repo"]:
                self._update(wid, note="PR từ fork: AgentX không đẩy được vào nhánh của người khác")
            elif row["fixes"] >= row["max_fixes"]:  # the last fix did not turn it green: a person takes over
                self._update(wid, note=f"Đã thử sửa {row['fixes']} lần, dừng tự sửa. Xem lại bằng tay.")
            else:
                self._spawn(wid, self.fix(wid, pr, ci))
        elif state in ("success", "none") and row["auto_merge"] and not pr["draft"]:
            if state == "none":
                self._update(wid, note="PR không có kiểm tra CI nào: không tự gộp")
            else:
                self._spawn(wid, self.merge(wid, pr))

    def _spawn(self, wid: str, job) -> None:
        self.busy.add(wid)

        async def run() -> None:
            try:
                await job
            except Exception as exc:
                log.warning("pr watch job %s failed: %s", wid, exc)
                self._update(wid, note=str(exc)[:300])
                self.c.notify("code", f"Theo dõi PR lỗi: {exc}"[:200], "", "/code")
            finally:
                self.busy.discard(wid)
        asyncio.get_running_loop().create_task(run())

    # ---- actions ------------------------------------------------------------------------------
    async def failing_logs(self, owner: str, name: str, checks: list[dict]) -> str:
        parts = []
        for chk in [c for c in checks if c["state"] == "failure"][:3]:
            text = await self.c.code.gh().job_log(owner, name, chk["id"]) if chk["id"] and chk["app"] == "github-actions" else ""
            parts.append(f"## {chk['name']}\n{(text or '(no log available: ' + chk['url'] + ')')[-LOG_TAIL // 3 * 2:]}")
        return "\n\n".join(parts)[-LOG_TAIL:] or "(no logs)"

    async def fix(self, wid: str, pr: dict, ci: dict) -> None:
        row = self._update(wid, fixed_sha=pr["head_sha"], fixes=(self._row(wid) or {}).get("fixes", 0) + 1,
                           note="Đang sửa")
        if not row:
            return
        owner, name = row["repo"].split("/", 1)
        try:
            wt = await self.c.code.pr_worktree(row["project"], row["number"], pr["head"])
        except GitError as exc:
            raise AppError(f"Không lấy được nhánh {pr['head']}: {exc}") from exc
        failing = "\n".join(f"- {c['name']} {c['url']}" for c in ci["checks"] if c["state"] == "failure")
        prompt = FIX_PROMPT.format(number=row["number"], title=row["title"], head=pr["head"], base=pr["base"],
                                   failing=failing or "-", logs=await self.failing_logs(owner, name, ci["checks"]))
        session = self.c.chat.create_session(title=f"Sửa CI · PR #{row['number']}", project_id=wt["id"],
                                             brain=self.c.settings.get("active_brain"))
        self._update(wid, chat=session["id"])
        self.c.notify("code", f"Đang sửa CI cho PR #{row['number']} (lần {row['fixes']})", "", f"/chat/{session['id']}")
        errors: list[str] = []
        async for ev in self.c.chat_service.stream_turn(session["id"], prompt, mode="auto"):
            if ev["type"] == "error":
                errors.append(ev.get("message", ""))
        head = (await self.c.code.repo(wt["id"]).log(1) or [{}])[0].get("sha", "")
        ahead = await self._ahead(wt["id"], pr["head"])
        if not ahead:
            self._update(wid, note="AI không commit gì: xem cuộc trò chuyện")
            self.c.notify("code", f"PR #{row['number']}: AI chưa sửa được CI", "; ".join(errors)[:300] or
                          "Xem giải thích trong cuộc trò chuyện", f"/chat/{session['id']}")
            return
        await self.c.code.push_to(wt["id"], pr["head"])
        self._update(wid, note=f"Đã đẩy bản sửa {head}, chờ CI chạy lại")
        self.c.notify("code", f"PR #{row['number']}: đã đẩy bản sửa CI ({ahead} commit)", "", f"/chat/{session['id']}")

    async def _ahead(self, wid: str, ref: str) -> int:
        from agentx.code.gitcmd import git
        res = await git("rev-list", "--count", f"origin/{ref}..HEAD", cwd=str(self.c.code.root(wid)), check=False)
        return int(res.out.strip() or 0) if res.code == 0 else 0

    async def merge(self, wid: str, pr: dict) -> None:
        row = self._row(wid)
        if not row:
            return
        owner, name = row["repo"].split("/", 1)
        if pr["mergeable"] is False:
            self._update(wid, note="GitHub báo PR đang xung đột, chưa gộp được")
            return
        try:
            res = await self.c.code.gh().merge(owner, name, row["number"], pr["head_sha"], row["method"])
        except GitHubError as exc:
            self._update(wid, note=str(exc)[:300])
            self.c.notify("code", f"PR #{row['number']}: chưa tự gộp được", str(exc)[:300], "/code")
            return
        if res["merged"]:
            self.remove(wid)
            self.c.notify("code", f"PR #{row['number']} đã được gộp tự động", row["title"][:200], "/code")

    def _row(self, wid: str) -> dict[str, Any] | None:
        return next((r for r in self.all() if r["id"] == wid), None)
