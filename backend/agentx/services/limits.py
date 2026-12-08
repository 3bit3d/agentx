"""Background work stopped by a plan limit runs again on its own once the limit resets.

Claude and ChatGPT plans have a 5-hour and a 7-day window. A task or schedule that fails because a window is used
up is not a real failure: it is put back to wait until the window resets, without counting toward the
"pause after 3 failures" rule, and the owner is told once when it will run.
"""
from __future__ import annotations

import re
import time
from typing import Any

MARGIN = 120          # seconds after the reset, so the first try does not race the provider's clock
FALLBACK = 30 * 60    # when no reset time is known, try again in 30 minutes
MAX_WAIT = 8 * 86400

LIMIT = re.compile(
    r"usage limit|limit reached|hit your (?:usage )?limit|you've hit|you have hit|rate[ _-]?limit|too many requests|"
    r"\b429\b|quota (?:exceeded|exhausted)|insufficient_quota|usage_limit|5-hour limit|weekly limit|"
    r"out of (?:extra )?usage|credit balance is too low|het han muc|hết hạn mức",
    re.I,
)


def is_limit_error(text: str) -> bool:
    return bool(text) and bool(LIMIT.search(text))


def _from_text(text: str, now: float) -> float | None:
    """A reset time written in the error itself: Claude's "…limit reached|1733400000", or "try again in 2h 15m"."""
    m = re.search(r"\|(\d{10,13})\b", text)
    if m:
        ts = float(m.group(1))
        return ts / 1000 if ts > 1e12 else ts
    m = re.search(r"(?:try again|retry|resets?) in (?:(\d+)\s*h(?:ours?)?)?\s*(?:(\d+)\s*m(?:in(?:utes?)?)?)?", text, re.I)
    if m and (m.group(1) or m.group(2)):
        return now + int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60
    return None


def resume_at(text: str, plan: dict[str, Any] | None = None, now: float | None = None) -> float:
    """When to try again: the time in the error, else the reset of the fullest plan window, else in 30 minutes."""
    now = now or time.time()
    when = _from_text(text, now)
    if when is None and plan:
        windows = [w for snap in plan.values() for w in snap.get("windows", [])
                   if w.get("resets_at") and w["resets_at"] > now]
        full = [w for w in windows if float(w.get("used") or 0) >= 95]
        pick = full or windows
        if pick:
            # the fullest window decides; among equally full ones, the one that resets last
            when = max(pick, key=lambda w: (float(w.get("used") or 0), w["resets_at"]))["resets_at"]
    if when is None or when <= now:
        when = now + FALLBACK - MARGIN
    return min(when + MARGIN, now + MAX_WAIT)
