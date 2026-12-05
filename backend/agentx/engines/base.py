"""The engine contract.

There are two kinds of engine:

- **Step engines** (API providers) produce ONE model step at a time: text deltas, then the
  tool calls the model wants. The tool loop lives in ``services.chat`` so permissions, audit
  and limits are enforced in one place, whatever the vendor.
- **Agentic engines** (subscription CLIs such as Claude Code or Codex) run their own loop.
  They reach AgentX tools through the MCP hub, and report what they did as events.

Both yield the same event dicts, which are also what the browser receives:
``{"type": "text", "text"}``, ``{"type": "tool_call", "id", "name", "args"}``,
``{"type": "tool_result", "id", "name", "result", "ok"}``, ``{"type": "usage", ...}``,
``{"type": "error", "message"}``, ``{"type": "final", "text"}``.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Event = dict[str, Any]


@dataclass
class Message:
    role: Literal["user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # [{"id","name","args"}]
    tool_call_id: str = ""
    name: str = ""
    images: list[Any] = field(default_factory=list)  # services.vision.Image, newest user message only


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class AgenticRequest:
    prompt: str
    system: str
    cwd: str
    mcp_url: str = ""
    mcp_token: str = ""
    resume_id: str = ""
    images: list[str] = field(default_factory=list)  # absolute paths of attached images
    # customer-facing turns: no built-in tools, no user settings or memory files, an empty working folder
    isolated: bool = False
    # Plan mode on a coding project: look and propose, change nothing
    read_only: bool = False


class EngineError(Exception):
    pass


class StepEngine(Protocol):
    provider: str
    model: str
    agentic: Literal[False]

    def step(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> AsyncIterator[Event]: ...


class AgenticEngine(Protocol):
    provider: str
    model: str
    agentic: Literal[True]

    def run(self, req: AgenticRequest) -> AsyncIterator[Event]: ...
