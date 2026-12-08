"""Group chat: several agents answer one owner message, see each other, and call each other with @id."""
import asyncio

from agentx.services import chat as chat_mod
from agentx.services.chat import mentioned


def test_mentions():
    agents = [{"slug": "an", "name": "An"}, {"slug": "binh", "name": "Bình Minh"}]
    assert mentioned("@binh xem giúp, rồi @An tổng hợp", agents) == ["binh", "an"]
    assert mentioned("@bìnhminh ơi", agents) == ["binh"]
    assert mentioned("không gọi ai", agents) == []


def test_group_turn(client, container, monkeypatch):
    for name, role in (("An", "Nghiên cứu"), ("Bình", "Viết bài"), ("Chi", "Kế toán")):
        assert client.post("/api/agents", json={"name": name, "role": role}).status_code == 200
    assert client.post("/api/chat/sessions", json={"members": ["an"]}).status_code == 400
    assert client.post("/api/chat/sessions", json={"members": ["an", "khong-co"]}).status_code == 400
    s = client.post("/api/chat/sessions", json={"members": ["an", "binh", "chi"]}).json()
    assert s["members"] == ["an", "binh", "chi"] and s["agent"] is None

    prompts = []

    async def fake_execute(self, **kw):
        slug = kw["agent_slug"]
        prompts.append((slug, kw["prompt"]))
        yield {"type": "start", "provider": "fake", "model": "m", "agent": slug}
        reply = {"an": "Số liệu: 12 khách. @binh viết giúp nhé", "binh": "Bài viết: 12 khách đã mua.",
                 "chi": "[PASS]"}[slug]
        yield {"type": "text", "text": reply}
        yield {"type": "final", "text": reply, "usage": None, "provider": "fake", "model": "m"}

    monkeypatch.setattr(chat_mod.ChatService, "_execute", fake_execute)

    async def turn(text):
        return [ev async for ev in container.chat_service.stream_turn(s["id"], text)]

    events = asyncio.run(turn("Tuần này có bao nhiêu khách?"))
    # nobody was called: all three in order, each seeing the answers before it; Chi had nothing to add
    assert [p[0] for p in prompts] == ["an", "binh", "chi"]
    assert "Nghiên cứu" in prompts[1][1] and "AN: Số liệu" not in prompts[1][1] and "An: Số liệu: 12 khách" in prompts[1][1]
    assert [e["agent"] for e in events if e["type"] == "agent_pass"] == ["chi"]
    msgs = container.chat.messages(s["id"])
    assert [(m["role"], m["meta"].get("agent")) for m in msgs] == [
        ("user", None), ("assistant", "an"), ("assistant", "binh")]

    prompts.clear()
    asyncio.run(turn("@chi kiểm tra lại số"))
    assert [p[0] for p in prompts] == ["chi"]  # only the one called
    prompts.clear()
    asyncio.run(turn("@an đếm lại"))
    assert [p[0] for p in prompts] == ["an", "binh"]  # An calls Bình in its answer
