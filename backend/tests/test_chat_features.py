"""Chat group 7: pins, reactions, rewind, compaction, suggestions, images, interactive blocks."""
from __future__ import annotations

import asyncio
import base64
import json

from agentx.engines.anthropic_api import to_anthropic_messages
from agentx.engines.base import Message
from agentx.engines.openai_compat import to_openai_messages
from agentx.services import cards, feedback
from agentx.services.vision import load_images
from agentx.tools.registry import ToolContext
from tests.conftest import read_sse

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def turn(client, sid: str, text: str, **extra) -> list[dict]:
    run = client.post(f"/api/chat/sessions/{sid}/messages", json={"text": text, **extra}).json()
    return read_sse(client, f"/api/chat/runs/{run['run_id']}/events")


def new_chat(client) -> str:
    return client.post("/api/chat/sessions", json={}).json()["id"]


def test_pin_and_reaction_on_answers(client):
    sid = new_chat(client)
    turn(client, sid, "Hello")
    user, answer = client.get(f"/api/chat/sessions/{sid}").json()["messages"]
    base = f"/api/chat/sessions/{sid}/messages"
    assert client.put(f"{base}/{answer['id']}/pin", json={"pinned": True}).json()["pinned"] is True
    r = client.put(f"{base}/{answer['id']}/reaction", json={"value": "sad", "reasons": ["too_long"], "comment": "ngắn hơn"})
    assert r.status_code == 200 and r.json()["reaction"]["reasons"] == ["too_long"]
    assert client.put(f"{base}/{user['id']}/reaction", json={"value": "like"}).status_code == 400  # only answers
    assert client.put(f"{base}/{answer['id']}/reaction", json={"value": "meh"}).status_code == 400
    msg = client.get(f"/api/chat/sessions/{sid}").json()["messages"][1]
    assert msg["pinned"] is True and msg["reaction"]["value"] == "sad"
    assert client.put(f"{base}/{answer['id']}/reaction", json={"value": None}).json()["reaction"] is None
    assert feedback.describe({"value": "sad", "reasons": ["too_long"], "comment": "x"}) == '😢 Quá dài: "x"'


def test_rewind_drops_tail_and_forgets_cli_session(client, container):
    sid = new_chat(client)
    turn(client, sid, "first")
    turn(client, sid, "second")
    msgs = client.get(f"/api/chat/sessions/{sid}").json()["messages"]
    # pretend the first answer came from a CLI engine session
    container.chat.db.execute("UPDATE messages SET meta=? WHERE id=?", ('{"engine_session_id": "abc"}', msgs[1]["id"]))
    r = client.post(f"/api/chat/sessions/{sid}/rewind", json={"message_id": msgs[2]["id"]}).json()
    assert r["text"] == "second" and r["removed"] == 2
    left = client.get(f"/api/chat/sessions/{sid}").json()["messages"]
    assert [m["content"] for m in left][:1] == ["first"] and len(left) == 2
    assert "engine_session_id" not in left[1]["meta"]


def test_compaction_folds_old_messages_into_summary(client, container):
    sid = new_chat(client)
    for i in range(4):
        turn(client, sid, f"message {i}")
    res = client.post(f"/api/chat/sessions/{sid}/compact").json()
    assert res["compacted"] == 4 and res["summary"]
    s = container.chat.get_session(sid)
    assert s["compact_count"] == 4 and s["compact_summary"]
    turn(client, sid, "after compaction")  # the summary rides in the system prompt; the turn still works
    assert client.get(f"/api/chat/sessions/{sid}").json()["messages"][-1]["meta"]["error"] is False


def test_suggest_next_returns_text_field(client, container):
    sid = new_chat(client)
    turn(client, sid, "hi")
    assert "text" in client.post(f"/api/chat/sessions/{sid}/suggest").json()
    client.patch("/api/settings", json={"values": {"chat.suggest_next": False}})
    assert client.post(f"/api/chat/sessions/{sid}/suggest").json() == {"text": ""}


def test_images_reach_the_model(client, container):
    vault = container.brains.get(container.settings.get("active_brain"))
    vault.write_bytes("attachments/dot.png", PNG)
    sid = new_chat(client)
    turn(client, sid, "what is this?", attachments=["attachments/dot.png"])
    answer = client.get(f"/api/chat/sessions/{sid}").json()["messages"][-1]["content"]
    assert "kèm 1 ảnh" in answer
    images, skipped = load_images(vault, ["attachments/dot.png", "attachments/missing.png", "notes.md"])
    assert len(images) == 1 and skipped == ["attachments/missing.png (không tìm thấy)"]
    msg = [Message("user", "look", images=images)]
    oa = to_openai_messages("", msg)[0]["content"]
    assert oa[1]["image_url"]["url"].startswith("data:image/png;base64,")
    an = to_anthropic_messages(msg)[0]["content"]
    assert an[0]["type"] == "image" and an[0]["source"]["media_type"] == "image/png"


def test_image_generate_needs_a_plan_or_key(container, monkeypatch):
    from agentx.services import images
    monkeypatch.setattr(images, "available", lambda: False)
    ctx = ToolContext(brain=container.settings.get("active_brain"), actor="test", mode="auto")
    ok, result = asyncio.run(container.tools.call(ctx, "image_generate", {"prompt": "a cat"}))
    assert not ok and "OpenAI API" in result and "ChatGPT" in result


class FakeCodex:
    """Stands in for ``codex exec``: prints a thread id, and the 'drawing' is a file it leaves in generated_images."""

    def __init__(self, home, thread, draw=True):
        self.home, self.thread, self.draw, self.returncode = home, thread, draw, None
        self.stdin = self
        self.stderr = self

    def write(self, data):
        self.prompt = data.decode()

    async def drain(self):
        pass

    def close(self):
        pass

    async def read(self):
        return b""

    @property
    def stdout(self):
        async def lines():
            yield (json.dumps({"type": "thread.started", "thread_id": self.thread}) + "\n").encode()
            if self.draw:
                d = self.home / "generated_images" / self.thread
                d.mkdir(parents=True)
                (d / "ig_1.png").write_bytes(b"\x89PNG drawn")
            yield b'{"type": "turn.completed", "usage": {}}\n'
        return lines()

    async def wait(self):
        self.returncode = 0

    def kill(self):
        pass


def test_image_generate_with_the_chatgpt_plan(container, monkeypatch, tmp_path):
    from agentx.engines import cli
    from agentx.services import images
    home = tmp_path / "codex"
    (home / "generated_images" / "old").mkdir(parents=True)
    (home / "generated_images" / "old" / "x.png").write_bytes(b"old")  # another run's picture is never taken
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setattr(images, "available", lambda: True)
    monkeypatch.setattr(cli, "command", lambda name: ["codex"])
    runs = []

    async def spawn(args, cwd, stdin=None, extra_env=None):
        runs.append(args)
        return FakeCodex(home, f"t{len(runs)}", draw=len(runs) == 1)

    monkeypatch.setattr(cli, "_spawn", spawn)
    ctx = ToolContext(brain=container.settings.get("active_brain"), actor="test", mode="auto")
    ok, result = asyncio.run(container.tools.call(ctx, "image_generate", {"prompt": "a cat", "size": "1024x1536"}))
    assert ok and "ChatGPT plan" in result, result
    rel = result.split("Image saved to ")[1].split(" ")[0]
    vault = container.brains.get(container.settings.get("active_brain"))
    assert vault.resolve(rel).read_bytes() == b"\x89PNG drawn"
    assert "--enable" in runs[0] and "image_generation" in runs[0] and "shell_tool" in runs[0]

    ok, result = asyncio.run(container.tools.call(ctx, "image_generate", {"prompt": "a dog"}))
    assert not ok and "không trả về ảnh" in result  # no picture and no API key to fall back on


def test_cards_degrade_to_text():
    answer = ('Chọn một:\n<!-- AGENTX_ASK: {"question": "Làm gì tiếp?", "options": [{"label": "A", "desc": "x"}, '
              '{"label": "B"}]} -->\n<!-- AGENTX_CARD: {"type": "stats", "title": "Doanh thu", '
              '"items": [{"label": "Tháng 1", "value": 1200000, "delta": "+5%"}]} -->\n<!-- AGENTX_CARD: {broken -->')
    text = cards.to_text(answer)
    assert "1. A - x" in text and "2. B" in text and "Tháng 1: 1.200.000 (+5%)" in text
    assert "AGENTX" not in text and "broken" not in text


def test_learning_sees_reactions(client, container):
    sid = new_chat(client)
    turn(client, sid, "Explain something")
    answer = client.get(f"/api/chat/sessions/{sid}").json()["messages"][1]
    client.put(f"/api/chat/sessions/{sid}/messages/{answer['id']}/reaction", json={"value": "angry",
                                                                                  "reasons": ["too_long"]})
    seen = {}

    async def fake_complete(prompt, *a, **k):
        seen["prompt"] = prompt
        return True, "[]"
    container.chat_service.complete = fake_complete
    asyncio.run(container.learner.learn(container.settings.get("active_brain")))
    assert "[OWNER FEEDBACK] 😡 Quá dài" in seen["prompt"]


def test_background_model_falls_back_to_main(container):
    # a background model that cannot run (no API key) must not silently switch off housekeeping
    container.settings.set("model.background", {"provider": "openai", "model": "gpt-4o-mini"})
    ok, text = asyncio.run(container.chat_service.complete("hello", container.settings.get("active_brain"), None,
                                                           "test", "test", background=True, use_tools=False))
    assert ok and "Demo engine" in text


def test_session_model_can_be_set_and_cleared(client):
    sid = new_chat(client)
    url = f"/api/chat/sessions/{sid}"
    assert client.patch(url, json={"model": "demo:demo", "title": "Thử"}).json()["model"] == "demo:demo"
    assert client.patch(url, json={"model": "nope:x"}).status_code == 400  # unknown provider
    s = client.patch(url, json={"model": None, "pinned": None}).json()
    assert s["model"] is None and s["title"] == "Thử"  # null model resets it; null pinned leaves things alone
