"""Permission prompts from Claude Code go through the MCP hub and are decided by the run's mode."""
import asyncio
import json

from agentx.services import approvals as ap


def _ask(client, token, tool, args):
    r = client.post("/api/hub/mcp", headers={"Authorization": f"Bearer {token}"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "approve", "arguments": {"tool_name": tool, "input": args, "tool_use_id": "t1"}}})
    return json.loads(r.json()["result"]["content"][0]["text"])


def test_rule_key():
    assert ap.rule_key("Bash", {"command": 'node "skills/x/render.mjs" a b'}) == "Bash:node"
    assert ap.rule_key("PowerShell", {"command": r"C:\tools\node.exe x"}) == "PowerShell:node"
    assert ap.rule_key("WebFetch", {"url": "https://x"}) == "WebFetch"


def test_hub_lists_and_decides_by_mode(client, container):
    full = container.hub_token_for("Brain Default", "full")
    tools = client.post("/api/hub/mcp", headers={"Authorization": f"Bearer {full}"},
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()["result"]["tools"]
    assert any(t["name"] == "approve" for t in tools)
    args = {"command": "node render.mjs"}
    assert _ask(client, full, "Bash", args) == {"behavior": "allow", "updatedInput": args}
    ro = container.hub_token_for("Brain Default", "suggest")
    assert _ask(client, ro, "Bash", args)["behavior"] == "deny"
    # an "always" rule the owner gave earlier lets auto mode through without asking
    container.settings.set(ap.SETTING, ["Bash:node"])
    auto = container.hub_token_for("Brain Default", "auto")
    assert _ask(client, auto, "Bash", args)["behavior"] == "allow"
    assert client.delete("/api/chat/approvals/always/Bash:node").json()["always"] == []


def test_auto_mode_waits_for_owner(client, container, monkeypatch):
    svc = container.approvals
    scope = {"mode": "auto", "brain": "Brain Default"}

    async def run(allow, always=False):
        task = asyncio.create_task(svc.decide(scope, "Bash", {"command": "python make.py"}))
        for _ in range(50):
            await asyncio.sleep(0.01)
            if svc.pending():
                break
        p = client.get("/api/chat/approvals").json()["pending"]
        assert p[0]["summary"] == "python make.py" and p[0]["key"] == "Bash:python"
        assert client.post(f"/api/chat/approvals/{p[0]['id']}", json={"allow": allow, "always": always}).status_code == 200
        return await task

    assert asyncio.run(run(False))["behavior"] == "deny"
    assert asyncio.run(run(True))["behavior"] == "allow" and svc.always() == []
    assert asyncio.run(run(True, always=True))["behavior"] == "allow" and svc.always() == ["Bash:python"]
    assert not svc.pending()
    # nobody answers: refused after the wait, and the card goes away
    monkeypatch.setattr(ap, "WAIT", 0.05)
    svc.forget("Bash:python")
    out = asyncio.run(svc.decide(scope, "Bash", {"command": "python make.py"}))
    assert out["behavior"] == "deny" and not svc.pending()
    assert client.post("/api/chat/approvals/nope", json={"allow": True}).status_code == 404


def test_auto_approve_setting(client, container):
    auto = container.hub_token_for("Brain Default", "auto")
    assert client.put("/api/chat/approvals/auto", json={"enabled": True}).json() == {"auto": True}
    assert client.get("/api/chat/approvals").json()["auto"] is True
    assert _ask(client, auto, "Bash", {"command": "rm -rf build"})["behavior"] == "allow"
    # read-only mode still refuses
    ro = container.hub_token_for("Brain Default", "suggest")
    assert _ask(client, ro, "Bash", {"command": "node x"})["behavior"] == "deny"
    client.put("/api/chat/approvals/auto", json={"enabled": False})
