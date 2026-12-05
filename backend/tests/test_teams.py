"""Teams: plan, parallel steps, the lead's review with a retry, owner approval, redo, resume after a restart."""
from __future__ import annotations

import time

import pytest

from agentx.core.errors import AppError
from agentx.services.teams import clean_plan


def make_agents(client):
    for name, role in (("Lead", "Trưởng nhóm"), ("Writer", "Viết nội dung"), ("Checker", "Kiểm tra")):
        r = client.post("/api/agents", json={"name": name, "role": role, "prompt": f"Bạn là {name}."})
        assert r.status_code == 200, r.text


def make_team(client, **extra):
    body = {"name": "Content", "lead": "lead", "members": [{"agent": "writer", "duty": "viết"}, {"agent": "checker"}],
            **extra}
    r = client.post("/api/teams", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def wait(client, rid, statuses, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        run = client.get(f"/api/teams/runs/{rid}").json()
        if run["status"] in statuses:
            return run
        time.sleep(0.05)
    raise AssertionError(f"run {rid} stuck at {run['status']}: {run.get('error')}")


def test_team_job_plans_reviews_and_finishes(client):
    make_agents(client)
    team = make_team(client)
    assert team["members"][0]["agent"] == "lead"  # the lead is always a member
    assert team["review"] == {"enabled": True, "min_score": 7, "retries": 1}
    run = client.post("/api/teams/content/runs", json={"goal": "Viết bài giới thiệu sản phẩm"}).json()
    run = wait(client, run["id"], ("done", "review", "failed"))
    assert run["status"] == "done", run["error"]
    steps = run["steps"]
    assert [s["agent"] for s in steps] == ["lead", "writer", "checker"]
    assert steps[2]["after"] == [1, 2]
    # the demo reviewer gives 5 to a first attempt and 8 to a redo, so steps 1 and 2 were redone once with the
    # lead's notes (step 3 already sees redone work in its input, which the demo scores 8 straight away)
    assert all(s["status"] == "done" and s["score"] == 8 for s in steps)
    assert [s["attempts"] for s in steps] == [2, 2, 1] and steps[0]["review_note"]
    assert run["result"]
    listed = client.get("/api/teams/runs?team=content").json()
    assert listed[0]["steps_done"] == 3 and listed[0]["steps_total"] == 3
    runs = client.get("/api/agents/writer/runs").json()
    assert any(r["source"] == "team" for r in (runs["items"] if isinstance(runs, dict) else runs))


def test_weak_step_goes_to_owner_and_redo(client):
    make_agents(client)
    make_team(client, review={"enabled": True, "min_score": 7, "retries": 0})
    run = client.post("/api/teams/content/runs", json={"goal": "Viết thư"}).json()
    run = wait(client, run["id"], ("done", "review", "failed"))
    assert run["status"] == "review" and "chưa đạt" in run["note"]
    assert any(s["status"] == "weak" for s in run["steps"])
    # the owner asks for step 2 again: it and step 3 (which uses it) run again, then a new final result
    r = client.post(f"/api/teams/runs/{run['id']}/steps/2/redo", json={"note": "Ngắn hơn"})
    assert r.status_code == 200, r.text
    run = wait(client, run["id"], ("done", "review", "failed"))
    s2 = run["steps"][1]
    assert "Ngắn hơn" in s2["instructions"]
    assert client.post(f"/api/teams/runs/{run['id']}/accept").status_code in (200, 400)
    run = client.get(f"/api/teams/runs/{run['id']}").json()
    assert run["status"] == "done"


def test_plan_approval_and_edit(client):
    make_agents(client)
    make_team(client, approve_plan=True, review={"enabled": False})
    run = client.post("/api/teams/content/runs", json={"goal": "Lên kế hoạch tuần"}).json()
    run = wait(client, run["id"], ("approval",))
    assert len(run["steps"]) == 3 and all(s["status"] == "pending" for s in run["steps"])
    edited = [{"title": "Một bước", "agent": "writer", "instructions": "Làm tất cả", "after": [5]}]
    r = client.post(f"/api/teams/runs/{run['id']}/approve", json={"steps": edited})
    assert r.status_code == 200, r.text
    run = wait(client, run["id"], ("done", "failed"))
    assert run["status"] == "done"
    assert [s["agent"] for s in run["steps"]] == ["writer"] and run["steps"][0]["after"] == []  # bad "after" dropped
    assert run["result"] == run["steps"][0]["output"]  # one step: no extra final write-up
    assert client.post(f"/api/teams/runs/{run['id']}/approve", json={}).status_code == 400


def test_interrupted_run_resumes(client, container):
    make_agents(client)
    make_team(client, review={"enabled": False})
    run = client.post("/api/teams/content/runs", json={"goal": "Việc dài"}).json()
    wait(client, run["id"], ("done",))
    # pretend the server stopped while step 3 was running
    steps = container.team_runs.steps(run["id"])
    container.team_runs.update_step(steps[2]["id"], status="running", output="")
    container.team_runs.update(run["id"], status="running", result="")
    assert container.team_runs.mark_interrupted() == 1
    run = client.get(f"/api/teams/runs/{run['id']}").json()
    assert run["status"] == "interrupted" and run["steps"][2]["status"] == "pending"
    assert client.post(f"/api/teams/runs/{run['id']}/resume").status_code == 200
    run = wait(client, run["id"], ("done", "failed"))
    assert run["status"] == "done" and run["steps"][2]["output"] and run["steps"][0]["attempts"] == 1


def test_team_needs_a_known_lead(client):
    make_agents(client)
    assert client.post("/api/teams", json={"name": "X", "lead": ""}).status_code in (400, 422)
    make_team(client)
    client.delete("/api/agents/lead")
    r = client.post("/api/teams/content/runs", json={"goal": "x"})
    assert r.status_code == 400 and "Trưởng nhóm" in r.json()["detail"]


def test_clean_plan_is_safe():
    raw = {"steps": [{"title": "A", "agent": "ghost", "instructions": "a", "after": [1, 2]},
                     {"title": "B", "agent": "w", "instructions": "b", "after": [1, "x", 3]},
                     {"instructions": ""}, "junk",
                     {"title": "C", "agent": "w", "instructions": "c"}]}
    plan = clean_plan(raw, {"w", "lead"}, "lead", 2)
    assert plan == [{"title": "A", "instructions": "a", "agent": "lead", "after": []},
                    {"title": "B", "instructions": "b", "agent": "w", "after": [1]}]
    with pytest.raises(AppError):
        clean_plan({"steps": []}, {"w"}, "lead", 5)


def test_cancel_and_delete(client):
    make_agents(client)
    make_team(client, approve_plan=True)
    run = client.post("/api/teams/content/runs", json={"goal": "Hủy thử"}).json()
    wait(client, run["id"], ("approval",))
    assert client.post(f"/api/teams/runs/{run['id']}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/teams/runs/{run['id']}/approve", json={}).status_code == 400
    assert client.delete(f"/api/teams/runs/{run['id']}").status_code == 200
    assert client.get(f"/api/teams/runs/{run['id']}").status_code == 404
