"""Tool registry with code-enforced permissions.

Every tool has a ``level``: ``read`` (looks only), ``write`` (changes the brain or AgentX
state) or ``danger`` (shell, sending outside). Every run has a ``mode``:

- ``suggest``: read tools only,
- ``auto``: read + write (default for chat and background work),
- ``full``: everything.

An MCP connection adds its own ``perm`` (readonly / safe / full); the stricter of the two
wins. The prompt cannot widen any of this.
"""
from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from agentx.engines.base import ToolSpec

LEVELS = {"read": 0, "write": 1, "danger": 2}
MODE_CAP = {"suggest": 0, "auto": 1, "full": 2}
PERM_CAP = {"readonly": 0, "safe": 1, "full": 2}


@dataclass
class ToolContext:
    brain: str
    actor: str  # "chat:<session>", "task:<id>", "schedule:<id>", "mcp-hub"…
    mode: str = "auto"
    extra: dict[str, Any] = field(default_factory=dict)


Handler = Callable[[ToolContext, dict[str, Any]], Awaitable[Any]]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    level: str
    handler: Handler
    group: str = "core"
    perm_cap: int = 2  # from the connection, 2 = no extra limit
    summary: str = ""  # Vietnamese text for the owner's UI; ``description`` stays the model-facing text

    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, self.parameters)


def allowed(tool: Tool, mode: str) -> bool:
    return LEVELS[tool.level] <= min(MODE_CAP.get(mode, 1), tool.perm_cap)


def schema(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or list(props)}


class ToolRegistry:
    def __init__(self, audit=None) -> None:
        self._static: dict[str, Tool] = {}
        self._providers: list[Callable[[], list[Tool]]] = []
        self.audit = audit
        self.disabled: Callable[[], set[str]] = lambda: set()

    def register(self, tool: Tool) -> None:
        self._static[tool.name] = tool

    def add_provider(self, fn: Callable[[], list[Tool]]) -> None:
        """Dynamic tools (MCP connections) are listed fresh on every call."""
        self._providers.append(fn)

    def all(self) -> list[Tool]:
        tools = dict(self._static)
        for fn in self._providers:
            for t in fn():
                tools[t.name] = t
        return list(tools.values())

    def available(self, mode: str) -> list[Tool]:
        off = self.disabled()
        return [t for t in self.all() if t.name not in off and allowed(t, mode)]

    def get(self, name: str) -> Tool | None:
        return next((t for t in self.all() if t.name == name), None)

    async def call(self, ctx: ToolContext, name: str, args: dict[str, Any]) -> tuple[bool, str]:
        tool = self.get(name)
        if tool is None or tool.name in self.disabled():
            return False, f"Unknown or disabled tool: {name}"
        if not allowed(tool, ctx.mode):
            return False, (f"Permission denied: `{name}` needs level '{tool.level}' but this run is in "
                           f"'{ctx.mode}' mode. Ask the owner to allow it.")
        started = time.time()
        try:
            result = await tool.handler(ctx, args or {})
            ok = True
        except Exception as exc:  # a tool failure is reported to the model, not raised
            result, ok = f"Error: {exc}", False
        if self.audit:
            self.audit.log(ctx.actor, name, {**(args or {}), "_ms": int((time.time() - started) * 1000)}, ok)
        if not isinstance(result, str):
            result = json.dumps(result, ensure_ascii=False, default=str, indent=1)
        if len(result) > 20000:
            result = result[:20000] + "\n…(truncated)"
        return ok, result
