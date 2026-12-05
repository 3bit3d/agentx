"""Minimal MCP client over Streamable HTTP (JSON-RPC 2.0, JSON or SSE replies)."""
from __future__ import annotations

import itertools
import json
from typing import Any

import httpx

PROTOCOL = "2025-06-18"


class MCPError(Exception):
    pass


class MCPAuthError(MCPError):
    """The server wants a sign-in (HTTP 401). ``challenge`` is its WWW-Authenticate header, which may point at
    the OAuth metadata (MCP authorization spec)."""

    def __init__(self, message: str, challenge: str = "") -> None:
        super().__init__(message)
        self.challenge = challenge


class MCPClient:
    def __init__(self, url: str, headers: dict[str, str] | None = None, timeout: float = 60) -> None:
        self.url = url
        self.headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
                        **(headers or {})}
        self.timeout = timeout
        self._ids = itertools.count(1)
        self._session: str | None = None

    async def _post(self, client: httpx.AsyncClient, payload: dict[str, Any]) -> dict[str, Any] | None:
        headers = dict(self.headers)
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        r = await client.post(self.url, json=payload, headers=headers)
        if r.status_code == 401:
            raise MCPAuthError(f"HTTP 401: {r.text[:200]}", r.headers.get("www-authenticate", ""))
        if r.status_code >= 400:
            raise MCPError(f"HTTP {r.status_code}: {r.text[:300]}")
        self._session = r.headers.get("mcp-session-id", self._session)
        if "id" not in payload or r.status_code == 202 or not r.content:
            return None
        if r.headers.get("content-type", "").startswith("text/event-stream"):
            for line in r.text.splitlines():
                if line.startswith("data:"):
                    msg = json.loads(line[5:].strip())
                    if msg.get("id") == payload["id"]:
                        return msg
            raise MCPError("No response in event stream")
        return r.json()

    async def _rpc(self, client: httpx.AsyncClient, method: str, params: dict[str, Any] | None = None) -> Any:
        msg = await self._post(client, {"jsonrpc": "2.0", "id": next(self._ids), "method": method,
                                        "params": params or {}})
        if msg is None:
            raise MCPError(f"Empty reply to {method}")
        if "error" in msg:
            raise MCPError(msg["error"].get("message", str(msg["error"])))
        return msg.get("result")

    async def _open(self, client: httpx.AsyncClient) -> None:
        await self._rpc(client, "initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                               "clientInfo": {"name": "agentx", "version": "1.0"}})
        await self._post(client, {"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def list_tools(self) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            await self._open(client)
            tools: list[dict[str, Any]] = []
            cursor = None
            for _ in range(50):  # big servers (Composio, GitHub) page their tool list
                result = await self._rpc(client, "tools/list", {"cursor": cursor} if cursor else {}) or {}
                tools += result.get("tools", [])
                cursor = result.get("nextCursor")
                if not cursor:
                    break
            return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            await self._open(client)
            result = await self._rpc(client, "tools/call", {"name": name, "arguments": arguments})
        parts = []
        for c in result.get("content", []):
            parts.append(c.get("text") if c.get("type") == "text" else json.dumps(c, ensure_ascii=False))
        text = "\n".join(p for p in parts if p) or json.dumps(result.get("structuredContent", {}), ensure_ascii=False)
        if result.get("isError"):
            raise MCPError(text)
        return text
