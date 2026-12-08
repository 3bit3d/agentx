"""Several plan accounts for one CLI: a used-up account hands the turn to the next one."""
import asyncio
import time

from agentx.engines import providers
from agentx.engines.base import EngineError
from agentx.services.plan_accounts import split_resume, tag_resume


class FakeCli:
    """Stands in for Claude Code: the main account is used up, the extra one answers."""
    agentic = True
    calls: list = []

    def __init__(self, *a, **k):
        self.env = {}

    async def run(self, req):
        home = self.env.get("CLAUDE_CONFIG_DIR", "")
        FakeCli.calls.append((home, req.resume_id, req.prompt))
        if not home:
            reset = int(time.time()) + 7200
            yield {"type": "text", "text": "Claude AI usage limit reached|%d" % reset}
            raise EngineError("Claude AI usage limit reached|%d" % reset)
        yield {"type": "session", "engine_session_id": "s-extra"}
        yield {"type": "text", "text": "Xin chào từ tài khoản phụ"}


def test_accounts_and_failover(client, container, monkeypatch):
    FakeCli.calls = []
    monkeypatch.setattr(providers, "ClaudeCodeEngine", FakeCli)
    container.settings.set("model.main", {"provider": "claude-cli", "model": "sonnet"})
    acc = client.post("/api/models/providers/claude-cli/accounts", json={"name": "Gói phụ"}).json()
    assert acc["id"] == "goi-phu"
    accs = container.plan_accounts.accounts("claude-cli")
    assert [a["id"] for a in accs] == ["main", acc["id"]] and accs[1]["home"].endswith(acc["id"])

    sid = client.post("/api/chat/sessions", json={}).json()["id"]

    async def turn(text):
        return [ev async for ev in container.chat_service.stream_turn(sid, text, "auto")]

    events = asyncio.run(turn("chào"))
    texts = "".join(e["text"] for e in events if e["type"] == "text")
    assert texts == "Xin chào từ tài khoản phụ" and not [e for e in events if e["type"] == "error"]
    assert [c[0] != "" for c in FakeCli.calls] == [False, True]
    main = container.plan_accounts.accounts("claude-cli")[0]
    assert time.time() + 7100 < main["resting_until"] < time.time() + 7400  # rests until the reset the error gave

    # the next turn goes straight to the extra account and resumes its own session there
    asyncio.run(turn("tiếp"))
    assert FakeCli.calls[-1][0] and FakeCli.calls[-1][1] == "s-extra" and len(FakeCli.calls) == 3

    assert client.delete(f"/api/models/providers/claude-cli/accounts/{acc['id']}").status_code == 200
    assert [a["id"] for a in container.plan_accounts.accounts("claude-cli")] == ["main"]
    assert client.delete("/api/models/providers/claude-cli/accounts/main").status_code == 400


def test_resume_tag():
    assert tag_resume("main", "abc") == "abc" and split_resume("abc") == ("main", "abc")
    assert split_resume(tag_resume("phu", "abc")) == ("phu", "abc")
