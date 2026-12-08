"""A round of learning on its own can be undone in one go."""
import asyncio

from agentx.brain.knowledge import LessonStore, MemoryStore


def test_undo_a_memory_round(client, container, monkeypatch):
    brain = container.settings.get("active_brain")
    vault = container.brains.get(brain)
    store = MemoryStore(vault)
    store.save("Tên chủ", "Chủ tên Minh")  # known before the round
    index_before = store.index_text()
    monkeypatch.setattr(container.chat, "messages_since", lambda since: [{"role": "user", "content": "tôi thích cà phê đen"}])

    async def fake(prompt, *a, **k):
        return True, '[{"title": "Thích cà phê đen", "body": "Chủ uống cà phê đen", "type": "preference"}]'

    monkeypatch.setattr(container.chat_service, "complete", fake)
    asyncio.run(container.learner.learn(brain))
    rounds = client.get("/api/learn/rounds").json()
    assert len(rounds) == 1 and rounds[0]["kind"] == "memory" and "Thích cà phê đen" in rounds[0]["title"]
    assert {f["rel"]: f["change"] for f in rounds[0]["files"]} == {
        "memory/facts/thich-ca-phe-den.md": "added", "memory/MEMORY.md": "changed"}

    r = client.post(f"/api/learn/rounds/{rounds[0]['id']}/undo")
    assert r.status_code == 200, r.text
    assert [m["title"] for m in store.list()] == ["Tên chủ"] and store.index_text() == index_before
    assert client.post(f"/api/learn/rounds/{rounds[0]['id']}/undo").status_code == 400  # only once
    assert client.get("/api/learn/rounds").json()[0]["undone_at"]


def test_undo_a_lesson_warns_about_later_edits(client, container, monkeypatch):
    brain = container.settings.get("active_brain")
    lessons = LessonStore(container.brains.get(brain), "assistant")

    async def fake(prompt, *a, **k):
        return True, '{"lesson": "Trả lời ngắn hơn"}'

    monkeypatch.setattr(container.chat_service, "complete", fake)
    asyncio.run(container.agent_service.learn_from_feedback(brain, "assistant", "hỏi", "đáp", {"kind": "down"}))
    rid = client.get("/api/learn/rounds").json()[0]["id"]
    lessons.add("Ghi nguồn", "owner")  # you edit the file after the round
    r = client.post(f"/api/learn/rounds/{rid}/undo")
    assert r.status_code == 409 and "agents/lessons/assistant.md" in r.json()["detail"]
    assert client.post(f"/api/learn/rounds/{rid}/undo?force=true").status_code == 200
    assert not lessons.list()  # back to before the round: the file did not exist
