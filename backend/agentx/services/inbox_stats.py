"""Numbers for the customer inbox: how many messages came in on each channel, how fast they were answered, and
how much the bot handled on its own.

- A *wait* starts at the first customer message after a reply (or at the first message of a chat) and ends at the
  next reply that reached the customer (``ai`` or ``human``, status ok). Waits still open count as unanswered.
- A conversation is *handled by the bot* when the customer wrote in the period and every reply in the period came
  from the bot (no staff reply, no handoff to you).
- Owner chats (marked "this is me") are left out: they are commands to AgentX, not customers.
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from statistics import median
from typing import Any

from agentx.core.db import Database

REPLY = ("ai", "human")
HANDOFF = ("Chuyển cho nhân viên: {reason}", "Bot đề nghị chuyển nhân viên: {reason}")


def _handoff(meta: str) -> bool:
    try:
        return (json.loads(meta or "{}") or {}).get("t") in HANDOFF
    except ValueError:
        return False


def _median(xs: list[float]) -> float | None:
    return round(median(xs), 1) if xs else None


def compute(db: Database, days: int = 7, now: float | None = None, skip: set[tuple[int, str]] | None = None,
            tz_offset_min: int = 0) -> dict[str, Any]:
    now = now or time.time()
    since = now - days * 86400
    skip = skip or set()
    rows = db.query(
        "SELECT m.conversation_id AS cid, m.sender, m.status, m.meta, m.created_at AS at, v.account_id, v.external_chat_id, "
        "a.channel, a.name AS account FROM conv_messages m JOIN conversations v ON v.id=m.conversation_id "
        "JOIN channel_accounts a ON a.id=v.account_id WHERE m.created_at>=? AND m.sender IN "
        "('customer','ai','human','system') ORDER BY m.conversation_id, m.created_at, m.id", (since,))

    per_conv: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if (r["account_id"], r["external_chat_id"]) not in skip:
            per_conv[r["cid"]].append(r)

    channels: dict[str, dict[str, Any]] = {}
    days_map: dict[str, dict[str, int]] = {}
    ai_waits: list[float] = []
    human_waits: list[float] = []
    unanswered = 0
    talked = bot_only = 0
    for msgs in per_conv.values():
        ch = channels.setdefault(msgs[0]["channel"], {"channel": msgs[0]["channel"], "conversations": 0,
                                                        "customer": 0, "ai": 0, "human": 0, "waits": []})
        ch["conversations"] += 1
        wait_from: float | None = None
        had_customer = had_human = handed = False
        for m in msgs:
            if m["sender"] == "customer":
                had_customer = True
                ch["customer"] += 1
                day = time.strftime("%Y-%m-%d", time.gmtime(m["at"] + tz_offset_min * 60))
                days_map.setdefault(day, {"customer": 0, "ai": 0, "human": 0})["customer"] += 1
                if wait_from is None:
                    wait_from = m["at"]
            elif m["sender"] in REPLY and m["status"] == "ok":
                ch[m["sender"]] += 1
                day = time.strftime("%Y-%m-%d", time.gmtime(m["at"] + tz_offset_min * 60))
                days_map.setdefault(day, {"customer": 0, "ai": 0, "human": 0})[m["sender"]] += 1
                had_human = had_human or m["sender"] == "human"
                if wait_from is not None:
                    secs = max(0.0, m["at"] - wait_from)
                    (ai_waits if m["sender"] == "ai" else human_waits).append(secs)
                    ch["waits"].append(secs)
                    wait_from = None
            elif m["sender"] == "system" and _handoff(m["meta"]):
                handed = True
        if wait_from is not None:
            unanswered += 1
        if had_customer:
            talked += 1
            bot_only += not (had_human or handed)

    out_channels = []
    for ch in sorted(channels.values(), key=lambda x: -x["customer"]):
        waits = ch.pop("waits")
        out_channels.append({**ch, "median_wait": _median(waits)})
    # every day of the period, oldest first, so a chart has no gaps
    series = []
    for i in range(days - 1, -1, -1):
        day = time.strftime("%Y-%m-%d", time.gmtime(now - i * 86400 + tz_offset_min * 60))
        series.append({"day": day, **days_map.get(day, {"customer": 0, "ai": 0, "human": 0})})
    all_waits = ai_waits + human_waits
    return {
        "days": days,
        "customer_messages": sum(c["customer"] for c in out_channels),
        "replies": {"ai": len(ai_waits), "human": len(human_waits)},
        "conversations": talked,
        "bot_only": bot_only,
        "bot_share": round(100 * bot_only / talked) if talked else None,
        "unanswered": unanswered,
        "median_wait": _median(all_waits),
        "median_wait_ai": _median(ai_waits),
        "median_wait_human": _median(human_waits),
        "within_5min": round(100 * sum(w <= 300 for w in all_waits) / len(all_waits)) if all_waits else None,
        "channels": out_channels,
        "series": series,
    }
