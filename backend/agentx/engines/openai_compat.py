"""OpenAI-compatible chat completions with streaming tool calls.

Covers OpenAI, OpenRouter, Groq, DeepSeek, Google Gemini (OpenAI endpoint), Ollama and any
compatible endpoint: the only differences are the base URL and the key.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from agentx.engines.base import EngineError, Event, Message, ToolSpec


def to_openai_messages(system: str, messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}] if system else []
    for m in messages:
        if m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
        elif m.role == "assistant" and m.tool_calls:
            out.append({
                "role": "assistant", "content": m.content or None,
                "tool_calls": [{"id": c["id"], "type": "function",
                                "function": {"name": c["name"], "arguments": json.dumps(c["args"], ensure_ascii=False)}}
                               for c in m.tool_calls],
            })
        elif m.role == "user" and m.images:
            out.append({"role": "user", "content": [{"type": "text", "text": m.content}] + [
                {"type": "image_url", "image_url": {"url": img.data_url}} for img in m.images]})
        else:
            out.append({"role": m.role, "content": m.content})
    return out


class OpenAICompatEngine:
    agentic = False

    def __init__(self, provider: str, model: str, base_url: str, api_key: str, timeout: float = 300,
                 effort: str = "") -> None:
        self.provider = provider
        self.effort = effort
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    async def step(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> AsyncIterator[Event]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": to_openai_messages(system, messages),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            body["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                               "parameters": t.parameters}} for t in tools]
        if self.effort and self.provider == "openrouter":
            body["reasoning"] = {"effort": self.effort}
        elif self.effort:
            body["reasoning_effort"] = self.effort
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        calls: dict[int, dict[str, Any]] = {}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            async with client.stream("POST", f"{self.base_url}/chat/completions", json=body, headers=headers) as r:
                if r.status_code >= 400:
                    detail = (await r.aread()).decode(errors="replace")[:500]
                    raise EngineError(f"{self.provider} HTTP {r.status_code}: {detail}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("usage"):
                        u = chunk["usage"]
                        yield {"type": "usage", "input_tokens": u.get("prompt_tokens", 0) or 0,
                               "output_tokens": u.get("completion_tokens", 0) or 0}
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            yield {"type": "text", "text": delta["content"]}
                        for tc in delta.get("tool_calls") or []:
                            slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                            slot["id"] = tc.get("id") or slot["id"]
                            fn = tc.get("function") or {}
                            slot["name"] += fn.get("name") or ""
                            slot["args"] += fn.get("arguments") or ""
        for i, c in sorted(calls.items()):
            try:
                args = json.loads(c["args"] or "{}")
            except json.JSONDecodeError:
                args = {"_raw": c["args"]}
            yield {"type": "tool_call", "id": c["id"] or f"call_{i}", "name": c["name"], "args": args}
