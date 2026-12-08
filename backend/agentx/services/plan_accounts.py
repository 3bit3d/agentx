"""More than one plan account per CLI: when one hits its limit, the turn runs again on the next.

The usual login of Claude Code / Codex is the main account. Each extra account is the same CLI pointed at a
login folder of its own (``CLAUDE_CONFIG_DIR`` / ``CODEX_HOME`` under ``data/plan-accounts``), signed in with the
CLI's own login on the Models page. AgentX never reads the tokens inside.

An account that hit its limit rests until the reset time the error gave (or 30 minutes) and is skipped meanwhile.
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentx.brain.knowledge import slugify
from agentx.core.errors import AppError, NotFound
from agentx.engines import cli_login

if TYPE_CHECKING:
    from agentx.container import Container

ACCOUNTS = "plan.accounts"     # {"claude": [{"id", "name"}], "codex": [...]}
RESTING = "plan.resting"       # {"claude:<id>": until}
CLIS = {"claude-cli": "claude", "codex-cli": "codex"}
MAIN = "main"
MAX_EXTRA = 5
TAG = "::"  # a resumable CLI session remembers its account: "<account>::<session id>"


def split_resume(resume_id: str) -> tuple[str, str]:
    if TAG in resume_id:
        acc, sid = resume_id.split(TAG, 1)
        return acc, sid
    return MAIN, resume_id


def tag_resume(account: str, session_id: str) -> str:
    return session_id if account == MAIN or not session_id else f"{account}{TAG}{session_id}"


class PlanAccounts:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self.root: Path = c.config.data_dir / "plan-accounts"

    def _cli(self, provider: str) -> str:
        cli = CLIS.get(provider) or (provider if provider in CLIS.values() else "")
        if not cli:
            raise NotFound("Nhà cung cấp này không dùng tài khoản gói")
        return cli

    def home(self, cli: str, account: str) -> str:
        return "" if account == MAIN else str(self.root / cli / account)

    def accounts(self, provider: str) -> list[dict[str, Any]]:
        cli = self._cli(provider)
        extra = (self.c.settings.get(ACCOUNTS) or {}).get(cli) or []
        resting = self.c.settings.get(RESTING) or {}
        now = time.time()
        out = []
        for a in [{"id": MAIN, "name": "Tài khoản chính"}, *extra]:
            until = float(resting.get(f"{cli}:{a['id']}") or 0)
            out.append({**a, "home": self.home(cli, a["id"]), "resting_until": until if until > now else 0})
        return out

    def with_status(self, provider: str) -> list[dict[str, Any]]:
        cli = self._cli(provider)
        return [{**a, **cli_login.status(cli, home=a["home"])} for a in self.accounts(provider)]

    def add(self, provider: str, name: str) -> dict[str, Any]:
        cli = self._cli(provider)
        conf = dict(self.c.settings.get(ACCOUNTS) or {})
        extra = list(conf.get(cli) or [])
        if len(extra) >= MAX_EXTRA:
            raise AppError(f"Tối đa {MAX_EXTRA} tài khoản phụ")
        base = slugify(name)[:20].strip("-") or "tk"
        used = {a["id"] for a in extra} | {MAIN}
        aid, n = base, 2
        while aid in used:
            aid, n = f"{base}-{n}", n + 1
        acc = {"id": aid, "name": name.strip()[:40] or aid}
        Path(self.home(cli, aid)).mkdir(parents=True, exist_ok=True)
        conf[cli] = [*extra, acc]
        self.c.settings.set(ACCOUNTS, conf)
        return acc

    def remove(self, provider: str, account: str) -> None:
        cli = self._cli(provider)
        if account == MAIN:
            raise AppError("Không gỡ được tài khoản chính. Đăng xuất bằng CLI nếu cần.")
        conf = dict(self.c.settings.get(ACCOUNTS) or {})
        extra = [a for a in conf.get(cli) or [] if a["id"] != account]
        if len(extra) == len(conf.get(cli) or []):
            raise NotFound("Không tìm thấy tài khoản")
        conf[cli] = extra
        self.c.settings.set(ACCOUNTS, conf)
        home = Path(self.home(cli, account))
        if home.is_dir() and self.root in home.resolve().parents:
            shutil.rmtree(home, ignore_errors=True)  # only the login folder AgentX made for this account

    def rest(self, provider: str, account: str, until: float) -> None:
        cli = self._cli(provider)
        resting = {k: v for k, v in (self.c.settings.get(RESTING) or {}).items() if float(v) > time.time()}
        resting[f"{cli}:{account}"] = until
        self.c.settings.set(RESTING, resting)

    def order(self, provider: str, prefer: str = MAIN) -> list[dict[str, Any]]:
        """Accounts to try, in order: the preferred one first, resting ones left out (all resting: the one that
        wakes first, so the error the owner sees is a real one)."""
        if provider not in CLIS:
            return []
        accs = self.accounts(provider)
        awake = [a for a in accs if not a["resting_until"]]
        awake.sort(key=lambda a: a["id"] != prefer)
        return awake or [min(accs, key=lambda a: a["resting_until"])]

    def env(self, provider: str, account: str) -> dict[str, str]:
        cli = self._cli(provider)
        home = self.home(cli, account)
        return {cli_login.HOME_VAR[cli]: home} if home else {}
