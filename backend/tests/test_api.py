from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from agentx.brain.knowledge import MemoryStore
from agentx.services import cron
from agentx.tools.registry import ToolContext
from tests.conftest import TEST_USER, read_sse


# ---- auth ------------------------------------------------------------------------------------
def test_auth_flow(app):
    with TestClient(app) as cl:
        assert cl.get("/api/auth/status").json()["needs_setup"] is True
        assert cl.get("/api/chat/sessions").status_code == 401
        assert cl.post("/api/auth/setup", json=TEST_USER).status_code == 200
        assert cl.post("/api/auth/setup", json=TEST_USER).status_code == 403
        assert cl.get("/api/chat/sessions").status_code == 200
        cl.post("/api/auth/logout")
        assert cl.get("/api/chat/sessions").status_code == 401
        bad = cl.post("/api/auth/login", json={**TEST_USER, "password": "wrong-password"})
        assert bad.status_code == 401
        assert cl.post("/api/auth/login", json=TEST_USER).status_code == 200
        r = cl.post("/api/auth/password", json={"old_password": TEST_USER["password"], "new_password": "another-pass-1"})
        assert r.status_code == 200
        assert cl.get("/api/chat/sessions").status_code == 401  # sessions revoked after password change


def test_secrets_encrypted_at_rest(client, container):
    client.put("/api/models/providers/openai", json={"api_key": "sk-test-1234567890"})
    raw = container.db.one("SELECT value FROM kv WHERE key='providers'")["value"]
    assert "sk-test" not in raw and "enc:" in raw
    shown = client.get("/api/models").json()
    openai = next(p for p in shown["providers"] if p["id"] == "openai")
    assert openai["ready"] is True
    assert "sk-test-1234567890" not in str(client.get("/api/settings").json())


# ---- chat ------------------------------------------------------------------------------------
def test_chat_turn_streams_and_persists(client):
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    run = client.post(f"/api/chat/sessions/{sid}/messages", json={"text": "Hello there"}).json()
    events = read_sse(client, f"/api/chat/runs/{run['run_id']}/events")
    types = [e["type"] for e in events]
    assert types[0] == "start" and "text" in types and "final" in types and types[-1] == "done"
    data = client.get(f"/api/chat/sessions/{sid}").json()
    assert data["title"] == "Hello there"
    assert [m["role"] for m in data["messages"]] == ["user", "assistant"]
    assert "Demo engine" in data["messages"][1]["content"]
    assert client.get("/api/chat/search", params={"q": "hello"}).json()


def test_chat_tool_loop_saves_memory(client, container):
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    run = client.post(f"/api/chat/sessions/{sid}/messages", json={"text": "remember: I prefer short answers"}).json()
    events = read_sse(client, f"/api/chat/runs/{run['run_id']}/events")
    results = [e for e in events if e["type"] == "tool_result"]
    assert results and results[0]["ok"] and "Remembered" in results[0]["result"]
    mems = client.get("/api/memory").json()
    assert any("short answers" in m["body"] for m in mems)
    msg = client.get(f"/api/chat/sessions/{sid}").json()["messages"][-1]
    assert msg["meta"]["tools"][0]["name"] == "memory_save"
    assert container.usage.totals()["turns"] >= 1


def test_suggest_mode_blocks_write_tools(client):
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    run = client.post(f"/api/chat/sessions/{sid}/messages",
                      json={"text": "remember: secret plan", "mode": "suggest"}).json()
    events = read_sse(client, f"/api/chat/runs/{run['run_id']}/events")
    # in suggest mode the write tool is not even offered, so the demo engine answers in plain text
    assert not [e for e in events if e["type"] == "tool_call"]
    assert client.get("/api/memory").json() == []


def test_permission_enforced_in_registry(container):
    ctx = ToolContext(brain="Brain Default", actor="test", mode="auto")
    ok, msg = asyncio.run(container.tools.call(ctx, "run_command", {"command": "echo hi"}))
    assert not ok and "Permission denied" in msg


# ---- brain -----------------------------------------------------------------------------------
def test_files_crud_and_path_guard(client):
    assert client.put("/api/files/write", json={"path": "wiki/alpha.md", "content": "See [[beta]]"}).status_code == 200
    client.put("/api/files/write", json={"path": "wiki/beta.md", "content": "# Beta"})
    assert client.get("/api/files/read", params={"path": "wiki/alpha.md"}).json()["content"] == "See [[beta]]"
    assert client.get("/api/files/read", params={"path": "../../etc/passwd"}).status_code == 403
    g = client.get("/api/graph").json()
    assert {"source": "wiki/alpha.md", "target": "wiki/beta.md"} in g["links"]
    assert client.post("/api/files/move", json={"src": "wiki/beta.md", "dst": "wiki/gamma.md"}).status_code == 200
    assert client.delete("/api/files", params={"path": "wiki/gamma.md"}).status_code == 200
    assert client.get("/api/files/read", params={"path": "wiki/gamma.md"}).status_code == 404
    hits = client.get("/api/files/search", params={"q": "beta"}).json()
    assert hits and hits[0]["path"] == "wiki/alpha.md"
    up = client.post("/api/files/upload", data={"folder": "inbox"}, files={"files": ("n.txt", b"hello")})
    assert up.json()[0]["path"] == "inbox/n.txt"


def test_brains_agents_skills_workflows(client):
    assert client.post("/api/brains", json={"name": "Work Brain"}).status_code == 200
    assert client.post("/api/brains/active", json={"name": "Work Brain"}).json()["active"] == "Work Brain"
    assert client.post("/api/brains", json={"name": "../evil"}).status_code == 400
    agents = client.get("/api/agents").json()
    assert {a["slug"] for a in agents} >= {"assistant", "researcher"}
    a = client.post("/api/agents", json={"name": "Sales Bot", "role": "Sells", "prompt": "Sell well"}).json()
    assert a["slug"] == "sales-bot"
    s = client.post("/api/skills", json={"name": "Write post", "description": "Writes a post", "body": "Steps"}).json()
    assert s["slug"] == "write-post"
    client.put("/api/skills/write-post/enabled", json={"enabled": False})
    assert not next(x for x in client.get("/api/skills").json() if x["slug"] == "write-post")["enabled"]
    wf = client.post("/api/workflows", json={"name": "Two step", "steps": [
        {"agent": "assistant", "prompt": "Say A"}, {"agent": "", "prompt": "Say B"}]}).json()
    run = client.post(f"/api/workflows/{wf['slug']}/run", json={"input": "go"}).json()
    events = read_sse(client, f"/api/workflows/runs/{run['run_id']}/events")
    assert [e["type"] for e in events if e["type"].startswith("step_done")] == ["step_done", "step_done"]
    assert events[-2]["type"] == "workflow_done"


def test_memory_store_index(container):
    store = MemoryStore(container.brains.get("Brain Default"))
    store.save("Coffee", "Owner drinks black coffee")
    assert "Coffee" in store.index_text()
    store.delete("coffee")
    assert "Coffee" not in store.index_text()


# ---- work ------------------------------------------------------------------------------------
def test_task_dispatch_runs_to_review(client, container):
    t = client.post("/api/tasks", json={"title": "Summarise week", "goal": "Summarise"}).json()
    async def drain():
        for job in list(container.dispatcher.running.values()):
            await job
    # TestClient runs the app in its own loop; run the dispatcher synchronously here instead
    container.tasks.update(t["id"], status="queued")
    container.dispatcher.running.clear()
    task = container.tasks.claim_next()
    asyncio.run(container.dispatcher.run_task(task))
    done = client.get("/api/tasks").json()
    row = next(x for x in done["tasks"] if x["id"] == t["id"])
    assert row["status"] == "review" and row["result"]
    assert client.get("/api/inbox").json()["unread"] >= 1


def test_cron_parser():
    from datetime import datetime
    assert cron.next_run("30 8 * * 1-5", datetime(2026, 12, 5, 9, 0)) == datetime(2026, 12, 7, 8, 30)  # Sat -> Mon
    assert cron.next_run("*/15 * * * *", datetime(2026, 1, 1, 10, 7)) == datetime(2026, 1, 1, 10, 15)
    assert cron.describe("@weekdays") == "Thứ 2 đến thứ 6 lúc 08:00"
    assert cron.describe("0 9 * * 1,3") == "Lúc 09:00, thứ trong tuần: T2, T4"
    for bad in ("61 * * * *", "* * *", "a b c d e"):
        try:
            cron.parse(bad)
            raise AssertionError(bad)
        except cron.CronError:
            pass


def test_schedules_and_preview(client):
    assert client.get("/api/schedules/preview", params={"expr": "0 9 * * *"}).json()["valid"]
    assert not client.get("/api/schedules/preview", params={"expr": "bad"}).json()["valid"]
    s = client.post("/api/schedules", json={"name": "Brief", "cron": "@daily", "prompt": "Brief me"}).json()
    assert s["human"] == "Hằng ngày lúc 08:00" and s["enabled"]
    assert client.post("/api/schedules", json={"name": "x", "cron": "nope", "prompt": "y"}).status_code == 400


def test_webhook_creates_task(client):
    hook = client.post("/api/webhooks", json={"name": "Shop order", "prompt": "Handle the order"}).json()
    assert client.post(f"/hooks/{hook['id']}", content=b"{}", headers={"Authorization": "Bearer nope"}).status_code == 401
    r = client.post(f"/hooks/{hook['id']}", content=b'{"order": 1}', headers={"Authorization": f"Bearer {hook['token']}"})
    assert r.status_code == 200 and r.json()["task_id"]


# ---- system ----------------------------------------------------------------------------------
def test_overview_models_tools(client):
    o = client.get("/api/overview").json()
    assert o["brain"]["name"] == "Brain Default" and "tasks" in o
    m = client.get("/api/models").json()
    assert any(p["id"] == "claude-cli" for p in m["providers"])
    assert client.post("/api/models/test", json={"provider": "demo", "model": "demo"}).json()["ok"]
    tools = client.get("/api/tools").json()
    assert {"brain_search", "memory_save", "task_create"} <= {t["name"] for t in tools}
    client.put("/api/tools/web_fetch/enabled", json={"enabled": False})
    assert not next(t for t in client.get("/api/tools").json() if t["name"] == "web_fetch")["enabled"]
    assert client.patch("/api/settings", json={"values": {"providers": {}}}).status_code == 400


def test_mcp_hub(client, container):
    token = container.hub_token_for("Brain Default", "auto")
    h = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/hub/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401
    tools = client.post("/api/hub/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=h).json()
    names = {t["name"] for t in tools["result"]["tools"]}
    assert "memory_save" in names and "run_command" not in names
    call = client.post("/api/hub/mcp", headers=h, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                         "params": {"name": "datetime_now", "arguments": {}}}).json()
    assert call["result"]["isError"] is False
    ro = container.hub_token_for("Brain Default", "suggest")
    listed = client.post("/api/hub/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
                         headers={"Authorization": f"Bearer {ro}"}).json()
    assert "memory_save" not in {t["name"] for t in listed["result"]["tools"]}


def test_terminal_streams(client):
    events = []
    with client.stream("POST", "/api/terminal/exec", json={"command": "echo agentx-ok"}) as r:
        for line in r.iter_lines():
            if line.startswith("data:"):
                import json
                events.append(json.loads(line[5:]))
    assert any("agentx-ok" in e.get("text", "") for e in events)
    assert events[-1] == {"type": "exit", "code": 0}


def test_task_with_broken_model_fails_instead_of_review(client, container):
    # the main model has no API key while the background model (demo) works: the task must use the main model
    # and end in "failed", not "review"
    container.settings.set("model.main", {"provider": "openai", "model": "gpt-4.1"})
    t = client.post("/api/tasks", json={"title": "Will fail", "goal": "Anything"}).json()
    container.tasks.update(t["id"], status="queued")
    asyncio.run(container.dispatcher.run_task(container.tasks.claim_next()))
    row = next(x for x in client.get("/api/tasks").json()["tasks"] if x["id"] == t["id"])
    assert row["status"] == "failed" and "API key" in row["error"]



def test_no_account_mode_is_local_only(app):
    local = {"client": ("127.0.0.1", 5000), "base_url": "http://127.0.0.1:8787"}
    with TestClient(app, **local) as cl:
        st = cl.get("/api/auth/status").json()
        assert st["open"] is True and st["user"]["guest"] is True
        assert cl.get("/api/chat/sessions").status_code == 200  # no login needed on this machine
        assert cl.post("/api/auth/password", json={"old_password": "x", "new_password": "12345678"}).status_code == 400
    # another machine, or a web page reaching localhost under its own host name, gets nothing
    with TestClient(app, client=("192.168.1.9", 5000), base_url="http://127.0.0.1:8787") as cl:
        assert cl.get("/api/chat/sessions").status_code == 401
    with TestClient(app, client=("127.0.0.1", 5000), base_url="http://evil.example") as cl:
        assert cl.get("/api/chat/sessions").status_code == 401
    with TestClient(app, **local) as cl:
        assert cl.get("/api/chat/sessions", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 401
        # creating an account later turns login on
        assert cl.post("/api/auth/setup", json=TEST_USER).status_code == 200
        cl.post("/api/auth/logout")
        assert cl.get("/api/auth/status").json()["open"] is False
        assert cl.get("/api/chat/sessions").status_code == 401
        cl.post("/api/auth/login", json=TEST_USER)
        assert cl.post("/api/auth/remove", json={"password": "wrong"}).status_code == 400
        assert cl.post("/api/auth/remove", json={"password": TEST_USER["password"]}).json()["open"] is True
        assert cl.get("/api/chat/sessions").status_code == 200  # back to no-login mode


def test_delete_notifications(client, container):
    a = container.inbox.add("test", "a", "")
    b = container.inbox.add("test", "b", "")
    container.inbox.add("test", "c", "")
    client.post("/api/inbox/read", params={"item_id": b})
    assert client.delete(f"/api/inbox/{a}").status_code == 200
    assert client.delete(f"/api/inbox/{a}").status_code == 404
    r = client.delete("/api/inbox").json()  # only the read one (b) goes
    assert r["deleted"] == 1
    titles = [i["title"] for i in client.get("/api/inbox").json()["items"]]
    assert "c" in titles and "a" not in titles and "b" not in titles
