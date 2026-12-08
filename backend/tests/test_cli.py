"""The agentx command: signs in with the local key, asks, queues work."""
import argparse
import io

import pytest

from agentx import cli
from agentx.api import deps


@pytest.fixture
def cl(client, container, monkeypatch):
    monkeypatch.setattr(deps, "is_local", lambda request: True)
    c = cli.Client("http://testserver", container.cli_token)
    client.headers["Authorization"] = f"Bearer {container.cli_token}"
    client.cookies.clear()
    client.base_url = "http://testserver/api"
    c.http = client
    return c


def test_key_is_kept_and_only_works_from_this_machine(client, container, monkeypatch, app):
    assert len(container.cli_token) >= 32
    assert (container.config.data_dir / "cli-token").read_text() == container.cli_token
    assert container._cli_token() == container.cli_token  # the same key after a restart
    client.cookies.clear()
    r = client.get("/api/tasks", headers={"Authorization": f"Bearer {container.cli_token}"})
    assert r.status_code == 401  # the test client is not this machine
    monkeypatch.setattr(deps, "is_local", lambda request: True)
    assert client.get("/api/tasks", headers={"Authorization": f"Bearer {container.cli_token}"}).status_code == 200
    assert client.get("/api/tasks", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_ask_streams_the_answer(cl):
    out = io.StringIO()
    args = argparse.Namespace(text=["xin", "chào"], agent=None, mode="suggest", chat=None, stdin=False, verbose=False)
    assert cli.ask(cl, args, out) == 0
    assert out.getvalue().strip()  # the demo model answered
    sessions = cl.call("GET", "/chat/sessions")
    assert any(s["title"] == "xin chào" for s in (sessions["items"] if isinstance(sessions, dict) else sessions))


def test_task_and_lists(cl, capsys, monkeypatch):
    monkeypatch.setattr(cli, "Client", lambda url, token: cl)
    monkeypatch.setattr(cli, "_token", lambda settings: "x")
    assert cli.main(["task", "Báo cáo tuần", "Tổng hợp doanh thu"]) == 0
    assert "Đã giao việc #" in capsys.readouterr().out
    assert cli.main(["tasks"]) == 0 and "Báo cáo tuần" in capsys.readouterr().out
    assert cli.main(["agents"]) == 0 and "assistant" in capsys.readouterr().out
