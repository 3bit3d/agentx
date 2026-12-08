"""Separate branch folders (git worktrees) and watching a pull request's CI: notify, fix, merge."""
import asyncio
import subprocess
from pathlib import Path

import pytest

from agentx.services import chat as chat_mod
from agentx.services import pr_watch as pw

ID = ["-c", "user.name=T", "-c", "user.email=t@x"]


def sh(*args, cwd):
    return subprocess.run(["git", *ID, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    sh("init", "-q", "-b", "main", cwd=root)
    (root / "a.txt").write_text("one\n", encoding="utf-8")
    sh("add", "-A", cwd=root)
    sh("commit", "-qm", "first", cwd=root)
    return root


def test_worktree_lifecycle(client, container, repo):
    pid = client.post("/api/code/projects", json={"path": str(repo)}).json()["id"]
    r = client.post(f"/api/code/projects/{pid}/worktrees", json={"name": "Sửa trang chủ"})
    assert r.status_code == 200, r.text
    wt = r.json()
    assert wt["parent"] == pid and Path(wt["path"]).is_dir()
    branch = client.get(f"/api/code/projects/{wt['id']}/git").json()["branch"]
    assert branch.startswith("agentx/sua-trang-chu-")
    assert [p["id"] for p in client.get(f"/api/code/projects/{pid}/worktrees").json()] == [wt["id"]]
    # a branch of a branch is refused
    assert client.post(f"/api/code/projects/{wt['id']}/worktrees", json={}).status_code == 400

    # work happens in the separate folder; the main folder is untouched until the merge
    (Path(wt["path"]) / "b.txt").write_text("new\n", encoding="utf-8")
    assert not (repo / "b.txt").exists()
    r = client.post(f"/api/code/projects/{wt['id']}/worktree/merge")
    assert r.status_code == 200, r.text
    assert r.json() == {"branch": branch, "into": "main"}
    assert (repo / "b.txt").read_text(encoding="utf-8") == "new\n"

    # uncommitted work blocks deleting, unless forced
    (Path(wt["path"]) / "c.txt").write_text("draft\n", encoding="utf-8")
    r = client.delete(f"/api/code/projects/{wt['id']}/worktree")
    assert r.status_code == 409 and "chưa commit" in r.json()["detail"]
    assert client.delete(f"/api/code/projects/{wt['id']}/worktree", params={"force": True}).status_code == 200
    assert not Path(wt["path"]).exists()
    assert branch in sh("branch", "--list", cwd=repo)  # the branch and its commits stay
    assert all(p["id"] != wt["id"] for p in client.get("/api/code/projects").json())


def test_merge_conflict_is_undone(client, repo):
    pid = client.post("/api/code/projects", json={"path": str(repo)}).json()["id"]
    wt = client.post(f"/api/code/projects/{pid}/worktrees", json={}).json()
    (Path(wt["path"]) / "a.txt").write_text("branch\n", encoding="utf-8")
    (repo / "a.txt").write_text("main\n", encoding="utf-8")
    sh("commit", "-qam", "main change", cwd=repo)
    r = client.post(f"/api/code/projects/{wt['id']}/worktree/merge")
    assert r.status_code == 400 and "xung đột" in r.json()["detail"]
    assert (repo / "a.txt").read_text(encoding="utf-8") == "main\n"
    assert not (repo / ".git" / "MERGE_HEAD").exists()


class FakeGitHub:
    def __init__(self):
        self.state = "failure"
        self.pr = {"number": 7, "title": "Thêm giỏ hàng", "url": "https://github.com/me/app/pull/7", "state": "open",
                   "merged": False, "draft": False, "mergeable": True, "mergeable_state": "clean", "head": "feature",
                   "head_sha": "abc", "base": "main", "same_repo": True}
        self.merged = []

    async def pull(self, owner, name, number):
        return dict(self.pr)

    async def checks(self, owner, name, sha):
        return {"state": self.state, "checks": [{"id": 11, "name": "test", "url": "u", "app": "github-actions",
                                                  "state": self.state}]}

    async def job_log(self, owner, name, job_id, tail=6000):
        return "FAILED tests/test_cart.py::test_total - assert 3 == 4"

    async def merge(self, owner, name, number, sha, method="squash"):
        self.merged.append((number, sha, method))
        self.pr["merged"] = True
        return {"merged": True, "sha": "m1", "message": ""}


@pytest.fixture
def github(container, monkeypatch, repo):
    fake = FakeGitHub()
    container.settings.set("github", {"token": "t", "login": "me"})
    monkeypatch.setattr(container.code, "gh", lambda: fake)
    sh("remote", "add", "origin", "https://github.com/me/app.git", cwd=repo)
    return fake


def test_watch_notifies_fixes_and_merges(client, container, github, repo, monkeypatch):
    pid = client.post("/api/code/projects", json={"path": str(repo)}).json()["id"]
    fixes, merges = [], []

    async def fake_fix(self, wid, pr, ci):
        self._update(wid, fixed_sha=pr["head_sha"])  # as the real one does first, so a red CI is fixed once
        fixes.append((wid, pr["head_sha"]))

    async def fake_merge(self, wid, pr):
        merges.append(wid)

    monkeypatch.setattr(pw.PrWatch, "fix", fake_fix)
    monkeypatch.setattr(pw.PrWatch, "merge", fake_merge)

    r = client.post(f"/api/code/projects/{pid}/watches", json={"number": 7, "auto_fix": True, "auto_merge": True})
    assert r.status_code == 200, r.text
    w = r.json()
    assert w["state"] == "failure" and w["repo"] == "me/app"

    async def settle():
        await container.pr_watch.check(w["id"])
        for _ in range(50):
            if not container.pr_watch.busy:
                return
            await asyncio.sleep(0.01)

    asyncio.run(settle())
    assert fixes == [(w["id"], "abc")]
    github.state = "success"
    asyncio.run(settle())
    assert merges == [w["id"]]
    titles = [i["title"] for i in container.inbox.list()]
    assert any("CI đã xanh" in tt for tt in titles)

    # a PR from a fork cannot be pushed to
    github.state, github.pr["same_repo"] = "failure", False
    container.pr_watch._update(w["id"], fixed_sha="")
    asyncio.run(settle())
    assert len(fixes) == 1 and "fork" in container.pr_watch._row(w["id"])["note"]

    # merged on GitHub: the watch ends
    github.pr["merged"] = True
    asyncio.run(settle())
    assert client.get(f"/api/code/projects/{pid}/watches").json() == []


def test_real_fix_pushes_to_the_branch(client, container, github, repo, tmp_path, monkeypatch):
    """The fix runs a chat turn in a folder on the PR branch, then pushes what the AI committed."""
    bare = tmp_path / "remote.git"
    sh("init", "-q", "--bare", str(bare), cwd=tmp_path)
    sh("checkout", "-qb", "feature", cwd=repo)
    (repo / "cart.py").write_text("def total(): return 3\n", encoding="utf-8")
    sh("add", "-A", cwd=repo)
    sh("commit", "-qm", "cart", cwd=repo)
    sh("push", "-q", str(bare), "feature", "main", cwd=repo)
    sh("checkout", "-q", "main", cwd=repo)
    pid = client.post("/api/code/projects", json={"path": str(repo)}).json()["id"]
    w = client.post(f"/api/code/projects/{pid}/watches", json={"number": 7}).json()
    sh("remote", "set-url", "origin", str(bare), cwd=repo)  # pushes go to the local stand-in for GitHub

    prompts = []

    async def fake_execute(self, **kw):
        prompts.append(kw["prompt"])
        folder = Path(kw["project"]["path"])
        (folder / "cart.py").write_text("def total(): return 4\n", encoding="utf-8")
        sh("commit", "-qam", "Fix total", cwd=folder)
        yield {"type": "start", "provider": "demo", "model": "x", "agent": None}
        yield {"type": "final", "text": "Đã sửa", "usage": None, "provider": "demo", "model": "x"}

    monkeypatch.setattr(chat_mod.ChatService, "_execute", fake_execute)
    ci = asyncio.run(github.checks("me", "app", "abc"))
    asyncio.run(container.pr_watch.fix(w["id"], github.pr, ci))
    assert "test_cart.py::test_total" in prompts[0] and "branch feature" in prompts[0]
    assert sh("log", "-1", "--format=%s", "feature", cwd=bare) == "Fix total"
    row = container.pr_watch._row(w["id"])
    assert row["fixes"] == 1 and row["fixed_sha"] == "abc" and row["chat"]
    assert container.chat.get_session(row["chat"])["title"] == "Sửa CI · PR #7"
    assert not (repo / "cart.py").exists()  # the main folder stayed on main, untouched
