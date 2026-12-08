"""Subscription CLI engines: Claude Code and Codex run their own agent loop.

AgentX never reads the vendor's login token. It runs the official binary, hands it the AgentX
tools as one MCP server (``agentx``) and translates the binary's JSON stream into events.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from agentx.engines.base import AgenticRequest, EngineError, Event


def find_binary(name: str) -> str | None:
    return shutil.which(name) or shutil.which(f"{name}.cmd") or shutil.which(f"{name}.exe")


_SHIM_TARGET = re.compile(r'"%dp0%\\([^"%]+)"')


def command(name: str) -> list[str] | None:
    """How to start a CLI. npm installs a .cmd shim on Windows, and cmd.exe cuts the command line at the first
    line break: a multi-line system prompt would silently drop every flag after it (--mcp-config, --model…).
    So the shim is read and the real program (claude.exe, or node + codex.js) is started directly."""
    path = find_binary(name)
    if not path:
        return None
    if os.name != "nt" or not path.lower().endswith((".cmd", ".bat")):
        return [path]
    try:
        found = _SHIM_TARGET.findall(Path(path).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        found = []
    target = Path(path).parent / found[-1] if found else None
    if not target or not target.exists():
        return [path]
    if target.suffix.lower() in (".js", ".cjs", ".mjs"):
        node = Path(path).parent / "node.exe"
        node_path = str(node) if node.exists() else shutil.which("node")
        return [node_path, str(target)] if node_path else [path]
    return [str(target)]


_INHERITED = {"CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_AGENT_SDK_VERSION", "CLAUDE_AGENT_SDK_MCP_NO_PREFIX",
              "CLAUDE_PREVIEW_CLASSIFIER_FLOOR", "ANTHROPIC_BASE_URL"}
LOGIN_HINT = {
    "claude": "Claude Code chưa đăng nhập. Vào Mô hình AI › thẻ Claude Code › Đăng nhập (dùng gói Claude Pro/Max), rồi thử lại.",
    "codex": "Codex chưa đăng nhập. Vào Mô hình AI › thẻ ChatGPT (Codex) › Đăng nhập (dùng gói ChatGPT), rồi thử lại.",
}


def _friendly(cli: str, message: str) -> str:
    low = message.lower()
    if "not logged in" in low or "/login" in low or "codex login" in low or "unauthorized" in low or "401" in low:
        return LOGIN_HINT[cli]
    return message


def _codex_error(raw: str) -> str:
    """Codex wraps API errors as JSON text inside the message; pull out the human sentence."""
    try:
        data = json.loads(raw)
        return str((data.get("error") or {}).get("message") or raw)
    except (ValueError, AttributeError):
        return raw


def child_env() -> dict[str, str]:
    """Drop variables a parent Claude Code session leaves behind, so the child CLI uses its own login
    instead of refusing to run nested or talking to the parent's proxy."""
    env = {k: v for k, v in os.environ.items() if k not in _INHERITED and not k.startswith("CLAUDE_CODE_")}
    env["NO_COLOR"] = "1"
    return env


async def _spawn(args: list[str], cwd: str, stdin: str | None = None,
                 extra_env: dict[str, str] | None = None) -> asyncio.subprocess.Process:
    env = child_env()
    env.update(extra_env or {})
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return await asyncio.create_subprocess_exec(
        *args, cwd=cwd, env=env, limit=16 * 1024 * 1024,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **kwargs,
    )


class ClaudeCodeEngine:
    agentic = True
    provider = "claude-cli"

    def __init__(self, model: str, permission_mode: str = "acceptEdits", effort: str = "") -> None:
        self.model = model
        self.permission_mode = permission_mode
        self.effort = effort
        self.env: dict[str, str] = {}  # CLAUDE_CONFIG_DIR of an extra plan account

    async def run(self, req: AgenticRequest) -> AsyncIterator[Event]:
        binary = command("claude")
        if not binary:
            raise EngineError("Chưa cài Claude Code CLI (npm i -g @anthropic-ai/claude-code)")
        args = [*binary, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                "--permission-mode", "plan" if req.read_only else self.permission_mode, "--append-system-prompt", req.system]
        if self.model:
            args += ["--model", self.model]
        if self.effort:
            args += ["--effort", self.effort]
        if req.resume_id:
            args += ["--resume", req.resume_id]
        if req.isolated:
            # a stranger is talking: no file, shell or web tools, no MCP servers, and none of the owner's own
            # settings or CLAUDE.md memory (only the empty working folder's project settings, which do not exist)
            args += ["--tools", "", "--strict-mcp-config", "--setting-sources", "project"]
        cfg_path = None
        if req.mcp_url:
            cfg = {"mcpServers": {"agentx": {"type": "http", "url": req.mcp_url,
                                             "headers": {"Authorization": f"Bearer {req.mcp_token}"}}}}
            fd, cfg_path = tempfile.mkstemp(suffix=".json", prefix="agentx-mcp-")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            args += ["--mcp-config", cfg_path, "--allowedTools", "mcp__agentx"]
            if not req.read_only:
                # nobody can answer a prompt in -p mode: AgentX asks the owner instead (services/approvals.py)
                args += ["--permission-prompt-tool", "mcp__agentx__approve"]
        prompt = req.prompt
        if req.images:
            prompt += "\n\nẢnh đính kèm (mở bằng công cụ Read để xem): " + ", ".join(req.images)
        # an approval can wait minutes for the owner; keep the MCP call open that long
        proc = await _spawn(args, req.cwd, stdin=prompt, extra_env={"MCP_TOOL_TIMEOUT": "900000", **self.env})
        assert proc.stdin and proc.stdout and proc.stderr
        proc.stdin.write(prompt.encode("utf-8"))
        await proc.stdin.drain()
        proc.stdin.close()
        streamed = False
        final_text = ""
        try:
            async for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                t = ev.get("type")
                if t == "system" and ev.get("subtype") == "init":
                    yield {"type": "session", "engine_session_id": ev.get("session_id", "")}
                elif t == "rate_limit_event":
                    yield {"type": "plan_limits", "event": ev}
                elif t == "stream_event":
                    inner = ev.get("event", {})
                    if inner.get("type") == "content_block_delta" and inner["delta"].get("type") == "text_delta":
                        streamed = True
                        yield {"type": "text", "text": inner["delta"]["text"]}
                elif t == "assistant":
                    for block in ev.get("message", {}).get("content", []):
                        if block.get("type") == "tool_use":
                            yield {"type": "tool_call", "id": block["id"], "name": block["name"],
                                   "args": block.get("input", {})}
                        elif block.get("type") == "text" and not streamed:
                            yield {"type": "text", "text": block["text"]}
                    streamed = False
                elif t == "user":
                    for block in ev.get("message", {}).get("content", []) if isinstance(ev.get("message", {}).get("content"), list) else []:
                        if block.get("type") == "tool_result":
                            content = block.get("content")
                            if isinstance(content, list):
                                content = "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
                            yield {"type": "tool_result", "id": block.get("tool_use_id", ""), "name": "",
                                   "result": str(content)[:4000], "ok": not block.get("is_error")}
                elif t == "result":
                    final_text = ev.get("result", "") or ""
                    u = ev.get("usage") or {}
                    yield {"type": "usage",
                           "input_tokens": (u.get("input_tokens", 0) or 0) + (u.get("cache_read_input_tokens", 0) or 0)
                           + (u.get("cache_creation_input_tokens", 0) or 0),
                           "output_tokens": u.get("output_tokens", 0) or 0,
                           "cost_usd": ev.get("total_cost_usd", 0) or 0}
                    if ev.get("is_error"):
                        raise EngineError(_friendly("claude", final_text or "Claude Code reported an error"))
            await proc.wait()
            if proc.returncode not in (0, None) and not final_text:
                err = (await proc.stderr.read()).decode(errors="replace")[-800:]
                raise EngineError(_friendly("claude", f"Claude Code exited with {proc.returncode}: {err.strip()}"))
        finally:
            if proc.returncode is None:
                proc.kill()
            if cfg_path:
                try:
                    os.unlink(cfg_path)
                except OSError:
                    pass


# A stranger is talking: read-only sandbox in an empty folder, none of the owner's config, rules, plugins, skills or
# memories, and every tool that can run code or reach outside switched off. Checked against Codex 0.163: with these
# flags an attempt to read a file fails closed ("code-mode host is disabled").
ISOLATED_CODEX = ["-s", "read-only", "--ephemeral", "--ignore-user-config", "--ignore-rules", "-c", 'web_search="disabled"',
                  *[x for f in ("shell_tool", "code_mode_host", "apps", "browser_use", "browser_use_external", "computer_use",
                                "tool_suggest", "plugins", "remote_plugin", "skill_search", "skill_mcp_dependency_install",
                                "multi_agent", "goals", "hooks", "image_generation", "memories") for x in ("--disable", f)]]


class CodexEngine:
    agentic = True
    provider = "codex-cli"

    def __init__(self, model: str, effort: str = "") -> None:
        self.model = model
        self.effort = effort
        self.env: dict[str, str] = {}  # CODEX_HOME of an extra plan account

    async def run(self, req: AgenticRequest) -> AsyncIterator[Event]:
        binary = command("codex")
        if not binary:
            raise EngineError("Chưa cài Codex CLI (npm i -g @openai/codex)")
        # --full-auto was removed in Codex 0.16x; the sandbox flag is the stable way to allow edits in cwd.
        args = [*binary, "exec", "--json", "--skip-git-repo-check", "-s", "read-only" if req.read_only else "workspace-write"]
        if req.isolated:
            args = [*binary, "exec", "--json", "--skip-git-repo-check", *ISOLATED_CODEX]
        if self.model and self.model != "default":
            args += ["-m", self.model]
        if self.effort:
            args += ["-c", f'model_reasoning_effort="{self.effort}"']
        for path in req.images:
            args += ["--image", path]
        extra_env: dict[str, str] = dict(self.env)
        if req.mcp_url:
            # AgentX tools reach Codex through the hub; the token travels in an env var, not on the command line.
            args += ["-c", f'mcp_servers.agentx.url="{req.mcp_url}"',
                     "-c", 'mcp_servers.agentx.bearer_token_env_var="AGENTX_HUB_TOKEN"',
                     # exec mode has nobody to click "approve"; AgentX already enforces its own permission levels
                     "-c", 'mcp_servers.agentx.default_tools_approval_mode="approve"']
            extra_env["AGENTX_HUB_TOKEN"] = req.mcp_token
        prompt = f"{req.system}\n\n# Request\n{req.prompt}"
        proc = await _spawn(args + ["-"], req.cwd, stdin=prompt, extra_env=extra_env)
        assert proc.stdin and proc.stdout and proc.stderr
        proc.stdin.write(prompt.encode("utf-8"))
        await proc.stdin.drain()
        proc.stdin.close()
        got_text = False
        last_text = ""
        failure = ""
        try:
            async for raw in proc.stdout:
                try:
                    ev = json.loads(raw.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                item = ev.get("item") or {}
                kind = item.get("type") or item.get("item_type")
                if ev.get("type") == "item.completed" and kind in ("agent_message", "assistant_message") and req.isolated:
                    last_text = item.get("text", "")  # a customer gets the final answer, not "I'll check…"
                    got_text = True
                elif ev.get("type") == "item.completed" and kind in ("agent_message", "assistant_message"):
                    yield {"type": "text", "text": ("\n\n" if got_text else "") + item.get("text", "")}
                    got_text = True
                elif ev.get("type") == "item.started" and kind == "command_execution":
                    yield {"type": "tool_call", "id": item.get("id", ""), "name": "shell",
                           "args": {"command": item.get("command", "")}}
                elif ev.get("type") == "item.completed" and kind == "command_execution":
                    yield {"type": "tool_result", "id": item.get("id", ""), "name": "shell",
                           "result": str(item.get("aggregated_output", ""))[:4000], "ok": item.get("exit_code") == 0}
                elif ev.get("type") == "item.started" and kind == "mcp_tool_call":
                    yield {"type": "tool_call", "id": item.get("id", ""), "name": item.get("tool", "mcp"),
                           "args": item.get("arguments") or {}}
                elif ev.get("type") == "item.completed" and kind == "mcp_tool_call":
                    res = item.get("result") or {}
                    text = " ".join(c.get("text", "") for c in (res.get("content") or []) if isinstance(c, dict))
                    err = item.get("error")
                    yield {"type": "tool_result", "id": item.get("id", ""), "name": item.get("tool", "mcp"),
                           "result": (text or str(err or res))[:4000], "ok": not err and item.get("status") != "failed"}
                elif ev.get("type") in ("error", "turn.failed"):
                    failure = (ev.get("error") or {}).get("message") or ev.get("message") or failure
                elif ev.get("type") == "turn.completed":
                    u = ev.get("usage") or {}
                    yield {"type": "usage", "input_tokens": u.get("input_tokens", 0),
                           "output_tokens": u.get("output_tokens", 0)}
            await proc.wait()
            if last_text:
                yield {"type": "text", "text": last_text}
            if proc.returncode and not got_text:
                err = (await proc.stderr.read()).decode(errors="replace")[-800:]
                raise EngineError(_friendly("codex", _codex_error(failure) or f"Codex exited with {proc.returncode}: {err.strip()}"))
        finally:
            if proc.returncode is None:
                proc.kill()
