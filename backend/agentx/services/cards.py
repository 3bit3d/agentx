"""Interactive blocks inside an answer, and their plain-text form for text-only channels.

The model may add hidden HTML comments that the web chat draws in place:

    <!-- AGENTX_ASK: {"question": "...", "options": [{"label": "...", "desc": "..."}]} -->
    <!-- AGENTX_CARD: {"type": "chart", "title": "...", "kind": "bar|line", "labels": [...],
                       "series": [{"name": "...", "data": [numbers]}]} -->
    <!-- AGENTX_CARD: {"type": "stats", "title": "...", "items": [{"label": "...", "value": "...", "delta": "..."}]} -->
    <!-- AGENTX_CARD: {"type": "buttons", "title": "...", "buttons": [{"label": "...", "reply": "..."}]} -->

Telegram cannot draw them, so ``to_text`` turns each block into lines a person can read and answer with a number.
"""
from __future__ import annotations

import json
import re
from typing import Any

BLOCK = re.compile(r"<!--\s*AGENTX_(ASK|CARD):\s*(.*?)\s*-->", re.S)
MAX_OPTIONS = 4
MAX_POINTS = 24

PROMPT = """# Interactive blocks (web chat only)
When the owner must choose between a few clear options, end the answer with
<!-- AGENTX_ASK: {"question": "...", "options": [{"label": "...", "desc": "..."}]} --> (2-4 options).
To show numbers, add <!-- AGENTX_CARD: {...} --> with type "chart" ({"title","kind":"bar|line","labels":[],
"series":[{"name","data":[]}]}), "stats" ({"title","items":[{"label","value","delta"}]}) or
"buttons" ({"title","buttons":[{"label","reply"}]}). Use real numbers only; the block is invisible text otherwise."""


def _num(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v:,}".replace(",", ".") if isinstance(v, int) else str(v)


def _block_text(kind: str, data: dict[str, Any]) -> str:
    if kind == "ASK":
        opts = data.get("options") or []
        lines = [str(data.get("question", "")).strip()]
        lines += [f"{i}. {o.get('label', '')}" + (f" - {o['desc']}" if o.get("desc") else "")
                  for i, o in enumerate(opts[:MAX_OPTIONS], 1)]
        return "\n".join(x for x in lines if x)
    title = str(data.get("title", "")).strip()
    t = data.get("type")
    lines = [f"*{title}*"] if title else []
    if t == "chart":
        labels = data.get("labels") or []
        for s in (data.get("series") or [])[:3]:
            name = s.get("name", "")
            for label, val in list(zip(labels, s.get("data") or []))[:MAX_POINTS]:
                lines.append(f"{label}{' (' + name + ')' if name else ''}: {_num(val)}")
    elif t == "stats":
        for it in (data.get("items") or [])[:6]:
            delta = f" ({it['delta']})" if it.get("delta") else ""
            lines.append(f"{it.get('label', '')}: {_num(it.get('value', ''))}{delta}")
    elif t == "buttons":
        lines += [f"{i}. {b.get('label', '')}" for i, b in enumerate((data.get("buttons") or [])[:MAX_OPTIONS], 1)]
    return "\n".join(lines)


def to_text(answer: str) -> str:
    """Replace every block with its readable form; a broken block is dropped rather than shown as JSON."""
    def sub(m: re.Match) -> str:
        try:
            data = json.loads(m.group(2))
        except ValueError:
            return ""
        return "\n\n" + _block_text(m.group(1), data) if isinstance(data, dict) else ""
    return BLOCK.sub(sub, answer).strip()
