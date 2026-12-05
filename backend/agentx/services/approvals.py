"""Permission prompts for CLI engines.

Claude Code run with ``-p`` has nobody to ask before running a command, so anything outside its allow list is simply
refused. AgentX gives it a permission-prompt tool on the MCP hub instead: the request lands here and is decided by
the run's mode.

- Toàn quyền (full): allowed.
- Chỉ đọc (suggest): refused.
- Tự động (auto): allowed when the owner turned on "approve everything", or when the owner said "always" for it before, otherwise a card asks the owner on screen and
  the run waits for the answer (refused after ``WAIT`` seconds with nobody answering).
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import TYPE_CHECKING, Any

from agentx.core.security import new_token

if TYPE_CHECKING:
    from agentx.container import Container

WAIT = 300
SETTING = "permissions.always"
AUTO = "permissions.auto_approve"  # the owner chose to approve everything in Tự động mode
SHELLS = {"Bash", "PowerShell"}


def rule_key(tool: str, args: dict[str, Any]) -> str:
    """What "always allow" covers: a shell command by its program (``Bash:node``), anything else by tool name."""
    if tool in SHELLS:
        words = str(args.get("command", "")).strip().split()
        prog = words[0].strip("\"'").replace("\\", "/").rsplit("/", 1)[-1].lower() if words else ""
        return f"{tool}:{prog.removesuffix('.exe')}"
    return tool


def summary(tool: str, args: dict[str, Any]) -> str:
    for key in ("command", "file_path", "url", "path", "pattern"):
        if args.get(key):
            return str(args[key])[:1500]
    return json.dumps(args, ensure_ascii=False)[:1500]


class Approvals:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self._pending: dict[str, dict[str, Any]] = {}

    def always(self) -> list[str]:
        return list(self.c.settings.get(SETTING) or [])

    def forget(self, key: str) -> list[str]:
        rules = [r for r in self.always() if r != key]
        self.c.settings.set(SETTING, rules)
        return rules

    def pending(self) -> list[dict[str, Any]]:
        return [{k: v for k, v in p.items() if k != "future"} for p in self._pending.values()]

    async def decide(self, scope: dict[str, Any], tool: str, args: dict[str, Any]) -> dict[str, Any]:
        allow = {"behavior": "allow", "updatedInput": args}
        mode = scope.get("mode", "auto")
        if mode == "full":
            return allow
        if mode == "suggest":
            return {"behavior": "deny", "message": "Đang ở chế độ Chỉ đọc nên không được chạy việc này. Nói chủ "
                                                   "chuyển sang Tự động hoặc Toàn quyền nếu cần."}
        key = rule_key(tool, args)
        if self.c.settings.get(AUTO) or key in self.always():
            return allow
        aid = new_token(8)
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[aid] = {"id": aid, "tool": tool, "key": key, "summary": summary(tool, args),
                              "brain": scope.get("brain", ""), "at": time.time(), "future": fut}
        self.c.bus.publish("approvals.changed", {"id": aid, "tool": tool})
        try:
            answer = await asyncio.wait_for(asyncio.shield(fut), timeout=WAIT)
        except asyncio.TimeoutError:
            return {"behavior": "deny", "message": f"Không ai duyệt trong {WAIT // 60} phút nên chưa chạy. Báo chủ "
                                                   "rằng việc này đang chờ duyệt, đừng nhờ chủ tự chạy lệnh."}
        finally:
            self._pending.pop(aid, None)
            self.c.bus.publish("approvals.changed", {"id": aid})
        if not answer.get("allow"):
            return {"behavior": "deny", "message": "Chủ đã từ chối việc này. Đừng thử lại cách khác để làm đúng việc "
                                                   "đó; hỏi chủ muốn làm gì tiếp."}
        if answer.get("always") and key not in self.always():
            self.c.settings.set(SETTING, [*self.always(), key])
        return allow

    def answer(self, aid: str, allow: bool, always: bool = False) -> bool:
        p = self._pending.get(aid)
        if not p or p["future"].done():
            return False
        p["future"].set_result({"allow": allow, "always": always})
        return True
