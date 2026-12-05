"""Coding workspace: projects, files, checkpoints, git, AI turns on a project, terminals."""
from __future__ import annotations

import subprocess
import sys
import time

import pytest

from tests.conftest import read_sse


@pytest.fixture
def project(client, tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    (folder / "app.py").write_bytes(b"print('hi')\r\nx = 1\r\n")
    (folder / "node_modules").mkdir()
    (folder / "node_modules" / "dep.js").write_text("// dep", encoding="utf-8")
    r = client.post("/api/code/projects", json={"path": str(folder)})
    assert r.status_code == 200, r.text
    return {**r.json(), "folder": folder}


def test_register_refuses_bad_folders(client, tmp_path):
    assert client.post("/api/code/projects", json={"path": str(tmp_path / "nope")}).status_code == 400
    assert client.post("/api/code/projects", json={"path": tmp_path.anchor}).status_code == 400
    # registering the same folder twice gives the same project
    (tmp_path / "a").mkdir()
    one = client.post("/api/code/projects", json={"path": str(tmp_path / "a")}).json()
    two = client.post("/api/code/projects", json={"path": str(tmp_path / "a")}).json()
    assert one["id"] == two["id"]


def test_create_new_project_under_data(client, container):
    p = client.post("/api/code/projects/new", json={"name": "Shop web"}).json()
    assert p["name"] == "Shop web" and p["path"].endswith("Shop-web")
    assert (container.code.home / "Shop-web" / "README.md").exists()


def test_files_stay_inside_and_keep_line_endings(client, project):
    pid = project["id"]
    tree = client.get(f"/api/code/projects/{pid}/tree").json()
    assert [t["name"] for t in tree] == ["node_modules", "app.py"] and tree[0]["heavy"]
    f = client.get(f"/api/code/projects/{pid}/file", params={"path": "app.py"}).json()
    assert f["eol"] == "crlf" and f["content"] == "print('hi')\nx = 1\n" and f["language"] == "python"
    r = client.put(f"/api/code/projects/{pid}/file", json={"path": "app.py", "content": "x = 2\n", "version": f["version"]})
    assert r.status_code == 200
    assert (project["folder"] / "app.py").read_bytes() == b"x = 2\r\n"
    # the old version is stale now: a second editor gets a conflict instead of overwriting
    stale = client.put(f"/api/code/projects/{pid}/file", json={"path": "app.py", "content": "y\n", "version": f["version"]})
    assert stale.status_code == 409
    for bad in ("../outside.txt", "..\\outside.txt", "a/../../outside.txt", ".git/config"):
        assert client.put(f"/api/code/projects/{pid}/file", json={"path": bad, "content": "x"}).status_code == 400, bad
    assert not (project["folder"].parent / "outside.txt").exists()
    hits = client.get(f"/api/code/projects/{pid}/search", params={"q": "X = 2"}).json()
    assert hits == [{"path": "app.py", "line": 1, "text": "x = 2"}]


def test_delete_is_undoable_through_checkpoints(client, project):
    pid = project["id"]
    assert client.post(f"/api/code/projects/{pid}/delete", json={"path": "app.py"}).status_code == 200
    assert not (project["folder"] / "app.py").exists()
    cps = client.get(f"/api/code/projects/{pid}/checkpoints").json()
    assert cps[0]["label"].startswith("Trước khi xoá")
    assert all("node_modules" not in c["path"] for c in client.get(
        f"/api/code/projects/{pid}/checkpoints/{cps[0]['id']}/changes").json())
    r = client.post(f"/api/code/projects/{pid}/checkpoints/{cps[0]['id']}/restore", json={"paths": ["app.py"]})
    assert r.status_code == 200
    assert (project["folder"] / "app.py").read_bytes() == b"print('hi')\r\nx = 1\r\n"


def test_git_status_commit_and_discard(client, project):
    pid = project["id"]
    assert client.get(f"/api/code/projects/{pid}/git").json() == {"repo": False}
    st = client.post(f"/api/code/projects/{pid}/git/init").json()
    assert st["repo"] and st["branch"] == "main"
    kinds = {f["path"]: f["kind"] for f in st["files"]}
    assert kinds["app.py"] == "untracked"
    assert client.post(f"/api/code/projects/{pid}/git/commit", json={"message": "first"}).status_code == 200
    assert client.get(f"/api/code/projects/{pid}/git").json()["files"] == []
    (project["folder"] / "app.py").write_text("changed\n", encoding="utf-8")
    (project["folder"] / "new.txt").write_text("n", encoding="utf-8")
    d = client.get(f"/api/code/projects/{pid}/git/diff", params={"path": "app.py"}).json()
    assert d["before"] == "print('hi')\nx = 1\n" and d["after"] == "changed\n"
    client.post(f"/api/code/projects/{pid}/git/discard", json={"paths": ["app.py", "new.txt"]})
    assert client.get(f"/api/code/projects/{pid}/git").json()["files"] == []
    assert not (project["folder"] / "new.txt").exists()
    assert client.get(f"/api/code/projects/{pid}/git/log").json()[0]["subject"] == "first"


def test_ai_turn_on_a_project_is_checkpointed_and_reported(client, project, monkeypatch):
    seen = {}

    class Coder:
        agentic = False
        provider, model = "demo", "demo"

        def __init__(self):
            self.round = 0

        async def step(self, system, messages, tools):
            seen["system"] = system
            seen["tools"] = {t.name for t in tools}
            self.round += 1
            if self.round == 1:
                yield {"type": "tool_call", "id": "1", "name": "code_read", "args": {"path": "app.py"}}
            elif self.round == 2:
                yield {"type": "tool_call", "id": "2", "name": "code_edit",
                       "args": {"path": "app.py", "old_text": "x = 1", "new_text": "x = 42"}}
            else:
                yield {"type": "text", "text": "Đã đổi x thành 42."}

    coder = Coder()
    monkeypatch.setattr("agentx.services.chat.build_engine", lambda *a, **k: coder)
    sid = client.post("/api/chat/sessions", json={"project_id": project["id"]}).json()["id"]
    run = client.post(f"/api/chat/sessions/{sid}/messages", json={"text": "Đổi x thành 42"}).json()
    events = read_sse(client, f"/api/chat/runs/{run['run_id']}/events")
    assert "CODING PROJECT" in seen["system"] and "code_edit" in seen["tools"]
    assert (project["folder"] / "app.py").read_bytes() == b"print('hi')\r\nx = 42\r\n"
    change = next(e for e in events if e["type"] == "code_changes")
    assert change["files"][0]["path"] == "app.py" and change["count"] == 1
    msg = client.get(f"/api/chat/sessions/{sid}").json()["messages"][-1]
    assert msg["meta"]["code"]["checkpoint"] == change["checkpoint"]
    # undo the turn: put back exactly the files it changed
    client.post(f"/api/code/projects/{project['id']}/checkpoints/{change['checkpoint']}/restore",
                json={"paths": ["app.py"]})
    assert (project["folder"] / "app.py").read_bytes() == b"print('hi')\r\nx = 1\r\n"


def test_code_tools_hidden_without_a_project(client, monkeypatch):
    seen = {}

    class Spy:
        agentic = False
        provider, model = "demo", "demo"

        async def step(self, system, messages, tools):
            seen["tools"] = {t.name for t in tools}
            yield {"type": "text", "text": "ok"}

    monkeypatch.setattr("agentx.services.chat.build_engine", lambda *a, **k: Spy())
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    run = client.post(f"/api/chat/sessions/{sid}/messages", json={"text": "hi"}).json()
    read_sse(client, f"/api/chat/runs/{run['run_id']}/events")
    assert not any(n.startswith("code_") for n in seen["tools"])


def test_cli_engine_runs_in_the_project_folder(client, project, monkeypatch):
    seen = {}

    class Cli:
        agentic = True
        provider, model = "codex-cli", "x"

        async def run(self, req):
            seen["cwd"], seen["read_only"] = req.cwd, req.read_only
            (project["folder"] / "made.txt").write_text("new", encoding="utf-8")
            yield {"type": "text", "text": "done"}

    monkeypatch.setattr("agentx.services.chat.build_engine", lambda *a, **k: Cli())
    sid = client.post("/api/chat/sessions", json={"project_id": project["id"]}).json()["id"]
    run = client.post(f"/api/chat/sessions/{sid}/messages", json={"text": "make a file", "mode": "suggest"}).json()
    events = read_sse(client, f"/api/chat/runs/{run['run_id']}/events")
    assert seen == {"cwd": str(project["folder"]), "read_only": True}
    assert [f["path"] for f in next(e for e in events if e["type"] == "code_changes")["files"]] == ["made.txt"]


def test_code_edit_needs_a_unique_passage_and_write_needs_a_read(container, project):
    import asyncio

    from agentx.tools.registry import ToolContext

    ctx = ToolContext(brain="x", actor="t", mode="auto", extra={"project_path": str(project["folder"])})
    call = lambda n, a: asyncio.run(container.tools.call(ctx, n, a))  # noqa: E731
    (project["folder"] / "dup.py").write_text("a = 1\na = 1\n", encoding="utf-8")
    ok, out = call("code_edit", {"path": "dup.py", "old_text": "a = 1", "new_text": "b"})
    assert not ok and "2 times" in out
    ok, out = call("code_write", {"path": "dup.py", "content": "z"})
    assert not ok and "not read" in out
    ok, _ = call("code_read", {"path": "dup.py"})
    ok, out = call("code_write", {"path": "dup.py", "content": "z"})
    assert ok
    ok, out = call("code_read", {"path": "../../etc"})
    assert not ok
    ok, out = call("code_run", {"command": "echo hi"})
    assert not ok and "Permission denied" in out  # danger level needs Full access
    ctx.mode = "full"
    ok, out = call("code_run", {"command": "echo hi"})
    assert ok and out.startswith("exit 0") and "hi" in out
    ok, out = call("code_run", {"command": "rm -rf / "})
    assert not ok and "blocked" in out


@pytest.mark.skipif(sys.platform != "win32" and not hasattr(__import__("os"), "openpty"), reason="no pty")
def test_terminal_runs_in_the_project_and_replays(client, project):
    pid = project["id"]
    term = client.post(f"/api/code/projects/{pid}/terminals").json()
    try:
        with client.websocket_connect(f"/api/code/terminals/{term['id']}/ws") as ws:
            assert ws.receive_json()["type"] == "hello"
            ws.send_json({"type": "in", "data": "echo marker-$((6*7))\r" if sys.platform != "win32"
                          else "echo ('marker-' + 6*7)\r"})
            out, deadline = "", time.time() + 20
            while "marker-42" not in out and time.time() < deadline:
                msg = ws.receive_json()
                out += msg.get("data", "")
            assert "marker-42" in out
        assert client.get(f"/api/code/projects/{pid}/terminals").json()[0]["id"] == term["id"]
        # a page that comes back gets the output again
        with client.websocket_connect(f"/api/code/terminals/{term['id']}/ws") as ws:
            ws.receive_json()
            assert "marker-42" in ws.receive_json()["data"]
        # another site may not open the socket
        with pytest.raises(Exception):
            with client.websocket_connect(f"/api/code/terminals/{term['id']}/ws",
                                          headers={"origin": "https://evil.example"}) as ws:
                ws.receive_json()
    finally:
        client.delete(f"/api/code/terminals/{term['id']}")


def test_forget_keeps_the_folder(client, project, container):
    pid = project["id"]
    client.post(f"/api/code/projects/{pid}/checkpoints", json={"label": "x"})
    sid = client.post("/api/chat/sessions", json={"project_id": pid}).json()["id"]
    assert client.delete(f"/api/code/projects/{pid}").status_code == 200
    assert (project["folder"] / "app.py").exists()
    assert not (container.config.data_dir / "checkpoints" / f"{pid}.git").exists()
    assert client.get(f"/api/chat/sessions/{sid}").json()["project_id"] is None


def test_github_token_is_checked_and_stored_encrypted(client, container, monkeypatch):
    async def fake_me(self):
        assert self.token == "ghp_" + "x" * 30
        return {"login": "octo", "name": "Octo", "avatar": ""}

    monkeypatch.setattr("agentx.code.github.GitHub.me", fake_me)
    r = client.put("/api/code/github", json={"token": "ghp_" + "x" * 30})
    assert r.json() == {"connected": True, "login": "octo", "name": "Octo"}
    raw = container.db.one("SELECT value FROM kv WHERE key='github'")["value"]
    assert "ghp_" not in raw
    from agentx.code.gitops import auth_args
    assert auth_args("tok", "https://gitlab.com/a/b") == []
    assert "extraheader" in auth_args("tok", "https://github.com/a/b")[1]
    assert subprocess.run(["git", "--version"], capture_output=True).returncode == 0
