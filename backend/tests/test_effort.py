"""Thinking effort: mapped to what each provider accepts, and sent the way each one expects."""
from agentx.engines.anthropic_api import AnthropicEngine
from agentx.engines.cli import ClaudeCodeEngine, CodexEngine
from agentx.engines.openai_compat import OpenAICompatEngine
from agentx.engines.providers import build_engine, effort_for


def test_effort_is_clamped_to_what_the_provider_accepts():
    assert effort_for("claude-cli", "max") == "max"
    assert effort_for("codex-cli", "max") == "xhigh"
    assert effort_for("openai", "xhigh") == "high"
    assert effort_for("openrouter", "low") == "low"
    assert effort_for("groq", "high") == ""      # no such setting there: nothing is sent
    assert effort_for("claude-cli", "") == ""
    assert effort_for("claude-cli", "bogus") == ""


def test_build_engine_hands_the_level_to_each_engine():
    conf = {"anthropic-api": {"api_key": "k"}, "openai": {"api_key": "k"}, "openrouter": {"api_key": "k"}}
    assert build_engine("claude-cli", "sonnet", conf, "high").effort == "high"
    assert build_engine("codex-cli", "default", conf, "max").effort == "xhigh"
    assert build_engine("anthropic-api", "claude-opus-5-5", conf, "max").effort == "max"
    assert build_engine("openai", "gpt-6", conf, "max").effort == "high"
    assert isinstance(build_engine("claude-cli", "sonnet", conf), ClaudeCodeEngine)
    assert isinstance(build_engine("codex-cli", "default", conf), CodexEngine)


def test_request_bodies(monkeypatch):
    sent = {}

    class Stop(Exception):
        pass

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, method, url, json=None, headers=None):
            sent["body"] = json
            raise Stop

    import asyncio

    import agentx.engines.anthropic_api as a_mod
    import agentx.engines.openai_compat as o_mod
    monkeypatch.setattr(a_mod.httpx, "AsyncClient", FakeClient)

    async def drain(engine):
        try:
            async for _ in engine.step("sys", [], []):
                pass
        except Stop:
            pass

    asyncio.run(drain(AnthropicEngine("claude-opus-5-5", "k", effort="max")))
    assert sent["body"]["output_config"] == {"effort": "max"} and sent["body"]["max_tokens"] >= 32000
    asyncio.run(drain(AnthropicEngine("claude-opus-5-5", "k")))
    assert "output_config" not in sent["body"]
    monkeypatch.setattr(o_mod.httpx, "AsyncClient", FakeClient)
    asyncio.run(drain(OpenAICompatEngine("openai", "gpt-6", "https://x/v1", "k", effort="low")))
    assert sent["body"]["reasoning_effort"] == "low"
    asyncio.run(drain(OpenAICompatEngine("openrouter", "m", "https://x/v1", "k", effort="high")))
    assert sent["body"]["reasoning"] == {"effort": "high"} and "reasoning_effort" not in sent["body"]


def test_chat_session_keeps_model_and_effort(client):
    s = client.post("/api/chat/sessions", json={"model": "claude-cli:opus", "effort": "high"}).json()
    assert s["model"] == "claude-cli:opus" and s["effort"] == "high"
    r = client.patch(f"/api/chat/sessions/{s['id']}", json={"effort": "low"}).json()
    assert r["effort"] == "low" and r["model"] == "claude-cli:opus"
    r = client.patch(f"/api/chat/sessions/{s['id']}", json={"model": None, "effort": ""}).json()
    assert r["model"] is None and r["effort"] == ""
    assert client.patch(f"/api/chat/sessions/{s['id']}", json={"effort": "huge"}).status_code == 422
    assert client.post("/api/chat/sessions", json={"model": "nope:x"}).status_code >= 400
