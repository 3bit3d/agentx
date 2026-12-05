"""Group 6: agent management - run history, budget, status, judge, lessons, avatar."""
from __future__ import annotations

import asyncio
import json

from agentx.brain.knowledge import AgentStore, LessonStore, clean_avatar
from agentx.services.prompt import build_system_prompt
from tests.test_chat_features import turn

AGENT = {"name": "Researcher", "role": "Nghiên cứu", "prompt": "Bạn nghiên cứu thị trường."}


def make_agent(client, **extra) -> dict:
    r = client.post("/api/agents", json={**AGENT, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def agent_chat(client, slug: str) -> str:
    return client.post("/api/chat/sessions", json={"agent": slug}).json()["id"]


def test_agent_fields_round_trip(client):
    a = make_agent(client, avatar="🦊", budget={"daily_tokens": 5000, "monthly_usd": 2.5},
                   judge={"enabled": True, "min_score": 7, "retry": True, "auto_approve": True})
    assert a["avatar"] == "🦊" and a["budget"] == {"daily_tokens": 5000, "monthly_usd": 2.5}
    assert a["judge"] == {"enabled": True, "min_score": 7, "retry": True, "auto_approve": True}
    # defaults for an agent saved by an older version
    b = make_agent(client, name="Old")
    assert b["avatar"] == "" and b["judge"]["enabled"] is True and b["judge"]["min_score"] == 6
    assert clean_avatar("agents/avatars/fox.png") == "agents/avatars/fox.png"
    assert clean_avatar("../secret.png") == "" and clean_avatar("javascript:alert(1)") == ""


def test_chat_turn_is_recorded_as_agent_run(client, container):
    slug = make_agent(client)["slug"]
    turn(client, agent_chat(client, slug), "Tìm đối thủ")
    runs = client.get(f"/api/agents/{slug}/runs").json()
    assert len(runs) == 1 and runs[0]["source"] == "chat" and runs[0]["status"] == "done"
    assert runs[0]["title"] == "Tìm đối thủ" and runs[0]["input_tokens"] > 0
    listed = next(a for a in client.get("/api/agents").json() if a["slug"] == slug)
    assert listed["stats"]["runs"] == 1 and listed["status"]["state"] == "idle"
    assert listed["spend"]["tokens_today"] > 0
    # housekeeping (no agent) never lands in an agent's history
    asyncio.run(container.chat_service.complete("x", container.settings.get("active_brain"), None, "learn", "learn"))
    assert len(client.get(f"/api/agents/{slug}/runs").json()) == 1


def test_budget_blocks_runs_and_tells_owner_once(client, container):
    slug = make_agent(client, budget={"daily_tokens": 1})["slug"]
    sid = agent_chat(client, slug)
    turn(client, sid, "first")          # allowed: nothing spent yet
    events = turn(client, sid, "second")
    assert any(e["type"] == "error" and "hết ngân sách" in e["message"] for e in events)
    turn(client, sid, "third")
    notices = [i for i in container.inbox.list() if i["kind"] == "budget"]
    assert len(notices) == 1
    assert client.get("/api/agents/status").json()[slug]["state"] == "over_budget"
    assert len(client.get(f"/api/agents/{slug}/runs").json()) == 1   # blocked turns are not runs


def test_status_working_and_needs_you(client, container):
    slug = make_agent(client)["slug"]
    brain = container.settings.get("active_brain")
    run_id = container.agent_runs.start(brain, slug, "task", "task:1", "Đang làm", "demo", "demo")
    st = client.get("/api/agents/status").json()[slug]
    assert st["state"] == "working" and "Đang làm" in st["detail"]
    container.agent_runs.finish(run_id, False, "boom", {})
    assert client.get("/api/agents/status").json()[slug]["state"] == "error"
    container.tasks.create("Review me", "goal", brain, agent=slug, status="review")
    assert client.get("/api/agents/status").json()[slug]["state"] == "needs_you"
    # a server restart closes runs that can never finish
    container.agent_runs.start(brain, slug, "chat", "chat:x", "stuck", "demo", "demo")
    assert container.agent_runs.mark_stale() == 1


def test_lessons_crud_dedupe_and_prompt(client, container):
    slug = make_agent(client)["slug"]
    base = f"/api/agents/{slug}/lessons"
    assert client.post(base, json={"text": "Trả lời ngắn gọn, tối đa 5 gạch đầu dòng."}).status_code == 200
    assert client.post(base, json={"text": "trả lời ngắn gọn, tối đa 5 gạch đầu dòng"}).status_code == 400
    client.post(base, json={"text": "Luôn ghi nguồn số liệu."})
    items = client.put(f"{base}/1", json={"text": "Luôn ghi nguồn và ngày của số liệu."}).json()
    assert [i["text"] for i in items][1] == "Luôn ghi nguồn và ngày của số liệu."
    vault = container.brains.get(container.settings.get("active_brain"))
    agent = AgentStore(vault).get(slug)
    prompt = build_system_prompt(vault, "AgentX", agent)
    assert "LESSONS YOU LEARNED" in prompt and "tối đa 5 gạch đầu dòng" in prompt
    assert len(client.delete(f"{base}/0").json()) == 1
    # the file is capped; learned lessons go first, the owner's stay
    store = LessonStore(vault, slug)
    for i in range(LessonStore.CAP + 5):
        store.add(f"Bài học tự học số {i}", "judge")
    kept = store.list()
    assert len(kept) == LessonStore.CAP and kept[0]["source"] == "owner"
    slugs = [a["slug"] for a in AgentStore(vault).list()]
    assert slug in slugs and "lessons" not in slugs and slug + ".lessons" not in slugs   # lesson files are not agents


def test_revoked_lesson_is_not_relearned(container):
    vault = container.brains.get(container.settings.get("active_brain"))
    store = LessonStore(vault, "thu-hoi")
    assert store.add("Luôn kèm số liệu cụ thể.", "judge")
    assert store.add("luon kem so lieu cu the", "judge") is None          # same lesson without diacritics
    store.delete(0)
    assert store.list() == []
    assert store.add("Luôn kèm số liệu cụ thể!", "judge") is None         # the owner removed it: not learned again
    assert store.add("Luôn kèm số liệu cụ thể.", "feedback") is None
    assert store.add("Luôn kèm số liệu cụ thể.", "owner")                 # the owner may bring it back
    assert [i["text"] for i in store.list()] == ["Luôn kèm số liệu cụ thể."]
    store.add("Bài học khác", "judge")
    store.delete(1)
    assert len(store.list()) == 1 and "Bài học khác" not in store.prompt_text()


def fake_complete(score: int, lesson: str = ""):
    calls = []

    async def complete(prompt, brain, agent, source, actor, *a, **k):
        calls.append(source)
        if source == "judge":
            return True, json.dumps({"score": score, "notes": "Thiếu số liệu.", "lesson": lesson})
        return True, f"Báo cáo lần {calls.count('task')}"
    return complete, calls


def test_judge_low_score_retries_once_then_review(client, container):
    slug = make_agent(client, judge={"enabled": True, "min_score": 7, "retry": True})["slug"]
    task = container.tasks.create("Phân tích", "Phân tích đối thủ", container.settings.get("active_brain"), agent=slug)
    container.chat_service.complete, calls = fake_complete(4, "Luôn kèm số liệu cụ thể.")
    asyncio.run(container.dispatcher.run_task(task))
    t = container.tasks.get(task["id"])
    assert calls == ["task", "judge", "task", "judge"]
    assert t["status"] == "review" and t["score"] == 4 and t["attempts"] == 2 and t["result"] == "Báo cáo lần 2"
    lessons = client.get(f"/api/agents/{slug}/lessons").json()
    assert lessons == [{"id": 0, "text": "Luôn kèm số liệu cụ thể.", "source": "judge", "date": lessons[0]["date"]}]


def test_judge_pass_auto_approves(client, container):
    slug = make_agent(client, judge={"enabled": True, "min_score": 6, "auto_approve": True})["slug"]
    task = container.tasks.create("Viết", "Viết tóm tắt", container.settings.get("active_brain"), agent=slug)
    container.chat_service.complete, calls = fake_complete(9, "Không cần")
    asyncio.run(container.dispatcher.run_task(task))
    t = container.tasks.get(task["id"])
    assert t["status"] == "done" and t["score"] == 9 and calls == ["task", "judge"]
    assert client.get(f"/api/agents/{slug}/lessons").json() == []   # a good score teaches nothing


def test_judge_off_or_unreadable_leaves_task_in_review(client, container):
    slug = make_agent(client, judge={"enabled": False})["slug"]
    task = container.tasks.create("A", "B", container.settings.get("active_brain"), agent=slug)
    container.chat_service.complete, calls = fake_complete(2)
    asyncio.run(container.dispatcher.run_task(task))
    assert calls == ["task"] and container.tasks.get(task["id"])["status"] == "review"


def test_negative_reaction_teaches_the_agent(client, container):
    slug = make_agent(client)["slug"]
    sid = agent_chat(client, slug)
    turn(client, sid, "Tóm tắt báo cáo")
    answer = client.get(f"/api/chat/sessions/{sid}").json()["messages"][1]
    spawned = []
    container.agent_service.spawn = lambda coro: (spawned.append(coro), coro.close())
    client.put(f"/api/chat/sessions/{sid}/messages/{answer['id']}/reaction", json={"value": "angry",
                                                                                  "reasons": ["too_long"]})
    assert len(spawned) == 1

    async def complete(prompt, *a, **k):
        assert "Quá dài" in prompt and "Tóm tắt báo cáo" in prompt
        return True, '{"lesson": "Tóm tắt trong 3 câu."}'
    container.chat_service.complete = complete
    brain = container.settings.get("active_brain")
    item = asyncio.run(container.agent_service.learn_from_feedback(brain, slug, "Tóm tắt báo cáo", "dài...",
                                                                   {"value": "angry", "reasons": ["too_long"],
                                                                    "comment": ""}))
    assert item["source"] == "feedback"
    assert any(i["kind"] == "learn" for i in container.inbox.list())
