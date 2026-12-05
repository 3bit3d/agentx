"""Running git without prompts, hooks or the owner's global settings getting in the way."""
from __future__ import annotations

import asyncio
import os
import shutil
from dataclasses import dataclass


class GitError(Exception):
    pass


@dataclass
class GitResult:
    code: int
    out: str
    err: str


def git_binary() -> str:
    path = shutil.which("git")
    if not path:
        raise GitError("Chưa cài git. Tải ở https://git-scm.com rồi mở lại AgentX.")
    return path


def _env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS": "", "GCM_INTERACTIVE": "never",
           "LC_ALL": "C.UTF-8", "GIT_OPTIONAL_LOCKS": "0"}
    env.update(extra or {})
    return env


async def git(*args: str, cwd: str | None = None, git_dir: str | None = None, work_tree: str | None = None,
              check: bool = True, timeout: float = 120, env: dict[str, str] | None = None,
              stdin: bytes | None = None) -> GitResult:
    cmd = [git_binary()]
    if git_dir:
        cmd += ["--git-dir", git_dir]
    if work_tree:
        cmd += ["--work-tree", work_tree]
    cmd += ["-c", "core.quotepath=false", "-c", "core.longpaths=true", "-c", "color.ui=false", *args]
    proc = await asyncio.create_subprocess_exec(*cmd, cwd=cwd, env=_env(env), stdin=asyncio.subprocess.PIPE if stdin else None,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin), timeout)
    except asyncio.TimeoutError as exc:
        proc.kill()
        raise GitError(f"git {args[0]} quá {int(timeout)} giây, đã dừng") from exc
    res = GitResult(proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))
    if check and res.code:
        raise GitError((res.err or res.out).strip()[-600:] or f"git {args[0]} lỗi {res.code}")
    return res
