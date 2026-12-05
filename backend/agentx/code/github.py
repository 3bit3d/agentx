"""GitHub REST calls with the owner's token: who am I, my repositories, pull requests."""
from __future__ import annotations

import re

import httpx

API = "https://api.github.com"


class GitHubError(Exception):
    pass


def parse_repo(url: str) -> tuple[str, str] | None:
    """owner/name from https://github.com/owner/name(.git) or git@github.com:owner/name.git."""
    m = re.search(r"github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", url.strip())
    return (m.group(1), m.group(2)) if m else None


class GitHub:
    def __init__(self, token: str) -> None:
        if not token:
            raise GitHubError("Chưa kết nối GitHub")
        self.token = token

    async def _call(self, method: str, path: str, **kw):
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.request(method, API + path, headers={
                "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "AgentX"}, **kw)
        if r.status_code == 401:
            raise GitHubError("Token GitHub sai hoặc đã hết hạn")
        if r.status_code >= 400:
            try:
                body = r.json()
                msg = body.get("message", "")
                details = "; ".join(e.get("message", "") for e in body.get("errors", []) if isinstance(e, dict))
            except Exception:
                msg, details = r.text[:200], ""
            raise GitHubError(f"GitHub {r.status_code}: {msg}{(' (' + details + ')') if details else ''}")
        return r.json() if r.content else None

    async def me(self) -> dict:
        u = await self._call("GET", "/user")
        return {"login": u["login"], "name": u.get("name") or u["login"], "avatar": u.get("avatar_url", "")}

    async def repos(self, query: str = "") -> list[dict]:
        rows = await self._call("GET", "/user/repos", params={"per_page": 100, "sort": "pushed",
                                                               "affiliation": "owner,collaborator,organization_member"})
        out = [{"full_name": r["full_name"], "private": r["private"], "url": r["clone_url"],
                "description": r.get("description") or "", "pushed_at": r.get("pushed_at") or ""} for r in rows]
        q = query.lower().strip()
        return [r for r in out if q in r["full_name"].lower()] if q else out

    async def pulls(self, owner: str, repo: str) -> list[dict]:
        rows = await self._call("GET", f"/repos/{owner}/{repo}/pulls", params={"state": "open", "per_page": 50})
        return [{"number": p["number"], "title": p["title"], "url": p["html_url"], "head": p["head"]["ref"],
                 "base": p["base"]["ref"], "draft": p.get("draft", False), "author": p["user"]["login"]} for p in rows]

    async def repo_info(self, owner: str, repo: str) -> dict:
        r = await self._call("GET", f"/repos/{owner}/{repo}")
        return {"full_name": r["full_name"], "private": r["private"], "url": r["clone_url"],
                "can_push": bool((r.get("permissions") or {}).get("push"))}

    async def default_branch(self, owner: str, repo: str) -> str:
        return (await self._call("GET", f"/repos/{owner}/{repo}"))["default_branch"]

    async def create_pull(self, owner: str, repo: str, head: str, base: str, title: str, body: str,
                          draft: bool = False) -> dict:
        p = await self._call("POST", f"/repos/{owner}/{repo}/pulls",
                             json={"head": head, "base": base, "title": title, "body": body, "draft": draft})
        return {"number": p["number"], "url": p["html_url"]}
