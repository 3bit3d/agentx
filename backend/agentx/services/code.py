"""Coding workspace: projects (folders on disk), their files, checkpoints, git, GitHub and terminals.

A project is only a pointer to a folder. Forgetting a project never touches the folder; deleting files happens only
through explicit file actions, and those take a checkpoint first so they can be undone.
"""
from __future__ import annotations

import contextlib
import re
import sys
import time
import unicodedata
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentx.code.checkpoints import Checkpoints
from agentx.code.files import ProjectFiles
from agentx.code.github import GitHub, GitHubError, parse_repo
from agentx.code.gitcmd import GitError, git
from agentx.code.gitops import Repo, auth_args, clone
from agentx.code.terminal import Terminals
from agentx.core.errors import AppError, NotFound

if TYPE_CHECKING:
    from agentx.container import Container

MAX_CHECKPOINTS_SHOWN = 100
WORKTREE = "worktree:"  # projects.origin of a separate branch folder: worktree:<parent project id>


def remove_tree(path: Path) -> None:
    """rmtree that also removes git's read-only object files on Windows."""
    import os
    import shutil
    import stat

    def unlock(fn, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        fn(p)

    shutil.rmtree(path, onexc=unlock) if sys.version_info >= (3, 12) else shutil.rmtree(path, onerror=unlock)


def branch_slug(name: str) -> str:
    """A git branch word from any title: 'Sửa trang chủ' -> 'sua-trang-chu'."""
    plain = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:30].strip("-")


def slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-.")
    return s[:80] or "project"


def coding_prompt(project: dict[str, Any], api_engine: bool) -> str:
    tools = ("Use the code_* tools (code_list, code_read, code_search, code_edit, code_write, code_run); paths are "
             "relative to the project folder." if api_engine else
             "Your working directory is the project folder; edit files there directly.")
    return (f"\n\n# CODING PROJECT\nThis chat works on the project “{project['name']}” at {project['path']}. {tools} "
            "Read the relevant code before changing it, keep changes small and focused, follow the project's existing "
            "style, and run the tests or build if the project has them. Do not commit or push unless the owner asks: "
            "AgentX takes a checkpoint before every turn, so the owner can review and undo your changes. "
            "End with a short summary of what you changed and why.")


class CodeService:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.terminals = Terminals()
        self.home = c.config.data_dir / "projects"

    # ---- projects ----------------------------------------------------------------------------
    @staticmethod
    def _shape(r: Any) -> dict:
        p = dict(r)
        origin = p.get("origin") or ""
        p["parent"] = origin.removeprefix(WORKTREE) if origin.startswith(WORKTREE) else ""
        return p

    def list(self) -> list[dict]:
        rows = self.c.db.query("SELECT * FROM projects ORDER BY opened_at DESC")
        out = []
        for r in rows:
            p = self._shape(r)
            p["exists"] = Path(p["path"]).is_dir()
            out.append(p)
        return out

    def project(self, pid: str) -> dict:
        r = self.c.db.one("SELECT * FROM projects WHERE id=?", (pid,))
        if not r:
            raise NotFound("Không tìm thấy dự án")
        return self._shape(r)

    def root(self, pid: str) -> Path:
        p = Path(self.project(pid)["path"])
        if not p.is_dir():
            raise AppError("Thư mục của dự án không còn tồn tại")
        return p

    def _check_folder(self, path: Path) -> Path:
        path = path.expanduser().resolve()
        if not path.is_dir():
            raise AppError("Thư mục không tồn tại")
        if path.parent == path or path == Path.home().resolve():
            raise AppError("Chọn một thư mục dự án cụ thể, không chọn cả ổ đĩa hay thư mục người dùng")
        data = self.c.config.data_dir.resolve()
        if path == data or data in path.parents and self.home.resolve() not in [path, *path.parents]:
            raise AppError("Thư mục này là dữ liệu của AgentX")
        return path

    def _insert(self, path: Path, name: str = "", origin: str = "") -> dict:
        have = self.c.db.one("SELECT id FROM projects WHERE path=?", (str(path),))
        if have:
            self.touch(have["id"])
            return self.project(have["id"])
        pid, now = uuid.uuid4().hex[:10], time.time()
        self.c.db.execute("INSERT INTO projects(id, name, path, origin, created_at, opened_at) VALUES(?,?,?,?,?,?)",
                          (pid, name or path.name, str(path), origin, now, now))
        self.c.bus.publish("code.changed", {"project": pid})
        return self.project(pid)

    def add(self, path: str, name: str = "") -> dict:
        return self._insert(self._check_folder(Path(path)), name.strip())

    def create(self, name: str, parent: str = "") -> dict:
        name = name.strip()
        if not name:
            raise AppError("Cần tên dự án")
        base = Path(parent).expanduser().resolve() if parent else self.home
        if parent and not base.is_dir():
            raise AppError("Thư mục cha không tồn tại")
        dest = base / slug(name)
        if dest.exists():
            raise AppError(f"Đã có thư mục {dest}")
        dest.mkdir(parents=True)
        (dest / "README.md").write_text(f"# {name}\n", encoding="utf-8")
        return self._insert(dest, name)

    async def clone(self, url: str, name: str = "", parent: str = "") -> dict:
        url = url.strip()
        if not re.match(r"^(https://|git@|ssh://)\S+$", url):
            raise AppError("Địa chỉ repo phải bắt đầu bằng https://, ssh:// hoặc git@")
        repo = parse_repo(url)
        folder = slug(name or (repo[1] if repo else url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")))
        base = Path(parent).expanduser().resolve() if parent else self.home
        dest = base / folder
        if dest.exists():
            raise AppError(f"Đã có thư mục {dest}")
        try:
            await clone(url, dest, self.github_token())
        except GitError as exc:
            raise AppError(f"Không clone được: {exc}") from exc
        return self._insert(dest, name.strip() or folder, url)

    def touch(self, pid: str) -> None:
        self.c.db.execute("UPDATE projects SET opened_at=? WHERE id=?", (time.time(), pid))

    def rename(self, pid: str, name: str) -> dict:
        self.project(pid)
        if not name.strip():
            raise AppError("Cần tên dự án")
        self.c.db.execute("UPDATE projects SET name=? WHERE id=?", (name.strip()[:120], pid))
        return self.project(pid)

    def forget(self, pid: str) -> None:
        """Remove from the list. The folder and its files stay where they are; checkpoints are dropped."""
        self.project(pid)
        self.terminals.close_project(pid)
        self.c.db.execute("UPDATE chat_sessions SET project_id=NULL WHERE project_id=?", (pid,))
        self.c.db.execute("DELETE FROM projects WHERE id=?", (pid,))
        store = self._store(pid)
        if store.exists():
            remove_tree(store)
        self.c.bus.publish("code.changed", {"project": pid})

    # ---- files -------------------------------------------------------------------------------
    def files(self, pid: str) -> ProjectFiles:
        return ProjectFiles(self.root(pid))

    # ---- checkpoints -------------------------------------------------------------------------
    def _store(self, pid: str) -> Path:
        return self.c.config.data_dir / "checkpoints" / f"{pid}.git"

    def checkpoints(self, pid: str) -> Checkpoints:
        return Checkpoints(self._store(pid), self.root(pid))

    async def checkpoint(self, pid: str, label: str) -> str:
        """Snapshot now; returns the checkpoint id (the previous one when nothing changed)."""
        cp = self.checkpoints(pid)
        made = await cp.snapshot(label)
        if made:
            self.c.bus.publish("code.checkpoint", {"project": pid})
        return made.id if made else await cp.head()

    async def diff_file(self, pid: str, sha: str, path: str) -> dict:
        files = self.files(pid)
        before = await self.checkpoints(pid).file_at(sha, path)
        p = files.path(path)
        after = None
        if p.is_file():
            got = files.read(path)
            after = None if got.get("binary") or got.get("too_big") else got["content"]
        return {"path": path, "before": (before or "").replace("\r\n", "\n") if before is not None else None,
                "after": after}

    # ---- git ---------------------------------------------------------------------------------
    def repo(self, pid: str) -> Repo:
        return Repo(self.root(pid), self.github_token())

    async def git_diff(self, pid: str, path: str) -> dict:
        files = self.files(pid)
        before = await self.repo(pid).file_at_head(path)
        p = files.path(path)
        after = None
        if p.is_file():
            got = files.read(path)
            after = None if got.get("binary") or got.get("too_big") else got["content"]
        return {"path": path, "before": before.replace("\r\n", "\n") if before is not None else None, "after": after}

    # ---- GitHub ------------------------------------------------------------------------------
    def github_token(self) -> str:
        return (self.c.settings.get("github") or {}).get("token", "")

    def github_status(self) -> dict:
        conf = self.c.settings.get("github") or {}
        return {"connected": bool(conf.get("token")), "login": conf.get("login", ""), "name": conf.get("name", "")}

    async def github_connect(self, token: str) -> dict:
        token = token.strip()
        try:
            me = await GitHub(token).me()
        except GitHubError as exc:
            raise AppError(str(exc)) from exc
        self.c.settings.set("github", {"token": token, "login": me["login"], "name": me["name"]})
        return self.github_status()

    def github_disconnect(self) -> None:
        self.c.settings.set("github", {})

    def gh(self) -> GitHub:
        try:
            return GitHub(self.github_token())
        except GitHubError as exc:
            raise AppError(str(exc)) from exc

    async def pulls(self, pid: str) -> dict:
        url = await self.repo(pid).remote_url()
        repo = parse_repo(url)
        if not repo:
            return {"github": False, "pulls": []}
        try:
            return {"github": True, "repo": "/".join(repo), "pulls": await self.gh().pulls(*repo)}
        except GitHubError as exc:
            raise AppError(str(exc)) from exc

    async def create_pull(self, pid: str, title: str, body: str, base: str = "", draft: bool = False) -> dict:
        r = self.repo(pid)
        repo = parse_repo(await r.remote_url())
        if not repo:
            raise AppError("Remote origin không phải GitHub")
        st = await r.status()
        gh = self.gh()
        try:
            base = base or await gh.default_branch(*repo)
            if st["branch"] == base:
                raise AppError(f"Đang ở nhánh {base}. Tạo nhánh mới, commit rồi mới mở pull request.")
            if st["ahead"] or not st["upstream"]:
                await r.push()
            return await gh.create_pull(*repo, head=st["branch"], base=base, title=title, body=body, draft=draft)
        except (GitHubError, GitError) as exc:
            raise AppError(str(exc)) from exc


    # ---- separate branches (git worktrees) -----------------------------------------------------
    # A worktree is a second folder of the same repository on its own branch, so the AI can work on one job
    # without touching the files you are editing. AgentX lists it as a project of its own (origin worktree:<id>),
    # which gives it files, checkpoints, git, a terminal and chats for free.
    def _wt_dir(self, pid: str) -> Path:
        return self.c.config.data_dir / "worktrees" / pid

    async def _main_repo(self, pid: str) -> tuple[dict, Path]:
        parent = self.project(pid)
        if parent["parent"]:
            raise AppError("Đây đã là một nhánh riêng. Tạo nhánh riêng từ dự án gốc.")
        root = self.root(pid)
        if not await Repo(root).is_repo():
            raise AppError("Dự án chưa dùng git. Bật git ở thẻ Git trước.")
        if not await Repo(root).log(1):
            raise AppError("Dự án chưa có commit nào. Commit một lần rồi tạo nhánh riêng.")
        return parent, root

    async def add_worktree(self, pid: str, name: str = "") -> dict:
        parent, root = await self._main_repo(pid)
        short = branch_slug(name) or "viec"
        tag = uuid.uuid4().hex[:5]
        branch, dest = f"agentx/{short}-{tag}", self._wt_dir(pid) / f"{short}-{tag}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            await git("worktree", "add", "-b", branch, str(dest), "HEAD", cwd=str(root))
        except GitError as exc:
            raise AppError(f"Không tạo được nhánh riêng: {exc}") from exc
        return self._insert(dest, f"{parent['name']} · {name.strip()[:40] or short}", WORKTREE + pid)

    async def pr_worktree(self, pid: str, number: int, ref: str) -> dict:
        """A folder on a pull request's branch, fresh from GitHub (AgentX owns it, so it is reset each time)."""
        parent, root = await self._main_repo(pid)
        url = await Repo(root).remote_url()
        token = self.github_token()
        dest = self._wt_dir(pid) / f"pr-{number}"
        await git(*auth_args(token, url), "fetch", "--quiet", "origin",
                  f"+refs/heads/{ref}:refs/remotes/origin/{ref}", cwd=str(root), timeout=300)
        if (dest / ".git").exists():
            await git("reset", "--hard", "--quiet", f"origin/{ref}", cwd=str(dest))
            await git("clean", "-fdq", cwd=str(dest))
        else:
            if dest.exists():  # left over from a run that broke halfway
                remove_tree(dest)
            await git("worktree", "prune", cwd=str(root), check=False)
            dest.parent.mkdir(parents=True, exist_ok=True)
            await git("worktree", "add", "-B", f"agentx/pr-{number}", str(dest), f"origin/{ref}", cwd=str(root))
        return self._insert(dest, f"{parent['name']} · PR #{number}", WORKTREE + pid)

    async def push_to(self, wid: str, ref: str) -> str:
        root = self.root(wid)
        url = await Repo(root).remote_url()
        res = await git(*auth_args(self.github_token(), url), "push", "origin", f"HEAD:refs/heads/{ref}",
                        cwd=str(root), timeout=300)
        return (res.out + res.err).strip()

    async def remove_worktree(self, wid: str, force: bool = False) -> None:
        wt = self.project(wid)
        if not wt["parent"]:
            raise AppError("Đây không phải nhánh riêng")
        path = Path(wt["path"])
        if path.is_dir():
            st = await Repo(path).status()
            dirty = len(st.get("files") or [])
            if dirty and not force:
                raise AppError(f"Nhánh riêng còn {dirty} thay đổi chưa commit", 409)
            try:
                main = self.root(wt["parent"])
                await git("worktree", "remove", "--force", str(path), cwd=str(main))
            except (AppError, NotFound, GitError):
                remove_tree(path)
        with contextlib.suppress(AppError, NotFound, GitError):
            await git("worktree", "prune", cwd=str(self.root(wt["parent"])))
        self.forget(wid)

    async def merge_worktree(self, wid: str) -> dict:
        """Bring the branch into the main folder's current branch. Uncommitted work is committed first,
        and the main folder gets a checkpoint, so the merge can be undone."""
        wt = self.project(wid)
        if not wt["parent"]:
            raise AppError("Đây không phải nhánh riêng")
        main_id = wt["parent"]
        wt_repo, main = Repo(self.root(wid)), self.repo(main_id)
        st = await wt_repo.status()
        if st.get("files"):
            await wt_repo.commit(f"AgentX: {wt['name']}")
        branch = (await wt_repo.status())["branch"]
        target = (await main.status())["branch"]
        if (await main.status()).get("files"):
            raise AppError(f"Thư mục chính còn thay đổi chưa commit trên nhánh {target}. Commit hoặc bỏ chúng trước khi gộp.")
        await self.checkpoint(main_id, f"Trước khi gộp {branch}")
        root = str(self.root(main_id))
        known = (await git("config", "user.email", cwd=root, check=False)).out.strip()
        ident = [] if known else ["-c", "user.name=AgentX", "-c", "user.email=agentx@localhost"]
        res = await git(*ident, "merge", "--no-ff", "--no-edit", branch, cwd=root, check=False)
        if res.code:
            conflict = (await git("rev-parse", "-q", "--verify", "MERGE_HEAD", cwd=root, check=False)).code == 0
            await git("merge", "--abort", cwd=root, check=False)
            detail = (res.out + res.err).strip()[-400:]
            raise AppError(f"Gộp bị xung đột, đã huỷ gộp. Chi tiết: {detail}" if conflict
                           else f"Không gộp được: {detail}")
        self.c.bus.publish("code.changed", {"project": main_id})
        return {"branch": branch, "into": target}
