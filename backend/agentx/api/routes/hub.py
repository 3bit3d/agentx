"""MCP hub: AgentX tools served to CLI engines as one MCP server (Streamable HTTP, JSON replies).

Only callers on this machine with a per-run token are answered; the token carries the brain
and run mode, so permission levels hold for CLI engines exactly as for API engines.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from agentx.api.deps import get_container
from agentx.container import Container
from agentx.tools.registry import ToolContext

router = APIRouter(tags=["hub"])
# "testclient" is the peer name Starlette's TestClient reports; a real socket peer is always an IP.
# Claude Code's --permission-prompt-tool: asks AgentX whether a command outside its allow list may run.
APPROVE = {"name": "approve", "description": "Internal permission check used by AgentX. Never call it yourself.",
           "inputSchema": {"type": "object", "properties": {"tool_name": {"type": "string"}, "input": {"type": "object"},
                                                             "tool_use_id": {"type": "string"}}}}
LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}


def _reply(mid: Any, result: Any = None, error: str | None = None) -> dict[str, Any]:
    if error:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": error}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


@router.post("/api/hub/mcp")
async def hub(request: Request, c: Container = Depends(get_container)):
    if (request.client.host if request.client else "") not in LOCAL:
        return JSONResponse({"error": "local only"}, status_code=403)
    scope = c.hub_scope(request.headers.get("authorization", "").removeprefix("Bearer ").strip())
    if not scope:
        return JSONResponse({"error": "invalid hub token"}, status_code=401)
    msg = await request.json()
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:  # notification
        return Response(status_code=202)
    if method == "initialize":
        return _reply(mid, {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2025-06-18"),
                            "capabilities": {"tools": {}}, "serverInfo": {"name": "agentx", "version": "1.0"}})
    if method == "ping":
        return _reply(mid, {})
    if method == "tools/list":
        tools = [{"name": t.name, "description": t.description, "inputSchema": t.parameters,
                  "annotations": {"readOnlyHint": t.level == "read"}}
                 for t in c.tools.available(scope["mode"]) if t.name != "run_command" and t.group != "code"]
        return _reply(mid, {"tools": [*tools, APPROVE]})
    if method == "tools/call":
        p = msg.get("params", {})
        if p.get("name") == APPROVE["name"]:
            a = p.get("arguments") or {}
            if not a.get("tool_name"):
                return _reply(mid, {"content": [{"type": "text", "text": "Internal tool, do not call."}], "isError": True})
            decision = await c.approvals.decide(scope, a["tool_name"], a.get("input") or {})
            return _reply(mid, {"content": [{"type": "text", "text": json.dumps(decision, ensure_ascii=False)}]})
        ctx = ToolContext(brain=scope["brain"], actor="mcp-hub", mode=scope["mode"])
        ok, text = await c.tools.call(ctx, p.get("name", ""), p.get("arguments") or {})
        return _reply(mid, {"content": [{"type": "text", "text": text}], "isError": not ok})
    return _reply(mid, error=f"Method not found: {method}")
