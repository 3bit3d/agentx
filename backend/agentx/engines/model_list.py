"""The newest model list of each provider, asked from the provider itself instead of a list typed into AgentX.

- API providers: their ``/models`` endpoint with the owner's key. A key the provider refuses is reported here, so
  saving a wrong key says so at once instead of at the first chat.
- OpenRouter answers without a key. Ollama lists what is pulled on this computer, and says whether it runs at all.
- Codex prints its own catalog (``codex debug models``), the models the owner's ChatGPT plan can pick.
- Claude Code takes aliases (fable, opus, sonnet, haiku) that always point at the newest model of each family.

Lists are newest first where the provider says so. Non-chat models (embeddings, speech, images) are left out.
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from typing import Any

import httpx

from agentx.engines.cli import child_env, command
from agentx.engines.providers import ProviderDef

NOT_CHAT = re.compile(r"embed|whisper|tts|transcribe|speech|audio|realtime|dall-e|image|imagen|moderation|"
                      r"search|guard|aqa|veo|computer-use|babbage|davinci|instruct|-live", re.I)
CLAUDE_ALIASES = ["sonnet", "opus", "fable", "haiku"]
# Full model names Claude Code takes with --model, newest first in each family. The aliases above follow the newest;
# these pin one version. When an Anthropic API key is saved, its live /v1/models list is added on top.
CLAUDE_MODELS = ["claude-fable-5-2", "claude-fable-5-1", "claude-fable-5", "claude-opus-5-5", "claude-opus-5",
                 "claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6", "claude-sonnet-5-5", "claude-sonnet-5",
                 "claude-sonnet-4-6", "claude-haiku-5-5", "claude-haiku-4-5"]
TIMEOUT = httpx.Timeout(20, connect=8)


class ListError(Exception):
    """The provider refused or could not be reached; the message is for the owner."""


def _refused(name: str, r: httpx.Response) -> ListError:
    if r.status_code in (401, 403):
        return ListError(f"{name} từ chối API key (mã {r.status_code}). Kiểm tra lại key.")
    try:
        detail = (r.json().get("error") or {}).get("message") or r.text
    except (ValueError, AttributeError):
        detail = r.text
    return ListError(f"{name} báo lỗi {r.status_code}: {str(detail)[:200]}")


async def _get(client: httpx.AsyncClient, name: str, url: str, headers: dict[str, str]) -> Any:
    try:
        r = await client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise ListError(f"Không gọi được {name}: {type(exc).__name__}") from exc
    if r.status_code >= 400:
        raise _refused(name, r)
    return r.json()


def _codex() -> list[str]:
    binary = command("codex")
    if not binary:
        raise ListError("Máy chưa cài Codex")
    r = subprocess.run([*binary, "debug", "models"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=30, env=child_env(), stdin=subprocess.DEVNULL,
                       creationflags=0x08000000 if subprocess.os.name == "nt" else 0)
    try:
        models = json.loads(r.stdout).get("models") or []
    except (ValueError, AttributeError) as exc:
        raise ListError("Codex không trả danh mục model (bản Codex cũ?)") from exc
    listed = sorted((m for m in models if m.get("visibility") == "list"), key=lambda m: m.get("priority", 999))
    return ["default", *[str(m["slug"]) for m in listed if m.get("slug")]]


async def _claude_models(conf: dict[str, Any]) -> list[str]:
    live: list[str] = []
    key = str(conf.get("anthropic_api_key") or "")
    if key:  # the Anthropic API key, when saved, also tells which versions exist right now
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                data = await _get(client, "Anthropic", "https://api.anthropic.com/v1/models?limit=100",
                                  {"x-api-key": key, "anthropic-version": "2023-06-01"})
            live = [m["id"] for m in data.get("data", []) if m.get("id")]
        except ListError:
            live = []
    return list(dict.fromkeys([*CLAUDE_ALIASES, *live, *CLAUDE_MODELS]))


async def fetch(pdef: ProviderDef, conf: dict[str, Any]) -> list[str]:
    """Ask the provider for its models. Raises ListError with a sentence for the owner."""
    if pdef.id == "claude-cli":
        return await _claude_models(conf)
    if pdef.id == "codex-cli":
        return await asyncio.to_thread(_codex)
    if pdef.id == "demo":
        return list(pdef.models)
    key = str(conf.get("api_key") or "")
    base = str(conf.get("base_url") or pdef.base_url).rstrip("/")
    if pdef.needs_key and not key and pdef.id not in ("openai-compat", "anthropic-compat", "openrouter"):  # OpenRouter lists without a key
        raise ListError("Chưa có API key")
    if not base:
        raise ListError("Chưa có base URL")
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        if pdef.id in ("anthropic-api", "anthropic-compat"):
            data = await _get(client, pdef.name, f"{base}/v1/models?limit=100",
                              {"x-api-key": key, "anthropic-version": "2023-06-01"})
            return [m["id"] for m in data.get("data", []) if m.get("id")]  # newest first already
        if pdef.id == "ollama-local":
            root = base.removesuffix("/v1")
            try:
                data = await _get(client, "Ollama", f"{root}/api/tags", {})
            except ListError as exc:
                raise ListError("Ollama chưa chạy trên máy này (cài ở ollama.com rồi mở Ollama)") from exc
            names = [m["name"].removesuffix(":latest") for m in data.get("models", []) if m.get("name")]
            if not names:
                raise ListError("Ollama đang chạy nhưng chưa có model nào. Tải một model, ví dụ: ollama pull qwen2.5")
            return names
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        data = await _get(client, pdef.name, f"{base}/models", headers)
    items = data.get("data", data if isinstance(data, list) else [])
    items = sorted(items, key=lambda m: -(m.get("created") or 0))
    ids = [str(m.get("id") or "").removeprefix("models/") for m in items]
    ids = [i for i in ids if i and not NOT_CHAT.search(i)]
    if pdef.id == "openai":
        ids = [i for i in ids if re.match(r"(gpt-|o\d|chatgpt-)", i)]
    if pdef.id == "gemini":
        ids = [i for i in ids if i.startswith(("gemini-", "gemma-"))]
    return ids
