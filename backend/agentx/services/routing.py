"""Pick a model per message: a quick model for small talk, the main model for normal work, a strong one for hard work.

The choice is made by reading the message itself (length, code, wording), so it costs no extra model call and
answers instantly. It only applies when nobody picked a model on purpose: a chat or agent with its own model
keeps it. A tier left empty falls back to the main model.
"""
from __future__ import annotations

import re
from typing import Any

FAST, MAIN, DEEP = "fast", "main", "deep"
TIERS = (FAST, MAIN, DEEP)
DEFAULT: dict[str, Any] = {"enabled": False, "fast": "", "deep": ""}

# Words that ask for real thinking: planning, analysis, code, long writing.
_DEEP = re.compile(
    r"phân tích|kế hoạch|chiến lược|so sánh|đánh giá|lập luận|chứng minh|thiết kế|kiến trúc|tối ưu|"
    r"debug|gỡ lỗi|sửa lỗi|refactor|viết (?:code|mã|chương trình|hàm|bài|báo cáo|kịch bản)|lập trình|"
    r"nghiên cứu|tổng hợp|giải (?:bài|thích chi tiết)|suy nghĩ kỹ|từng bước|chi tiết|"
    r"analy[sz]e|plan|strategy|compare|design|architecture|optimi[sz]e|refactor|research|step by step|"
    r"think (?:hard|carefully)|prove|write (?:a |an )?(?:report|essay|script|function|program)",
    re.IGNORECASE)
# Small talk and one-line lookups.
_FAST = re.compile(
    r"^(?:chào|xin chào|hi|hello|hey|cảm ơn|cám ơn|thanks|thank you|ok|oke|okay|được|ừ|vâng|dạ|tốt|hay|"
    r"tuyệt|bye|tạm biệt)\b|^(?:mấy giờ|hôm nay (?:là )?(?:ngày|thứ)|dịch (?:sang|giúp)|"
    r"\S+ (?:là gì|nghĩa là gì)\??$)",
    re.IGNORECASE)
_CODE = re.compile(r"```|\bdef |\bfunction\b|\bclass \w+|Traceback|Exception|error:|=>|\{\s*\n", re.IGNORECASE)


def classify(text: str, images: int = 0, files: int = 0, project: bool = False) -> str:
    """fast | main | deep for one message."""
    t = (text or "").strip()
    if project or _CODE.search(t) or len(t) > 1200 or t.count("\n") > 15:
        return DEEP
    if _DEEP.search(t):
        return DEEP
    if images or files:
        return MAIN
    if len(t) <= 160 and t.count("\n") <= 1 and (_FAST.search(t) or len(t) <= 40):
        return FAST
    return MAIN


def clean(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw or {}

    def spec(v: Any) -> str:
        v = str(v or "").strip()
        return v if ":" in v and len(v) <= 200 else ""
    return {"enabled": bool(raw.get("enabled")), "fast": spec(raw.get("fast")), "deep": spec(raw.get("deep"))}


def pick(conf: dict[str, Any] | None, tier: str) -> str:
    """The ``provider:model`` for a tier, or '' for the main model."""
    conf = clean(conf)
    if not conf["enabled"] or tier == MAIN:
        return ""
    return conf.get(tier, "")
