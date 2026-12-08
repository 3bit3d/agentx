"""Drawing images with the owner's ChatGPT plan, through the official Codex CLI.

AgentX never reads the plan's login token. It asks Codex itself (signed in on the Models page) to draw, with
every tool but image generation turned off, then copies the picture Codex saved under
``$CODEX_HOME/generated_images/<thread>/`` into the brain. Only image files inside that folder are taken, so a
prompt cannot pull any other file on the machine into the brain.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path

from agentx.brain.vault import Vault
from agentx.engines import cli
from agentx.services.plan import codex_home

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
TIMEOUT = 300
MAX_BYTES = 40 * 1024 * 1024
SHAPES = {"1024x1024": "square (1:1)", "1536x1024": "landscape (3:2)", "1024x1536": "portrait (2:3)"}
OFF = ("shell_tool", "code_mode_host", "apps", "browser_use", "browser_use_external", "computer_use", "tool_suggest",
       "plugins", "remote_plugin", "skill_search", "skill_mcp_dependency_install", "multi_agent", "goals", "hooks",
       "memories")


class ImageError(Exception):
    pass


def available() -> bool:
    return bool(cli.command("codex"))


def new_images(root: Path, thread: str, since: float) -> list[Path]:
    """Pictures Codex saved for this run, oldest first. Without a thread id, any picture saved since ``since``."""
    base = root / thread if thread else root
    if not base.is_dir() or (thread and root.resolve() not in base.resolve().parents):
        return []
    found = [p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXT and p.stat().st_mtime >= since - 1]
    return sorted(found, key=lambda p: p.stat().st_mtime)


async def draw_with_plan(prompt: str, size: str, vault: Vault) -> str:
    """Draw one picture and save it as ``attachments/img-….png``. Returns the brain path."""
    binary = cli.command("codex")
    if not binary:
        raise ImageError("Chưa cài Codex CLI, cũng chưa có khoá OpenAI để tạo ảnh")
    args = [*binary, "exec", "--json", "--skip-git-repo-check", "-s", "read-only", "--ignore-user-config",
            "--enable", "image_generation", "-c", 'web_search="disabled"', *[x for f in OFF for x in ("--disable", f)]]
    ask = (f"Create exactly one image with your image generation tool. Shape: {SHAPES.get(size, SHAPES['1024x1024'])}.\n"
           "Do not run commands or write files; just generate the image, then reply with one short sentence.\n\n"
           f"Image description:\n{prompt}")
    started = time.time()
    proc = await cli._spawn(args + ["-"], str(vault.resolve("")), stdin=ask, extra_env={})
    assert proc.stdin and proc.stdout and proc.stderr
    proc.stdin.write(ask.encode("utf-8"))
    await proc.stdin.drain()
    proc.stdin.close()
    thread, failure = "", ""

    async def read() -> None:
        nonlocal thread, failure
        async for raw in proc.stdout:
            try:
                ev = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "thread.started":
                thread = str(ev.get("thread_id") or "")
            elif ev.get("type") in ("error", "turn.failed"):
                failure = (ev.get("error") or {}).get("message") or ev.get("message") or failure
        await proc.wait()

    try:
        await asyncio.wait_for(read(), TIMEOUT)
    except asyncio.TimeoutError as exc:
        raise ImageError("Codex vẽ quá lâu (hơn 5 phút), đã dừng") from exc
    finally:
        if proc.returncode is None:
            proc.kill()
    pics = new_images(codex_home() / "generated_images", "".join(ch for ch in thread if ch.isalnum() or ch in "-_"),
                      started)
    pics = [p for p in pics if p.stat().st_size <= MAX_BYTES]
    if not pics:
        err = failure or (await proc.stderr.read()).decode(errors="replace")[-400:].strip()
        raise ImageError(cli._friendly("codex", cli._codex_error(err)) if err else
                         "Gói ChatGPT không trả về ảnh nào (có thể gói này chưa cho tạo ảnh qua Codex)")
    src = pics[-1]
    rel = f"attachments/img-{datetime.now():%Y%m%d-%H%M%S}{src.suffix.lower()}"
    vault.write_bytes(rel, src.read_bytes())
    return rel
