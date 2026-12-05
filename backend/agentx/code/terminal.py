"""Interactive terminals for projects: a real pseudo-terminal (ConPTY on Windows), so prompts, colours, Tab
completion, git log paging and editors like vim work.

A terminal outlives the browser tab: it keeps running for a while after the page closes and replays its recent
output when the page comes back. The shell does not inherit AgentX's own secrets (keys, tokens) from its environment.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

REPLAY = 200_000          # characters of output kept for a page that reconnects
IDLE_CLOSE = 30 * 60      # a terminal nobody looks at is closed after this many seconds
MAX_TERMINALS = 8
SECRET_ENV = re.compile(r"(^AGENTX_)|KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL", re.IGNORECASE)


def clean_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
    env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor"})
    env.pop("VIRTUAL_ENV", None)  # AgentX's own venv is not the project's
    return env


def default_shell() -> list[str]:
    if sys.platform == "win32":
        for name in ("pwsh.exe", "powershell.exe"):
            p = shutil.which(name)
            if p:
                return [p, "-NoLogo"]
        return [os.environ.get("COMSPEC", "cmd.exe")]
    return [os.environ.get("SHELL") or "/bin/bash", "-l"]


class _Pty:
    """The same small surface over pywinpty (Windows) and the standard pty module (elsewhere)."""

    def __init__(self, argv: list[str], cwd: str, env: dict[str, str], cols: int, rows: int) -> None:
        if sys.platform == "win32":
            from winpty import PtyProcess
            self.proc = PtyProcess.spawn(argv, cwd=cwd, env=env, dimensions=(rows, cols))
            self.win = True
        else:
            import fcntl
            import pty
            import struct
            import subprocess
            import termios
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            self.proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=slave, stdout=slave, stderr=slave,
                                         start_new_session=True, close_fds=True)
            os.close(slave)
            self.fd, self.win = master, False

    def read(self) -> str:
        if self.win:
            return self.proc.read(65536)
        data = os.read(self.fd, 65536)
        if not data:
            raise EOFError
        return data.decode("utf-8", "replace")

    def write(self, data: str) -> None:
        if self.win:
            self.proc.write(data)
        else:
            os.write(self.fd, data.encode("utf-8"))

    def resize(self, cols: int, rows: int) -> None:
        if self.win:
            self.proc.setwinsize(rows, cols)
        else:
            import fcntl
            import struct
            import termios
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def alive(self) -> bool:
        return self.proc.isalive() if self.win else self.proc.poll() is None

    def exit_code(self) -> int | None:
        if self.win:
            return self.proc.exitstatus
        return self.proc.poll()

    def kill(self) -> None:
        try:
            if self.win:
                self.proc.terminate(force=True)
            else:
                self.proc.kill()
                os.close(self.fd)
        except Exception:
            pass


@dataclass
class Term:
    id: str
    project_id: str
    title: str
    cwd: str
    pty: _Pty
    created_at: float = field(default_factory=time.time)
    buffer: str = ""
    exit_code: int | None = None
    listeners: set[asyncio.Queue] = field(default_factory=set)
    last_seen: float = field(default_factory=time.time)

    def info(self) -> dict:
        return {"id": self.id, "project_id": self.project_id, "title": self.title, "cwd": self.cwd,
                "created_at": self.created_at, "alive": self.exit_code is None}


class Terminals:
    def __init__(self) -> None:
        self.terms: dict[str, Term] = {}
        self.loop: asyncio.AbstractEventLoop | None = None

    def list(self, project_id: str | None = None) -> list[dict]:
        self._reap()
        return [t.info() for t in self.terms.values() if project_id is None or t.project_id == project_id]

    def open(self, project_id: str, cwd: Path, cols: int = 100, rows: int = 30, title: str = "") -> Term:
        self._reap()
        if len(self.terms) >= MAX_TERMINALS:
            raise RuntimeError(f"Đã mở tối đa {MAX_TERMINALS} terminal. Đóng bớt rồi mở lại.")
        self.loop = asyncio.get_running_loop()
        n = sum(1 for t in self.terms.values() if t.project_id == project_id) + 1
        pty = _Pty(default_shell(), str(cwd), clean_env(), max(20, cols), max(5, rows))
        term = Term(uuid.uuid4().hex[:10], project_id, title or f"Terminal {n}", str(cwd), pty)
        self.terms[term.id] = term
        threading.Thread(target=self._pump, args=(term,), daemon=True, name=f"pty-{term.id}").start()
        return term

    def _pump(self, term: Term) -> None:
        """Blocking reads on a thread; output is handed to the event loop."""
        while True:
            try:
                data = term.pty.read()
            except Exception:
                break
            if data:
                assert self.loop
                self.loop.call_soon_threadsafe(self._emit, term, {"type": "out", "data": data})
            elif not term.pty.alive():
                break
        time.sleep(0.05)
        code = term.pty.exit_code()
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self._exited, term, code if code is not None else 0)

    def _emit(self, term: Term, msg: dict) -> None:
        if msg["type"] == "out":
            term.buffer = (term.buffer + msg["data"])[-REPLAY:]
        for q in list(term.listeners):
            q.put_nowait(msg)

    def _exited(self, term: Term, code: int) -> None:
        term.exit_code = code
        self._emit(term, {"type": "exit", "code": code})

    def get(self, tid: str) -> Term | None:
        return self.terms.get(tid)

    def attach(self, term: Term) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        term.listeners.add(q)
        term.last_seen = time.time()
        return q

    def detach(self, term: Term, q: asyncio.Queue) -> None:
        term.listeners.discard(q)
        term.last_seen = time.time()

    def close(self, tid: str) -> None:
        term = self.terms.pop(tid, None)
        if term:
            term.pty.kill()

    def close_project(self, project_id: str) -> None:
        for t in [t for t in self.terms.values() if t.project_id == project_id]:
            self.close(t.id)

    def _reap(self) -> None:
        now = time.time()
        for t in list(self.terms.values()):
            idle = not t.listeners and now - t.last_seen > IDLE_CLOSE
            if idle or (t.exit_code is not None and not t.listeners and now - t.last_seen > 60):
                self.close(t.id)

    def shutdown(self) -> None:
        for tid in list(self.terms):
            self.close(tid)
