"""Coding workspace: projects, files, checkpoints, git, GitHub and terminals."""
from __future__ import annotations

import asyncio
import contextlib
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from agentx.api.deps import current_user, get_container
from agentx.container import Container
from agentx.core.errors import AppError, NotFound

router = APIRouter(prefix="/api/code", tags=["code"], dependencies=[Depends(current_user)])
sockets = APIRouter(prefix="/api/code", tags=["code"])


class AddBody(BaseModel):
    path: str = Field(min_length=1)
    name: str = ""


class CreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent: str = ""


class CloneBody(BaseModel):
    url: str = Field(min_length=1)
    name: str = ""
    parent: str = ""


class RenameBody(BaseModel):
    name: str


class WriteBody(BaseModel):
    path: str
    content: str
    version: str | None = None
    eol: str | None = Field(None, pattern="^(lf|crlf)$")


class NewFileBody(BaseModel):
    path: str = Field(min_length=1)
    folder: bool = False


class MoveBody(BaseModel):
    path: str
    to: str = Field(min_length=1)


class PathBody(BaseModel):
    path: str = Field(min_length=1)


class LabelBody(BaseModel):
    label: str = Field("Lưu thủ công", max_length=200)


class RestoreBody(BaseModel):
    paths: list[str] | None = None


class CommitBody(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    paths: list[str] | None = None


class PathsBody(BaseModel):
    paths: list[str] = Field(min_length=1)


class BranchBody(BaseModel):
    name: str = Field(min_length=1, max_length=200, pattern=r"^[^\s~^:?*\[\\]+$")
    create: bool = False


class TokenBody(BaseModel):
    token: str = Field(min_length=10)


class PullBody(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    body: str = ""
    base: str = ""
    draft: bool = False


# ---- projects ----------------------------------------------------------------------------------
@router.get("/projects")
def projects(c: Container = Depends(get_container)):
    return c.code.list()


@router.post("/projects")
def add_project(body: AddBody, c: Container = Depends(get_container)):
    return c.code.add(body.path, body.name)


@router.post("/projects/new")
def create_project(body: CreateBody, c: Container = Depends(get_container)):
    return c.code.create(body.name, body.parent)


@router.post("/projects/clone")
async def clone_project(body: CloneBody, c: Container = Depends(get_container)):
    return await c.code.clone(body.url, body.name, body.parent)


@router.get("/projects/{pid}")
def get_project(pid: str, c: Container = Depends(get_container)):
    c.code.touch(pid)
    p = c.code.project(pid)
    return {**p, "home": str(c.code.home)}


@router.patch("/projects/{pid}")
def rename_project(pid: str, body: RenameBody, c: Container = Depends(get_container)):
    return c.code.rename(pid, body.name)


@router.delete("/projects/{pid}")
def forget_project(pid: str, c: Container = Depends(get_container)):
    c.code.forget(pid)
    return {"ok": True}


@router.get("/projects/{pid}/chats")
def project_chats(pid: str, c: Container = Depends(get_container)):
    c.code.project(pid)
    return c.db.query("SELECT id, title, updated_at FROM chat_sessions WHERE project_id=? ORDER BY updated_at DESC "
                      "LIMIT 30", (pid,))


# ---- files -------------------------------------------------------------------------------------
@router.get("/projects/{pid}/tree")
def tree(pid: str, path: str = "", c: Container = Depends(get_container)):
    return c.code.files(pid).list(path)


@router.get("/projects/{pid}/file")
def read_file(pid: str, path: str, c: Container = Depends(get_container)):
    return c.code.files(pid).read(path)


@router.put("/projects/{pid}/file")
def write_file(pid: str, body: WriteBody, c: Container = Depends(get_container)):
    return c.code.files(pid).write(body.path, body.content, body.version, body.eol)


@router.post("/projects/{pid}/file")
def new_file(pid: str, body: NewFileBody, c: Container = Depends(get_container)):
    return c.code.files(pid).create(body.path, body.folder)


@router.post("/projects/{pid}/move")
async def move(pid: str, body: MoveBody, c: Container = Depends(get_container)):
    await c.code.checkpoint(pid, f"Trước khi đổi tên {body.path}")
    return c.code.files(pid).rename(body.path, body.to)


@router.post("/projects/{pid}/delete")
async def delete(pid: str, body: PathBody, c: Container = Depends(get_container)):
    await c.code.checkpoint(pid, f"Trước khi xoá {body.path}")
    c.code.files(pid).delete(body.path)
    return {"ok": True}


@router.get("/projects/{pid}/search")
def search(pid: str, q: str, glob: str = "", regex: bool = False, c: Container = Depends(get_container)):
    try:
        return c.code.files(pid).search(q, glob, regex=regex)
    except Exception as exc:  # a bad regular expression
        if isinstance(exc, AppError):
            raise
        raise AppError(f"Biểu thức tìm kiếm lỗi: {exc}") from exc


# ---- checkpoints -------------------------------------------------------------------------------
@router.get("/projects/{pid}/checkpoints")
async def checkpoints(pid: str, c: Container = Depends(get_container)):
    return [cp.to_dict() for cp in await c.code.checkpoints(pid).list(100)]


@router.post("/projects/{pid}/checkpoints")
async def make_checkpoint(pid: str, body: LabelBody, c: Container = Depends(get_container)):
    cp = await c.code.checkpoints(pid).snapshot(body.label)
    c.bus.publish("code.checkpoint", {"project": pid})
    return {"created": cp.to_dict() if cp else None}


@router.get("/projects/{pid}/checkpoints/{sha}/changes")
async def checkpoint_changes(pid: str, sha: str, c: Container = Depends(get_container)):
    return await c.code.checkpoints(pid).changes(sha)


@router.get("/projects/{pid}/checkpoints/{sha}/diff")
async def checkpoint_diff(pid: str, sha: str, path: str, c: Container = Depends(get_container)):
    return await c.code.diff_file(pid, sha, path)


@router.post("/projects/{pid}/checkpoints/{sha}/restore")
async def restore(pid: str, sha: str, body: RestoreBody, c: Container = Depends(get_container)):
    safety = await c.code.checkpoints(pid).restore(sha, body.paths)
    c.bus.publish("code.checkpoint", {"project": pid})
    return {"ok": True, "undo": safety.id if safety else None}


# ---- git ---------------------------------------------------------------------------------------
@router.get("/projects/{pid}/git")
async def git_status(pid: str, c: Container = Depends(get_container)):
    return await c.code.repo(pid).status()


@router.post("/projects/{pid}/git/init")
async def git_init(pid: str, c: Container = Depends(get_container)):
    await c.code.repo(pid).init()
    return await c.code.repo(pid).status()


@router.get("/projects/{pid}/git/diff")
async def git_diff(pid: str, path: str, c: Container = Depends(get_container)):
    return await c.code.git_diff(pid, path)


@router.post("/projects/{pid}/git/commit")
async def git_commit(pid: str, body: CommitBody, c: Container = Depends(get_container)):
    gh = c.code.github_status()
    sha = await c.code.repo(pid).commit(body.message, body.paths, gh["name"] if gh["connected"] else "",
                                        f"{gh['login']}@users.noreply.github.com" if gh["connected"] else "")
    return {"sha": sha}


@router.post("/projects/{pid}/git/discard")
async def git_discard(pid: str, body: PathsBody, c: Container = Depends(get_container)):
    await c.code.checkpoint(pid, "Trước khi bỏ thay đổi chưa commit")
    await c.code.repo(pid).discard(body.paths)
    return {"ok": True}


@router.get("/projects/{pid}/git/log")
async def git_log(pid: str, c: Container = Depends(get_container)):
    return await c.code.repo(pid).log()


@router.get("/projects/{pid}/git/branches")
async def git_branches(pid: str, c: Container = Depends(get_container)):
    return await c.code.repo(pid).branches()


@router.post("/projects/{pid}/git/checkout")
async def git_checkout(pid: str, body: BranchBody, c: Container = Depends(get_container)):
    await c.code.repo(pid).checkout(body.name, body.create)
    return await c.code.repo(pid).status()


@router.post("/projects/{pid}/git/pull")
async def git_pull(pid: str, c: Container = Depends(get_container)):
    await c.code.checkpoint(pid, "Trước khi pull")
    return {"output": await c.code.repo(pid).pull()}


@router.post("/projects/{pid}/git/push")
async def git_push(pid: str, c: Container = Depends(get_container)):
    return {"output": await c.code.repo(pid).push()}


# ---- GitHub ------------------------------------------------------------------------------------
@router.get("/github")
def github_status(c: Container = Depends(get_container)):
    return c.code.github_status()


@router.put("/github")
async def github_connect(body: TokenBody, c: Container = Depends(get_container)):
    return await c.code.github_connect(body.token)


@router.delete("/github")
def github_disconnect(c: Container = Depends(get_container)):
    c.code.github_disconnect()
    return c.code.github_status()


@router.get("/github/repos")
async def github_repos(q: str = "", c: Container = Depends(get_container)):
    from agentx.code.github import GitHubError
    try:
        return await c.code.gh().repos(q)
    except GitHubError as exc:
        raise AppError(str(exc)) from exc


@router.get("/projects/{pid}/pulls")
async def pulls(pid: str, c: Container = Depends(get_container)):
    return await c.code.pulls(pid)


@router.post("/projects/{pid}/pulls")
async def create_pull(pid: str, body: PullBody, c: Container = Depends(get_container)):
    return await c.code.create_pull(pid, body.title, body.body, body.base, body.draft)


# ---- terminals ---------------------------------------------------------------------------------
class WatchBody(BaseModel):
    number: int = Field(ge=1)
    auto_fix: bool = False
    auto_merge: bool = False
    method: str = "squash"
    max_fixes: int = Field(default=3, ge=0, le=5)


class WatchPatch(BaseModel):
    auto_fix: bool | None = None
    auto_merge: bool | None = None
    method: str | None = None
    max_fixes: int | None = Field(default=None, ge=0, le=5)


@router.get("/projects/{pid}/watches")
def watches(pid: str, c: Container = Depends(get_container)):
    return c.pr_watch.of_project(pid)


@router.post("/projects/{pid}/watches")
async def add_watch(pid: str, body: WatchBody, c: Container = Depends(get_container)):
    return await c.pr_watch.add(pid, body.number, body.auto_fix, body.auto_merge, body.method, body.max_fixes)


@router.patch("/watches/{wid}")
def change_watch(wid: str, body: WatchPatch, c: Container = Depends(get_container)):
    return c.pr_watch.change(wid, **body.model_dump())


@router.post("/watches/{wid}/check")
async def check_watch(wid: str, c: Container = Depends(get_container)):
    await c.pr_watch.check(wid)
    return {"ok": True}


@router.delete("/watches/{wid}")
def remove_watch(wid: str, c: Container = Depends(get_container)):
    c.pr_watch.remove(wid)
    return {"ok": True}


class WorktreeBody(BaseModel):
    name: str = Field(default="", max_length=60)


@router.post("/projects/{pid}/worktrees")
async def add_worktree(pid: str, body: WorktreeBody, c: Container = Depends(get_container)):
    return await c.code.add_worktree(pid, body.name)


@router.get("/projects/{pid}/worktrees")
def worktrees(pid: str, c: Container = Depends(get_container)):
    return [p for p in c.code.list() if p["parent"] == pid]


@router.post("/projects/{pid}/worktree/merge")
async def merge_worktree(pid: str, c: Container = Depends(get_container)):
    return await c.code.merge_worktree(pid)


@router.delete("/projects/{pid}/worktree")
async def remove_worktree(pid: str, force: bool = False, c: Container = Depends(get_container)):
    await c.code.remove_worktree(pid, force)
    return {"ok": True}


@router.get("/projects/{pid}/terminals")
def terminals(pid: str, c: Container = Depends(get_container)):
    c.code.project(pid)
    return c.code.terminals.list(pid)


@router.post("/projects/{pid}/terminals")
async def open_terminal(pid: str, c: Container = Depends(get_container)):
    try:
        return c.code.terminals.open(pid, c.code.root(pid)).info()
    except RuntimeError as exc:
        raise AppError(str(exc)) from exc


@router.delete("/terminals/{tid}")
def close_terminal(tid: str, c: Container = Depends(get_container)):
    c.code.terminals.close(tid)
    return {"ok": True}


def _same_origin(ws: WebSocket, c: Container) -> bool:
    """Browsers do not apply CORS to WebSockets, so a page on another site could open one: check Origin."""
    origin = ws.headers.get("origin")
    if not origin:
        return True  # not a browser
    if origin in c.config.cors_origins:
        return True
    return urlparse(origin).netloc.lower() == (ws.headers.get("host") or "").lower()


@sockets.websocket("/terminals/{tid}/ws")
async def terminal_socket(ws: WebSocket, tid: str):
    c: Container = ws.app.state.container
    try:
        current_user(ws, c)  # type: ignore[arg-type]  (only reads cookies, headers and client address)
    except AppError:
        await ws.close(code=4401)
        return
    if not _same_origin(ws, c):
        await ws.close(code=4403)
        return
    term = c.code.terminals.get(tid)
    if not term:
        await ws.close(code=4404)
        return
    await ws.accept()
    q = c.code.terminals.attach(term)
    await ws.send_json({"type": "hello", **term.info()})
    if term.buffer:
        await ws.send_json({"type": "out", "data": term.buffer})
    if term.exit_code is not None:
        await ws.send_json({"type": "exit", "code": term.exit_code})

    async def outgoing():
        while True:
            msg = await q.get()
            if msg["type"] == "out":  # batch what piled up so a chatty command does not flood the socket
                parts = [msg["data"]]
                while not q.empty() and sum(map(len, parts)) < 256_000:
                    nxt = q.get_nowait()
                    if nxt["type"] != "out":
                        await ws.send_json({"type": "out", "data": "".join(parts)})
                        parts = []
                        await ws.send_json(nxt)
                        break
                    parts.append(nxt["data"])
                if parts:
                    await ws.send_json({"type": "out", "data": "".join(parts)})
            else:
                await ws.send_json(msg)

    sender = asyncio.create_task(outgoing())
    try:
        while True:
            msg = await ws.receive_json()
            if term.exit_code is not None:
                continue
            if msg.get("type") == "in" and isinstance(msg.get("data"), str):
                term.pty.write(msg["data"])
            elif msg.get("type") == "resize":
                with contextlib.suppress(Exception):
                    term.pty.resize(max(20, int(msg.get("cols", 80))), max(5, int(msg.get("rows", 24))))
    except (WebSocketDisconnect, RuntimeError):
        pass
    except NotFound:
        pass
    finally:
        sender.cancel()
        c.code.terminals.detach(term, q)
