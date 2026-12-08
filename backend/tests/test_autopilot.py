"""Auto mode: an agent with it on works by itself every few hours and reports to the notification box."""
import asyncio
import time

from agentx.services import autopilot


def test_auto_mode(client, container, monkeypatch):
    body = {"name": "Lan", "role": "Nghiên cứu thị trường",
            "auto": {"enabled": True, "every_hours": 6, "focus": "giá đối thủ"}}
    agent = client.post("/api/agents", json=body).json()
    assert agent["auto"] == {"enabled": True, "every_hours": 6, "focus": "giá đối thủ"}
    off = client.post("/api/agents", json={"name": "Minh"}).json()
    assert off["auto"]["enabled"] is False and off["auto"]["every_hours"] == 24
    assert client.post("/api/agents", json={**body, "auto": {"enabled": True, "every_hours": 0}}).status_code == 422

    calls = []
    replies = iter(["Đã cập nhật bảng giá đối thủ vào wiki/gia-doi-thu.md.", "NOTHING"])

    async def fake_complete(prompt, brain, agent, source, actor, mode="auto", **kw):
        calls.append((agent, mode, prompt))
        return True, next(replies)

    monkeypatch.setattr(container.chat_service, "complete", fake_complete)
    pilot = container.autopilot

    async def go(now):
        n = await pilot.tick(now)
        await asyncio.sleep(0)
        while pilot.running:
            await asyncio.sleep(0.01)
        return n

    now = time.time()
    assert asyncio.run(go(now)) == 0  # just turned on: waits one interval
    assert asyncio.run(go(now + 3600)) == 0
    assert asyncio.run(go(now + 6 * 3600 + 1)) == 1
    assert calls[0][0] == "lan" and calls[0][1] == "auto" and "giá đối thủ" in calls[0][2] and 'agent "lan"' in calls[0][2]
    items = container.inbox.list()
    assert any("Lan tự làm" in i["title"] for i in items)

    # run now from the page; NOTHING is not reported
    async def now_run():
        pilot.start(container.settings.get("active_brain"), "lan")
        while pilot.running:
            await asyncio.sleep(0.01)

    asyncio.run(now_run())
    assert len(calls) == 2
    st = client.get("/api/agents/lan/auto").json()
    assert st["running"] is False and st["next_run"] > st["last_run"] > 0
    assert autopilot.NOTHING == "NOTHING"
