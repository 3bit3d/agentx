"""Subscription plan meters for the CLI engines (ChatGPT plan through Codex, Claude plan through Claude Code).

Nothing here reads login tokens. Codex writes its own rate-limit snapshot into the session logs it keeps under
~/.codex/sessions; Claude Code reports one in its output stream. Each meter is a window (5 hours, 7 days) with the
share used and when it resets.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agentx.container import Container

TAIL = 256 * 1024


def _window(name: str, used: Any, minutes: Any, resets: Any) -> dict[str, Any] | None:
    try:
        used_f = float(used)
    except (TypeError, ValueError):
        return None
    if name == "claude" and used_f <= 1.0:
        used_f *= 100  # Claude reports a 0-1 fraction
    reset_at = float(resets) if isinstance(resets, (int, float)) else 0.0
    if reset_at > 1e12:
        reset_at /= 1000
    return {"name": name, "used": round(used_f, 1), "minutes": int(minutes or 0), "resets_at": reset_at}


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def read_codex(home: Path | None = None) -> dict[str, Any] | None:
    """The newest rate-limit snapshot in Codex's session logs."""
    root = (home or codex_home()) / "sessions"
    if not root.is_dir():
        return None
    files = sorted(root.glob("*/*/*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:5]
    for f in files:
        try:
            with f.open("rb") as fh:
                fh.seek(max(0, f.stat().st_size - TAIL))
                lines = fh.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if '"rate_limits"' not in line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            rl = (ev.get("payload") or ev).get("rate_limits") or {}
            windows = []
            for key in ("primary", "secondary"):
                w = rl.get(key) or {}
                got = _window("codex", w.get("used_percent"), w.get("window_minutes"), w.get("resets_at"))
                if got:
                    windows.append(got)
            if windows:
                return {"provider": "codex-cli", "at": f.stat().st_mtime, "windows": windows}
    return None


def parse_claude(ev: dict[str, Any]) -> dict[str, Any] | None:
    """Claude Code's rate_limit_event, whose exact shape has changed between versions: read it defensively."""
    info = ev.get("rate_limit_info") or ev.get("rateLimitInfo") or ev
    windows = []
    unified = info.get("unifiedWindows") or info.get("windows") or {}
    for key, minutes in (("five_hour", 300), ("seven_day", 10080), ("seven_day_opus", 10080)):
        w = unified.get(key)
        if isinstance(w, dict):
            got = _window("claude", w.get("utilization"), minutes, w.get("resetsAt") or w.get("resets_at"))
            if got:
                windows.append(got)
    if not windows and "utilization" in info:
        got = _window("claude", info.get("utilization"), 300, info.get("resetsAt"))
        if got:
            windows.append(got)
    return {"provider": "claude-cli", "at": time.time(), "windows": windows} if windows else None


class PlanMeters:
    def __init__(self, c: "Container") -> None:
        self.c = c

    def record(self, snap: dict[str, Any] | None) -> None:
        if not snap:
            return
        allv = self.c.settings.get("plan.limits") or {}
        allv[snap["provider"]] = snap
        self.c.settings.set("plan.limits", allv)
        self.c.bus.publish("plan.changed", {"provider": snap["provider"]})

    def after_turn(self, provider: str) -> None:
        if provider == "codex-cli":
            self.record(read_codex())

    def current(self) -> dict[str, Any]:
        snaps = dict(self.c.settings.get("plan.limits") or {})
        if "codex-cli" not in snaps:
            got = read_codex()
            if got:
                snaps["codex-cli"] = got
        now = time.time()
        for snap in snaps.values():
            for w in snap["windows"]:
                if w["resets_at"] and w["resets_at"] < now:
                    w["used"], w["expired"] = 0.0, True  # the window has rolled over since the snapshot
        return snaps
