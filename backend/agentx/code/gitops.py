"""The project's own git: status, diffs, commit, branches, pull and push.

A GitHub token, when saved, is handed to git per command as an HTTP header scoped to github.com. It is never written
into the repository's config or its remote URL, so nothing in the project folder leaks it.
"""
from __future__ import annotations

import base64
from pathlib import Path

from agentx.code.gitcmd import GitError, GitResult, git

KINDS = {"M": "modified", "A": "added", "D": "deleted", "R": "renamed", "C": "copied", "U": "conflict",
         "?": "untracked", "T": "modified"}


def auth_args(token: str, url: str = "") -> list[str]:
    """-c options that let one git command reach github.com with the token."""
    if not token or (url and "github.com" not in url):
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}",
            "-c", "credential.helper="]


class Repo:
    def __init__(self, root: Path, token: str = "") -> None:
        self.root, self.token = root, token

    async def _git(self, *args: str, check: bool = True, timeout: float = 120) -> GitResult:
        return await git(*args, cwd=str(self.root), check=check, timeout=timeout)

    async def is_repo(self) -> bool:
        if not (self.root / ".git").exists():
            return False
        res = await self._git("rev-parse", "--is-inside-work-tree", check=False)
        return res.code == 0 and res.out.strip() == "true"

    async def init(self) -> None:
        await self._git("init", "--quiet", "-b", "main")

    async def remote_url(self) -> str:
        res = await self._git("remote", "get-url", "origin", check=False)
        return res.out.strip() if res.code == 0 else ""

    async def status(self) -> dict:
        if not await self.is_repo():
            return {"repo": False}
        res = await self._git("status", "--porcelain=v1", "--branch", "-z", "--untracked-files=all")
        parts = res.out.split("\0")
        branch, upstream, ahead, behind = "", "", 0, 0
        files = []
        i = 0
        while i < len(parts):
            row = parts[i]
            i += 1
            if not row:
                continue
            if row.startswith("## "):
                head = row[3:]
                if head.startswith("No commits yet on "):
                    branch = head.removeprefix("No commits yet on ")
                    continue
                name, _, rest = head.partition("...")
                branch = name.strip()
                if rest:
                    upstream = rest.split(" ")[0]
                    if "ahead " in rest:
                        ahead = int(rest.split("ahead ")[1].split(",")[0].rstrip("]"))
                    if "behind " in rest:
                        behind = int(rest.split("behind ")[1].rstrip("]"))
                continue
            x, y, path = row[0], row[1], row[3:]
            old = ""
            if x in "RC":
                old = parts[i]
                i += 1
            staged = x not in " ?"
            kind = KINDS.get(y if y not in " " else x, "modified")
            if x == "U" or y == "U" or (x, y) in (("A", "A"), ("D", "D")):
                kind = "conflict"
            files.append({"path": path, "old": old, "kind": kind, "staged": staged})
        return {"repo": True, "branch": branch or "(detached)", "upstream": upstream, "ahead": ahead,
                "behind": behind, "files": files, "remote": await self.remote_url()}

    async def file_at_head(self, path: str) -> str | None:
        res = await self._git("show", f"HEAD:{path}", check=False)
        return res.out if res.code == 0 else None

    async def commit(self, message: str, paths: list[str] | None = None, name: str = "", email: str = "") -> str:
        if not message.strip():
            raise GitError("Cần nội dung commit")
        if paths:
            await self._git("add", "-A", "--", *paths)
        else:
            await self._git("add", "-A")
        ident = []
        if not (await self._git("config", "user.email", check=False)).out.strip():
            ident = ["-c", f"user.name={name or 'AgentX'}", "-c", f"user.email={email or 'agentx@localhost'}"]
        args = [*ident, "commit", "--quiet", "-m", message]
        if paths:
            args += ["--", *paths]
        await self._git(*args)
        return (await self._git("rev-parse", "--short", "HEAD")).out.strip()

    async def discard(self, paths: list[str]) -> None:
        """Throw away uncommitted changes to these files (untracked ones are deleted)."""
        tracked = []
        for p in paths:
            known = await self._git("ls-files", "--error-unmatch", "--", p, check=False)
            if known.code == 0:
                tracked.append(p)
            else:
                (self.root / p).unlink(missing_ok=True)
        if tracked:
            await self._git("restore", "--staged", "--worktree", "--source=HEAD", "--", *tracked)

    async def log(self, limit: int = 40) -> list[dict]:
        res = await self._git("log", f"-n{limit}", "--format=%h\x1f%an\x1f%ct\x1f%s", check=False)
        if res.code:
            return []
        out = []
        for line in res.out.splitlines():
            sha, author, ct, subject = line.split("\x1f", 3)
            out.append({"sha": sha, "author": author, "at": float(ct), "subject": subject})
        return out

    async def branches(self) -> list[dict]:
        res = await self._git("branch", "--format=%(HEAD)\x1f%(refname:short)", check=False)
        return [{"name": n, "current": h == "*"} for h, n in
                (line.split("\x1f", 1) for line in res.out.splitlines() if "\x1f" in line)]

    async def checkout(self, branch: str, create: bool = False) -> None:
        await self._git("switch", *(["-c"] if create else []), branch)

    async def _remote(self, *args: str, timeout: float = 300) -> str:
        url = await self.remote_url()
        if not url:
            raise GitError("Dự án chưa có remote origin")
        res = await git(*auth_args(self.token, url), *args, cwd=str(self.root), timeout=timeout)
        return (res.out + res.err).strip()

    async def pull(self) -> str:
        return await self._remote("pull", "--ff-only")

    async def push(self) -> str:
        st = await self.status()
        branch = st.get("branch", "")
        if not branch or branch == "(detached)":
            raise GitError("Không ở nhánh nào để đẩy")
        return await self._remote("push", "-u", "origin", branch)


async def clone(url: str, dest: Path, token: str = "") -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    await git(*auth_args(token, url), "clone", "--quiet", url, str(dest), timeout=900)
