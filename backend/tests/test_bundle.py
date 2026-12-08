"""Agents and teams exported to one file and imported back, here or on another machine."""
from agentx.brain.knowledge import AgentStore, LessonStore, TeamStore


def _setup(client, container):
    vault = container.brains.get(container.settings.get("active_brain"))
    vault.write("skills/viet-bai/SKILL.md", "---\nname: Viết bài\ndescription: viết bài blog\n---\nCách viết.\n")
    vault.write_bytes("agents/avatars/an.png", b"\x89PNG fake")
    for slug, name in (("an", "An"), ("binh", "Bình")):
        r = client.post("/api/agents", json={"slug": slug, "name": name, "role": "viết", "prompt": f"Bạn là {name}",
                                             "skills": ["viet-bai"],
                                             "avatar": "agents/avatars/an.png" if slug == "an" else "🦊"})
        assert r.status_code == 200, r.text
    client.post("/api/agents/an/lessons", json={"text": "Luôn ghi nguồn"})
    r = client.post("/api/teams", json={"slug": "noi-dung", "name": "Nội dung", "lead": "an",
                                        "members": [{"agent": "binh", "duty": "soát lỗi"}]})
    assert r.status_code == 200, r.text
    return vault


def test_export_team_brings_its_agents(client, container):
    _setup(client, container)
    r = client.get("/api/agents/export?agents=&teams=noi-dung")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert [a["slug"] for a in data["agents"]] == ["an", "binh"] and data["teams"][0]["lead"] == "an"
    assert data["agents"][0]["avatar_data"] and data["agents"][0]["lessons"][0]["text"] == "Luôn ghi nguồn"
    assert data["skills"][0]["slug"] == "viet-bai"


def test_import_adds_copies_then_replaces(client, container):
    vault = _setup(client, container)
    data = client.get("/api/agents/export?agents=an,binh").json()

    r = client.post("/api/agents/import", json={"bundle": data})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["agents"] == ["an-2", "binh-2"] and rep["teams"] == ["noi-dung-2"] and rep["skills"] == []
    team = TeamStore(vault).get("noi-dung-2")
    assert team["lead"] == "an-2" and {m["agent"] for m in team["members"]} == {"an-2", "binh-2"}
    copy = AgentStore(vault).get("an-2")
    assert copy["name"] == "An (2)" and TeamStore(vault).get("noi-dung")["name"] == "Nội dung"
    assert team["name"] == "Nội dung (2)" and copy["prompt"] == "Bạn là An" and copy["avatar"].startswith("agents/avatars/an-2")
    assert vault.resolve(copy["avatar"]).read_bytes() == b"\x89PNG fake"
    assert LessonStore(vault, "an-2").list()[0]["text"] == "Luôn ghi nguồn"
    assert AgentStore(vault).get("binh-2")["avatar"] == "🦊"

    data["agents"][0]["prompt"] = "Bản mới"
    rep = client.post("/api/agents/import", json={"bundle": data, "replace": True}).json()
    assert rep["replaced"] == ["an", "binh"] and AgentStore(vault).get("an")["prompt"] == "Bản mới"
    assert AgentStore(vault).get("an")["name"] == "An"
    assert len(LessonStore(vault, "an").list()) == 1  # replaced, not doubled


def test_import_into_an_empty_brain_and_bad_files(client, container):
    vault = _setup(client, container)
    data = client.get("/api/agents/export?agents=an,binh").json()
    container.brains.create("khac")
    rep = client.post("/api/agents/import?brain=khac", json={"bundle": data}).json()
    other = container.brains.get("khac")
    assert rep["agents"] == ["an", "binh"] and rep["skills"] == ["viet-bai"] and not rep["skills_missing"]
    assert other.exists("skills/viet-bai/SKILL.md") and TeamStore(other).get("noi-dung")["lead"] == "an"

    assert client.post("/api/agents/import", json={"bundle": {"agents": []}}).status_code == 400
    evil = {**data, "skills": [{"slug": "x", "files": {"SKILL.md": "", "../../evil.txt": "aGk="}}]}
    client.post("/api/agents/import", json={"bundle": evil})
    assert not vault.resolve("evil.txt").exists()
