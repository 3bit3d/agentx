"""Brain backup to a private GitHub repository.

Each brain is snapshotted into its own git store under data/backups (the brain folder never gets a .git of its own)
and pushed to the branch ``agentx/<brain>`` of a repository the owner picks, with the GitHub token from the Code page.
Public repositories are refused: a brain holds memories and notes about the owner. Restoring first snapshots the
current state, so a restore can be undone like any checkpoint.
"""
from __future__ import annotations

import hashlib
import re
import time
from typing import TYPE_CHECKING, Any

from agentx.code.checkpoints import Checkpoints
from agentx.code.github import GitHub, GitHubError, parse_repo
from agentx.code.gitcmd import GitError, git
from agentx.code.gitops import auth_args
from agentx.core.errors import AppError

if TYPE_CHECKING:
    from agentx.container import Container

DAY = 24 * 3600


def branch_for(brain: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", brain.lower()).strip("-")
    return "agentx/" + (s or hashlib.sha1(brain.encode()).hexdigest()[:8])


class BrainBackup:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self._busy = False

    # ---- settings --------------------------------------------------------------------------
    def conf(self) -> dict[str, Any]:
        return self.c.settings.get("backup") or {}

    def status(self) -> dict[str, Any]:
        conf = self.conf()
        gh = self.c.settings.get("github") or {}
        return {"github": bool(gh.get("token")), "login": gh.get("login", ""), "repo": conf.get("repo", ""),
                "auto": bool(conf.get("auto")), "busy": self._busy, "brains": conf.get("brains") or {},
                "branches": {b: branch_for(b) for b in self.c.brains.names()}}

    async def configure(self, repo: str, auto: bool) -> dict[str, Any]:
        repo = repo.strip()
        if repo:
            parsed = parse_repo(repo if "/" in repo and "github.com" in repo else f"https://github.com/{repo}")
            if not parsed:
                raise AppError("Tên kho phải có dạng chủ-sở-hữu/tên-kho")
            info = await self._gh().repo_info(*parsed)
            if not info["private"]:
                raise AppError("Kho này đang công khai. Bộ não chứa ký ức và ghi chú riêng, hãy chọn kho riêng tư (private).")
            if not info["can_push"]:
                raise AppError("Token không có quyền ghi vào kho này")
            repo = info["full_name"]
        self.c.settings.set("backup", {**self.conf(), "repo": repo, "auto": bool(auto and repo)})
        return self.status()

    def _gh(self) -> GitHub:
        try:
            return GitHub(self.c.code.github_token())
        except GitHubError as exc:
            raise AppError("Kết nối GitHub ở trang Lập trình trước") from exc

    def _remote(self) -> str:
        repo = self.conf().get("repo")
        if not repo:
            raise AppError("Chưa chọn kho sao lưu")
        return f"https://github.com/{repo}.git"

    def _store(self, brain: str) -> Checkpoints:
        return Checkpoints(self.c.config.data_dir / "backups" / (branch_for(brain).split("/", 1)[1] + ".git"),
                           self.c.brains.get(brain).root)

    def _record(self, brain: str, **fields: Any) -> None:
        conf = self.conf()
        brains = dict(conf.get("brains") or {})
        brains[brain] = {**brains.get(brain, {}), **fields}
        self.c.settings.set("backup", {**conf, "brains": brains})

    # ---- backup / restore --------------------------------------------------------------------
    async def _fetch(self, store: Checkpoints, brain: str) -> str:
        """The remote branch's latest commit fetched into the local store, or '' when it does not exist yet."""
        url, token = self._remote(), self.c.code.github_token()
        ref = f"refs/remotes/backup/{branch_for(brain)}"
        res = await git(*auth_args(token, url), "fetch", "--quiet", "--no-tags", url,
                        f"+refs/heads/{branch_for(brain)}:{ref}", git_dir=str(store.store), check=False, timeout=600)
        if res.code:
            if "couldn't find remote ref" in (res.err + res.out).lower():
                return ""
            raise GitError((res.err or res.out).strip()[-400:])
        return (await git("rev-parse", ref, git_dir=str(store.store))).out.strip()

    async def backup(self, brain: str) -> dict[str, Any]:
        url, token = self._remote(), self.c.code.github_token()
        store = self._store(brain)
        await store.ensure()
        await store.snapshot(time.strftime("Sao lưu %Y-%m-%d %H:%M"))
        head = await store.head()
        if not head:
            return {"brain": brain, "pushed": False, "note": "Bộ não trống"}
        remote = await self._fetch(store, brain)
        if remote and remote != head:
            ancestor = await git("merge-base", "--is-ancestor", remote, head, git_dir=str(store.store), check=False)
            if ancestor.code:  # backed up from another machine meanwhile: keep its history, this machine's files win
                tree = (await git("rev-parse", f"{head}^{{tree}}", git_dir=str(store.store))).out.strip()
                merged = (await git("commit-tree", tree, "-p", head, "-p", remote, "-m", "Gộp bản sao lưu từ máy khác",
                                    git_dir=str(store.store))).out.strip()
                await git("update-ref", "HEAD", merged, git_dir=str(store.store))
                head = merged
        if remote != head:
            await git(*auth_args(token, url), "push", "--quiet", url, f"HEAD:refs/heads/{branch_for(brain)}",
                      git_dir=str(store.store), timeout=900)
        self._record(brain, at=time.time(), sha=head, error="")
        return {"brain": brain, "pushed": remote != head, "sha": head}

    async def backup_all(self) -> list[dict[str, Any]]:
        if self._busy:
            raise AppError("Đang sao lưu, chờ chút")
        self._busy = True
        out = []
        try:
            for brain in self.c.brains.names():
                try:
                    out.append(await self.backup(brain))
                except (GitError, AppError) as exc:
                    msg = getattr(exc, "message", None) or str(exc)
                    self._record(brain, error=msg[:300], failed_at=time.time())
                    out.append({"brain": brain, "error": msg})
        finally:
            self._busy = False
        self.c.bus.publish("backup.changed", {})
        return out

    async def versions(self, brain: str) -> list[dict[str, Any]]:
        store = self._store(brain)
        await store.ensure()
        remote = await self._fetch(store, brain)
        if not remote:
            return []
        res = await git("log", "-n50", "--format=%H\x1f%ct\x1f%s", remote, git_dir=str(store.store))
        rows = []
        for line in filter(None, res.out.splitlines()):
            sha, ct, label = line.split("\x1f", 2)
            rows.append({"sha": sha, "at": float(ct), "label": label})
        return rows

    async def restore(self, brain: str, sha: str) -> dict[str, Any]:
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise AppError("Mã phiên bản không hợp lệ")
        store = self._store(brain)
        await store.ensure()
        await self._fetch(store, brain)
        safety = await store.restore(sha)
        self.c.bus.publish("brain.changed", {"brain": brain})
        return {"restored": sha, "safety": safety.id if safety else None}

    async def tick(self) -> None:
        conf = self.conf()
        if not conf.get("auto") or not conf.get("repo") or self._busy:
            return
        brains = conf.get("brains") or {}
        last = min((brains.get(b, {}).get("at", 0) for b in self.c.brains.names()), default=0)
        failed = max((v.get("failed_at", 0) for v in brains.values()), default=0)
        if time.time() - last > DAY and time.time() - failed > 3600:
            results = await self.backup_all()
            bad = [r for r in results if r.get("error")]
            if bad:
                await self.c.push("backup", "Sao lưu bộ não lên GitHub bị lỗi",
                                  "\n".join(f"{r['brain']}: {r['error']}" for r in bad), "/settings")
