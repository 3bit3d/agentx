"""Keeps each provider's model list fresh: asked again when a key is saved, on demand, and once it is a day old."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from agentx.engines.model_list import ListError, fetch
from agentx.engines.providers import BY_ID

log = logging.getLogger(__name__)
KEY = "models.catalog"
MAX_AGE = 24 * 3600
_running: dict[str, asyncio.Task] = {}


def catalog(settings) -> dict[str, dict[str, Any]]:
    return settings.get(KEY) or {}


async def refresh(settings, pid: str) -> dict[str, Any]:
    """Ask the provider now. Keeps the last good list when the provider fails, and records why."""
    pdef = BY_ID[pid]
    all_conf = settings.get("providers") or {}
    conf = dict(all_conf.get(pid, {}))
    if pid == "claude-cli":  # Claude Code can use the Anthropic key's live list of versions
        conf["anthropic_api_key"] = (all_conf.get("anthropic-api") or {}).get("api_key", "")
    entry = dict(catalog(settings).get(pid) or {})
    try:
        entry.update(models=await fetch(pdef, conf), error="")
    except ListError as exc:
        entry["error"] = str(exc)
    except Exception as exc:  # a provider answering something unexpected must not break the page
        log.warning("model list %s: %s", pid, exc)
        entry["error"] = f"Không đọc được danh sách model: {type(exc).__name__}"
    entry["at"] = time.time()
    data = catalog(settings)
    data[pid] = entry
    settings.set(KEY, data)
    return entry


def forget(settings, pid: str) -> None:
    data = catalog(settings)
    if data.pop(pid, None) is not None:
        settings.set(KEY, data)


def refresh_stale(settings, ready: dict[str, bool]) -> None:
    """Start a background refresh for usable providers whose list is older than a day (or never fetched)."""
    data = catalog(settings)
    for pid, ok in ready.items():
        usable = ok or pid in ("ollama-local", "openrouter")  # Ollama may have started; OpenRouter lists without a key
        entry = data.get(pid) or {}
        max_age = 300 if entry.get("error") else MAX_AGE  # a failed look (Ollama off, network) is retried soon
        if not usable or pid == "demo" or time.time() - entry.get("at", 0) < max_age:
            continue
        if pid in _running and not _running[pid].done():
            continue
        _running[pid] = asyncio.get_running_loop().create_task(refresh(settings, pid))
