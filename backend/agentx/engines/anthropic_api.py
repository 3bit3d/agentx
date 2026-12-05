"""Anthropic Messages API with streaming and tool use (no SDK needed)."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from agentx.engines.base import EngineError, Event, Message, ToolSpec


def to_anthropic_messages(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "tool":
            block = {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        elif m.role == "assistant" and m.tool_calls:
            content: list[dict[str, Any]] = [{"type": "text", "text": m.content}] if m.content else []
            content += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]} for c in m.tool_calls]
            out.append({"role": "assistant", "content": content})
        elif m.role == "user" and m.images:
            out.append({"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": img.mime, "data": img.b64}}
                for img in m.images] + [{"type": "text", "text": m.content or "(ảnh)"}]})
        else:
            out.append({"role": m.role, "content": m.content or "(empty)"})
    return out


class AnthropicEngine:
    agentic = False

    def __init__(self, model: str, api_key: str, base_url: str = "https://api.anthropic.com",
                 max_tokens: int = 8192, provider: str = "anthropic-api", effort: str = "") -> None:
        self.provider = provider
        self.effort = effort
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.max_tokens = max_tokens

    async def step(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> AsyncIterator[Event]:
        body: dict[str, Any] = {"model": self.model, "max_tokens": self.max_tokens, "stream": True,
                                "system": system, "messages": to_anthropic_messages(messages)}
        if tools:
            body["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools]
        if self.effort:
            body["output_config"] = {"effort": self.effort}
            if self.effort in ("high", "xhigh", "max"):  # deeper thinking needs room before the answer
                body["max_tokens"] = max(self.max_tokens, 32000)
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        blocks: dict[int, dict[str, Any]] = {}
        usage = {"input_tokens": 0, "output_tokens": 0}
        async with httpx.AsyncClient(timeout=300) as client:
            async with client.stream("POST", f"{self.base_url}/v1/messages", json=body, headers=headers) as r:
                if r.status_code >= 400:
                    detail = (await r.aread()).decode(errors="replace")[:500]
                    raise EngineError(f"Anthropic HTTP {r.status_code}: {detail}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        ev = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    t = ev.get("type")
                    if t == "message_start":
                        usage["input_tokens"] = ev["message"].get("usage", {}).get("input_tokens", 0)
                    elif t == "content_block_start":
                        cb = ev["content_block"]
                        if cb["type"] == "tool_use":
                            blocks[ev["index"]] = {"id": cb["id"], "name": cb["name"], "json": ""}
                    elif t == "content_block_delta":
                        d = ev["delta"]
                        if d["type"] == "text_delta":
                            yield {"type": "text", "text": d["text"]}
                        elif d["type"] == "input_json_delta" and ev["index"] in blocks:
                            blocks[ev["index"]]["json"] += d.get("partial_json", "")
                    elif t == "message_delta":
                        usage["output_tokens"] = ev.get("usage", {}).get("output_tokens", 0)
                    elif t == "error":
                        raise EngineError(ev.get("error", {}).get("message", "Anthropic error"))
        yield {"type": "usage", **usage}
        for _, b in sorted(blocks.items()):
            try:
                args = json.loads(b["json"] or "{}")
            except json.JSONDecodeError:
                args = {}
            yield {"type": "tool_call", "id": b["id"], "name": b["name"], "args": args}
