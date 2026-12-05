"""Model lists asked from each provider (faked HTTP), and how a refused key or a stopped Ollama shows."""
import asyncio

import httpx
import pytest

from agentx.engines import model_list
from agentx.engines.providers import BY_ID, provider_status
from agentx.services import model_catalog


REAL_CLIENT = httpx.AsyncClient


def fake_http(monkeypatch, handler):
    def client(*a, **kw):
        kw.pop("transport", None)
        return REAL_CLIENT(*a, transport=httpx.MockTransport(handler), **kw)
    monkeypatch.setattr(model_list.httpx, "AsyncClient", client)


def run(coro):
    return asyncio.run(coro)


def test_openai_keeps_chat_models_newest_first(monkeypatch):
    def handler(req):
        assert req.headers["Authorization"] == "Bearer sk-x"
        return httpx.Response(200, json={"data": [
            {"id": "gpt-4.1", "created": 1}, {"id": "text-embedding-3-large", "created": 9},
            {"id": "gpt-6", "created": 5}, {"id": "whisper-1", "created": 8}, {"id": "o5-mini", "created": 3}]})
    fake_http(monkeypatch, handler)
    assert run(model_list.fetch(BY_ID["openai"], {"api_key": "sk-x"})) == ["gpt-6", "o5-mini", "gpt-4.1"]


def test_anthropic_and_gemini_shapes(monkeypatch):
    def handler(req):
        if "anthropic" in str(req.url):
            assert req.headers["x-api-key"] == "k" and req.headers["anthropic-version"]
            return httpx.Response(200, json={"data": [{"id": "claude-opus-5-5"}, {"id": "claude-haiku-5-5"}]})
        return httpx.Response(200, json={"data": [{"id": "models/gemini-3-pro"}, {"id": "models/text-embedding-004"},
                                                  {"id": "models/imagen-4"}]})
    fake_http(monkeypatch, handler)
    assert run(model_list.fetch(BY_ID["anthropic-api"], {"api_key": "k"})) == ["claude-opus-5-5", "claude-haiku-5-5"]
    assert run(model_list.fetch(BY_ID["gemini"], {"api_key": "k"})) == ["gemini-3-pro"]


def test_refused_key_and_missing_key(monkeypatch):
    fake_http(monkeypatch, lambda req: httpx.Response(401, json={"error": {"message": "bad key"}}))
    with pytest.raises(model_list.ListError, match="từ chối API key"):
        run(model_list.fetch(BY_ID["groq"], {"api_key": "nope"}))
    with pytest.raises(model_list.ListError, match="Chưa có API key"):
        run(model_list.fetch(BY_ID["deepseek"], {}))


def test_ollama_stopped_shows_not_running(monkeypatch):
    def handler(req):
        raise httpx.ConnectError("refused")
    fake_http(monkeypatch, handler)
    with pytest.raises(model_list.ListError, match="Ollama chưa chạy"):
        run(model_list.fetch(BY_ID["ollama-local"], {}))
    card = provider_status(BY_ID["ollama-local"], {}, {"error": "Ollama chưa chạy", "at": 1})
    assert card["status"] == "chưa chạy" and not card["ready"]


def test_refresh_keeps_last_good_list(monkeypatch):
    store = {}

    class Settings:
        def get(self, k, d=None):
            return store.get(k, d)

        def set(self, k, v):
            store[k] = v
    s = Settings()
    s.set("providers", {"groq": {"api_key": "k"}})
    fake_http(monkeypatch, lambda req: httpx.Response(200, json={"data": [{"id": "llama-4", "created": 2}]}))
    assert run(model_catalog.refresh(s, "groq"))["models"] == ["llama-4"]
    fake_http(monkeypatch, lambda req: httpx.Response(500, text="down"))
    entry = run(model_catalog.refresh(s, "groq"))
    assert entry["models"] == ["llama-4"] and "500" in entry["error"]
    card = provider_status(BY_ID["groq"], {"api_key": "k"}, entry)
    assert card["models"] == ["llama-4"] and card["models_error"]
