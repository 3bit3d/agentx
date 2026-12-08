"""Auto model routing: a quick model for small talk, the main one for normal work, a strong one for hard work."""
import asyncio

from agentx.services import chat as chat_mod
from agentx.services.routing import classify, pick


def test_classify():
    assert classify("chào bạn") == "fast"
    assert classify("cảm ơn nhé") == "fast"
    assert classify("ok") == "fast"
    assert classify("Hôm nay thời tiết Hà Nội thế nào, tôi nên mặc áo ấm hay áo mỏng khi đi làm?") == "main"
    assert classify("Phân tích doanh thu quý này giúp tôi") == "deep"
    assert classify("Lập kế hoạch ra mắt sản phẩm mới") == "deep"
    assert classify("sao lỗi này?\n```\nTraceback (most recent call last)\n```") == "deep"
    assert classify("xem giúp", project=True) == "deep"
    assert classify("ảnh này là gì", images=1) == "main"
    assert classify("x" * 1500) == "deep"


def test_pick():
    conf = {"enabled": True, "fast": "groq:llama", "deep": ""}
    assert pick(conf, "fast") == "groq:llama"
    assert pick(conf, "deep") == ""      # empty tier: the main model
    assert pick(conf, "main") == ""
    assert pick({**conf, "enabled": False}, "fast") == ""
    assert pick({"enabled": True, "fast": "no-colon"}, "fast") == ""


def test_routing_api(client):
    r = client.get("/api/models").json()
    assert r["routing"] == {"enabled": False, "fast": "", "deep": ""}
    assert client.put("/api/models/routing", json={"enabled": True, "fast": "nope:x"}).status_code == 400
    r = client.put("/api/models/routing", json={"enabled": True, "fast": "demo:quick", "deep": ""})
    assert r.status_code == 200 and r.json()["fast"] == "demo:quick"
    assert client.post("/api/models/routing/try", json={"text": "chào"}).json() == {"tier": "fast", "model": "demo:quick"}
    assert client.post("/api/models/routing/try", json={"text": "phân tích giúp tôi"}).json() == {"tier": "deep", "model": "demo:demo"}


def test_chat_uses_routed_model(client, container, monkeypatch):
    seen = []

    async def fake_execute(self, **kw):
        seen.append(kw["model_override"])
        yield {"type": "start", "provider": "demo", "model": "x", "agent": None}
        yield {"type": "final", "text": "ok", "usage": None, "provider": "demo", "model": "x"}

    monkeypatch.setattr(chat_mod.ChatService, "_execute", fake_execute)
    container.settings.set("model.routing", {"enabled": True, "fast": "demo:quick", "deep": "demo:strong"})
    s = client.post("/api/chat/sessions", json={}).json()

    async def turn(sid, text):
        return [ev async for ev in container.chat_service.stream_turn(sid, text)]

    events = asyncio.run(turn(s["id"], "chào"))
    assert seen[-1] == "demo:quick"
    assert events[0]["routed"] == "fast"
    asyncio.run(turn(s["id"], "Lập kế hoạch marketing tháng tới"))
    assert seen[-1] == "demo:strong"
    msgs = container.chat.messages(s["id"])
    assert [m["meta"].get("routed") for m in msgs if m["role"] == "assistant"] == ["fast", "deep"]

    # a chat with its own model keeps it
    own = client.post("/api/chat/sessions", json={"model": "demo:pinned"}).json()
    asyncio.run(turn(own["id"], "chào"))
    assert seen[-1] == "demo:pinned"
    # switched off: the main model
    container.settings.set("model.routing", {"enabled": False, "fast": "demo:quick", "deep": ""})
    asyncio.run(turn(s["id"], "chào"))
    assert seen[-1] is None
