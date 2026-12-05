"""Reactions on answers: six emoji plus optional reasons, used by self-learning.

A reaction never calls a model. It is stored on the message; the learning pass reads it next to the answer it rates, so
"too long" or "wrong facts" turn into a lasting preference instead of being forgotten after the chat.
"""
from __future__ import annotations

import time
from typing import Any

from agentx.core.errors import AppError

REACTIONS = {"like": "👍", "love": "❤️", "haha": "😂", "wow": "😮", "sad": "😢", "angry": "😡"}
REASONS = {"on_point": "Đúng ý", "wrong_facts": "Sai dữ kiện", "missing": "Thiếu ý", "too_long": "Quá dài",
           "unclear": "Khó hiểu", "off_topic": "Lạc đề"}
NEGATIVE = {"sad", "angry"}
COMMENT_MAX = 500


def normalize(value: str | None, reasons: list[str] | None, comment: str | None) -> dict[str, Any] | None:
    """Validate one reaction. ``None`` (or an empty value with no reasons) removes it."""
    reasons = list(dict.fromkeys(reasons or []))
    comment = (comment or "").strip()
    if value in (None, "", "none") and not reasons and not comment:
        return None
    if value not in (None, "", "none") and value not in REACTIONS:
        raise AppError("Cảm xúc không hợp lệ")
    bad = [r for r in reasons if r not in REASONS]
    if bad:
        raise AppError("Lý do không hợp lệ")
    if len(comment) > COMMENT_MAX:
        raise AppError(f"Góp ý tối đa {COMMENT_MAX} ký tự")
    return {"value": value or None, "reasons": reasons, "comment": comment, "at": time.time()}


def describe(reaction: dict[str, Any] | None) -> str:
    """One line for the learning log, e.g. ``😢 Quá dài, Khó hiểu: "bỏ phần mở đầu"``."""
    if not reaction:
        return ""
    parts = [REACTIONS.get(reaction.get("value") or "", "")]
    reasons = ", ".join(REASONS[r] for r in reaction.get("reasons", []) if r in REASONS)
    if reasons:
        parts.append(reasons)
    text = " ".join(p for p in parts if p)
    if reaction.get("comment"):
        text += f': "{reaction["comment"]}"'
    return text.strip()
