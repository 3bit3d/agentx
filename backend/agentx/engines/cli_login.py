"""Sign-in state of the subscription CLIs (Claude Code, Codex) and a sign-in flow run from the Models page.

AgentX never reads or stores the vendor's token: it runs the official ``claude auth login`` / ``codex login``, which
open the vendor's own sign-in page in the browser and save the login where the CLI keeps it. When the page shows a
code instead of finishing by itself, the owner pastes it in AgentX and it goes to the CLI's stdin.

The check uses the same environment as the engines (``child_env``), so "signed in" here means AgentX can run it.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from typing import Any

from agentx.engines.cli import child_env, command

NO_WINDOW = 0x08000000 if subprocess.os.name == "nt" else 0
URL = re.compile(r"https://\S+")
CACHE_SECONDS = 60
LOGIN_ARGS = {"claude": ["auth", "login", "--claudeai"], "codex": ["login"]}
DONE = ("login successful", "successfully logged in")
# where each CLI keeps its login; an extra plan account is the same CLI pointed at a folder of its own
HOME_VAR = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}
BAD = ("invalid code", "wasn't accepted", "login failed", "oauth error", "error:")

_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_lock = threading.Lock()


def env_for(cli: str, home: str = "") -> dict[str, str]:
    """The environment a CLI runs with: ``home`` is the login folder of an extra plan account ("" = the usual one)."""
    env = child_env()
    if home:
        env[HOME_VAR[cli]] = home
    return env


def _run(binary: list[str], args: list[str], timeout: float = 20, home: str = "", cli: str = "") -> subprocess.CompletedProcess:
    return subprocess.run([*binary, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, env=env_for(cli, home) if cli else child_env(), stdin=subprocess.DEVNULL,
                          creationflags=NO_WINDOW)


def _check(cli: str, home: str = "") -> dict[str, Any]:
    binary = command(cli)
    if not binary:
        return {"installed": False, "logged_in": False}
    try:
        if cli == "claude":
            r = _run(binary, ["auth", "status", "--json"], home=home, cli=cli)
            data = json.loads(r.stdout[r.stdout.find("{"):] or "{}")
            if "loggedIn" not in data:
                raise ValueError(r.stdout or r.stderr)
            plan = data.get("subscriptionType") or ""
            method = str(data.get("authMethod") or "")
            return {"installed": True, "logged_in": bool(data["loggedIn"]),
                    "detail": plan if plan else ("" if method in ("", "none") else method)}
        r = _run(binary, ["login", "status"], home=home, cli=cli)
        text = (r.stdout + r.stderr).strip()
        ok = r.returncode == 0 and "not logged in" not in text.lower()
        return {"installed": True, "logged_in": ok, "detail": "ChatGPT" if ok and "chatgpt" in text.lower() else ""}
    except (subprocess.SubprocessError, OSError, ValueError):
        # an old CLI without the status command, or a slow start: not a "no", the card says it could not tell
        return {"installed": True, "logged_in": None}


def status(cli: str, fresh: bool = False, home: str = "") -> dict[str, Any]:
    key = f"{cli}|{home}"
    with _lock:
        hit = _cache.get(key)
    if hit and not fresh and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    result = _check(cli, home) if home else _check(cli)
    with _lock:
        _cache[key] = (time.time(), result)
    return result


def forget(cli: str, home: str = "") -> None:
    with _lock:
        _cache.pop(f"{cli}|{home}", None)


class Login:
    """One sign-in at a time per CLI: the process, the link it printed, and how it ended."""

    def __init__(self, cli: str, home: str = "") -> None:
        self.cli = cli
        self.home = home
        self.proc: subprocess.Popen | None = None
        self.url = ""
        self.lines: list[str] = []
        self.done = False
        self.error = ""
        self.started = 0.0

    def start(self) -> dict[str, Any]:
        binary = command(self.cli)
        if not binary:
            return {"state": "error", "error": "Máy chưa cài " + ("Claude Code" if self.cli == "claude" else "Codex")}
        self.stop()
        self.url, self.lines, self.done, self.error, self.started = "", [], False, "", time.time()
        self.proc = subprocess.Popen([*binary, *LOGIN_ARGS[self.cli]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                     bufsize=1, env=env_for(self.cli, self.home), creationflags=NO_WINDOW)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        for _ in range(75):  # up to 15 s for the link
            if self.url or self.done or self.error or self.proc.poll() is not None:
                break
            time.sleep(0.2)
        return self.state()

    def _read(self, proc: subprocess.Popen) -> None:
        assert proc.stdout
        for raw in proc.stdout:
            line = raw.replace("Paste code here if prompted >", "").strip()
            if not line:
                continue
            self.lines.append(line[:300])
            low = line.lower()
            if not self.url and (m := URL.search(line)):
                self.url = m.group(0)
            elif any(x in low for x in DONE):
                self.done = True
            elif any(x in low for x in BAD):
                self.error = line[:300]

    def code(self, code: str) -> dict[str, Any]:
        proc = self.proc
        if not proc or proc.poll() is not None or not proc.stdin:
            return {"state": "error", "error": "Phiên đăng nhập đã kết thúc. Bấm Đăng nhập để lấy link mới."}
        self.error = ""
        proc.stdin.write(code.strip() + "\n")
        proc.stdin.flush()
        for _ in range(100):  # up to 20 s
            if self.done or self.error or proc.poll() is not None:
                break
            time.sleep(0.2)
        return self.state()

    def state(self) -> dict[str, Any]:
        proc = self.proc
        if not proc:
            return {"state": "idle"}
        ended = proc.poll() is not None
        if ended and proc.returncode == 0:
            self.done = True
        if self.done:
            forget(self.cli, self.home)
            if status(self.cli, fresh=True, home=self.home).get("logged_in") is False:
                return {"state": "error", "error": "CLI báo đăng nhập xong nhưng không lưu được phiên. Thử đăng nhập lại."}
            return {"state": "ok"}
        if self.error and ended:
            return {"state": "error", "error": self.error}
        if ended:
            tail = " ".join(x for x in self.lines[-3:] if not URL.search(x))
            return {"state": "error", "error": "Phiên đăng nhập đã kết thúc." + (f" ({tail})" if tail else "")}
        if time.time() - self.started > 600:
            self.stop()
            return {"state": "error", "error": "Quá 10 phút chưa đăng nhập xong. Bấm Đăng nhập để thử lại."}
        return {"state": "waiting", "url": self.url, "error": self.error, "accepts_code": self.cli == "claude"}

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            if NO_WINDOW:  # the CLI is a .cmd shim: kill node with it, not just cmd.exe
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                               creationflags=NO_WINDOW)
            else:
                proc.kill()


LOGINS = {"claude": Login("claude"), "codex": Login("codex")}
_EXTRA_LOGINS: dict[str, Login] = {}


def login_for(cli: str, home: str = "") -> Login:
    if not home:
        return LOGINS[cli]
    if home not in _EXTRA_LOGINS:
        _EXTRA_LOGINS[home] = Login(cli, home)
    return _EXTRA_LOGINS[home]
