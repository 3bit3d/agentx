"""Verified self-improvement: cases, experiment loop, held-out verdict, apply and revert."""
from __future__ import annotations

import time

import pytest

from agentx.services import improve


@pytest.fixture
def agent(client):
    r = client.post("/api/agents", json={"name": "Viết bài", "role": "Viết", "prompt": "Viết ngắn gọn."})
    assert r.status_code == 200, r.text
    return r.json()["slug"]


def fake_model(container, monkeypatch, good_marker="BẢN MỚI", propose="Viết ngắn gọn. BẢN MỚI: luôn có tiêu đề."):
    seen = {"improve_prompts": []}

    async def complete(prompt, brain, agent, source, actor, mode="auto", background=False, use_tools=True,
                       system_override=""):
        if prompt.startswith("You grade one answer"):
            n = prompt.count("\n", prompt.index("## Criteria"))  # one line per criterion, roughly
            ok = "ĐẠT" in prompt.split("## Answer", 1)[1].split("## Criteria", 1)[0]
            k = len([ln for ln in prompt.split("## Criteria", 1)[1].splitlines() if ln[:1].isdigit()])
            return True, '{"checks": [%s], "note": ""}' % ", ".join(["true" if ok else "false"] * max(1, k or n))
        if prompt.startswith("You improve"):
            seen["improve_prompts"].append(prompt)
            return True, f"<new_text>\n{propose}\n</new_text>\n<change>Thêm tiêu đề.</change>"
        # an answer to a test case: passes only with the improved instructions
        return True, "ĐẠT" if good_marker in system_override else "chưa"
    monkeypatch.setattr(container.chat_service, "complete", complete)
    return seen


def prompt_of(container, slug):
    from agentx.brain.knowledge import AgentStore
    return AgentStore(container.brains.get(container.settings.get("active_brain"))).get(slug)["prompt"]


def wait_done(client, eid):
    for _ in range(200):
        e = client.get(f"/api/improve/experiments/{eid}").json()
        if e["status"] != "running":
            return e
        time.sleep(0.02)
    raise AssertionError("experiment did not finish")


def make_cases(client, agent, n=9):
    cases = [{"prompt": f"Yêu cầu số {i}", "criteria": ["Có tiêu đề", "Ngắn gọn"]} for i in range(n)]
    r = client.put(f"/api/improve/cases/agent/{agent}", json={"cases": cases})
    assert r.status_code == 200, r.text
    return r.json()


def test_cases_need_criteria_and_are_stored_in_the_brain(client, container, agent):
    assert client.put(f"/api/improve/cases/agent/{agent}", json={"cases": [{"prompt": "x", "criteria": []}]}).status_code == 400
    saved = make_cases(client, agent, 4)
    assert len(saved) == 4 and all(c["id"] for c in saved)
    vault = container.brains.get(container.settings.get("active_brain"))
    assert vault.exists(f"evals/agent-{agent}.json")
    t = next(x for x in client.get("/api/improve/targets").json() if x["slug"] == agent)
    assert t["cases"] == 4


def test_experiment_improves_then_apply_and_revert(client, container, agent, monkeypatch):
    seen = fake_model(container, monkeypatch)
    cases = make_cases(client, agent)
    practice, held = improve.split_cases(cases)
    assert held and set(practice).isdisjoint(held)

    with client:
        e = client.post("/api/improve/experiments", json={"kind": "agent", "slug": agent}).json()
        e = wait_done(client, e["id"])
    assert e["status"] == "done" and e["verdict"] == "better", e
    assert e["base_score"] == 0 and e["cand_score"] == 1
    # the improver never saw a held-out request
    prompt = seen["improve_prompts"][0]
    held_prompts = [c["prompt"] for c in cases if c["id"] in held]
    assert not any(p + "\n" in prompt for p in held_prompts)

    # nothing changed until Apply
    assert "BẢN MỚI" not in prompt_of(container, agent)
    client.post(f"/api/improve/experiments/{e['id']}/apply")
    assert "BẢN MỚI" in prompt_of(container, agent)
    r = client.post(f"/api/improve/experiments/{e['id']}/revert", json={})
    assert r.json()["status"] == "reverted"
    assert prompt_of(container, agent).strip() == "Viết ngắn gọn."


def test_apply_refuses_when_edited_meanwhile_and_worse_is_never_applied(client, container, agent, monkeypatch):
    fake_model(container, monkeypatch)
    make_cases(client, agent)
    with client:
        e = wait_done(client, client.post("/api/improve/experiments", json={"kind": "agent", "slug": agent}).json()["id"])
    client.post("/api/agents", json={"slug": agent, "name": "Viết bài", "role": "Viết", "prompt": "Owner sửa tay."})
    r = client.post(f"/api/improve/experiments/{e['id']}/apply")
    assert r.status_code == 409

    results = [{"id": "a", "base": 1.0, "cand": 0.5}, {"id": "b", "base": 0.0, "cand": 1.0}]
    assert improve.verdict(results, ["a", "b"])[0] == "worse"  # a case that used to pass now fails
    container.db.execute("UPDATE experiments SET verdict='worse', status='done' WHERE id=?", (e["id"],))
    assert client.post(f"/api/improve/experiments/{e['id']}/apply").status_code == 400


def test_nothing_to_fix_when_everything_passes(client, container, agent, monkeypatch):
    fake_model(container, monkeypatch, good_marker="Viết ngắn gọn")
    make_cases(client, agent, 4)
    with client:
        e = wait_done(client, client.post("/api/improve/experiments", json={"kind": "agent", "slug": agent}).json()["id"])
    assert e["verdict"] == "nothing" and not e["candidate_text"]


def test_one_experiment_at_a_time(client, container, agent):
    make_cases(client, agent, 4)
    container.db.execute("INSERT INTO experiments(brain, kind, target, base_text, base_hash, created_at, status) "
                         "VALUES('x','agent','y','t','h',0,'running')")
    r = client.post("/api/improve/experiments", json={"kind": "agent", "slug": agent})
    assert r.status_code == 400 and "Đang có" in r.json()["detail"]


def test_too_few_cases(client, agent):
    make_cases(client, agent, 2)
    r = client.post("/api/improve/experiments", json={"kind": "agent", "slug": agent})
    assert r.status_code == 400


def test_delete_experiment_but_not_a_running_one(client, container):
    container.db.execute("INSERT INTO experiments(brain, kind, target, base_text, base_hash, created_at, status) "
                         "VALUES('x','agent','y','t','h',0,'running')")
    done = container.db.execute("INSERT INTO experiments(brain, kind, target, base_text, base_hash, created_at, status) "
                                "VALUES('x','agent','y','t','h',0,'reverted')")
    running = container.db.one("SELECT id FROM experiments WHERE status='running'")["id"]
    assert client.delete(f"/api/improve/experiments/{running}").status_code == 400
    assert client.delete(f"/api/improve/experiments/{done}").status_code == 200
    assert client.get(f"/api/improve/experiments/{done}").status_code == 404
    assert client.delete("/api/improve/experiments/99999").status_code == 404
