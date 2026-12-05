"""Text for the ear and the mouth: markdown made speakable, answers split for low latency, Whisper's made-up lines dropped."""
from __future__ import annotations

import re
import unicodedata

from agentx.services import cards

VI_CHARS = re.compile(r"[ăâđêôơưàáạảãầấậẩẫằắặẳẵèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.I)

_CODE_BLOCK = re.compile(r"```.*?(```|$)", re.S)
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_HTML = re.compile(r"<!--.*?-->|<[^>]+>", re.S)
_LINE_MARK = re.compile(r"^\s{0,3}(#{1,6}\s+|>\s?|[-*+•]\s+|\d{1,3}[.)]\s+)", re.M)
_EMPHASIS = re.compile(r"(\*\*|__|\*|_|~~|`)")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}.*$", re.M)


def is_vietnamese(text: str) -> bool:
    return len(VI_CHARS.findall(text)) >= max(1, len(text) // 60)


def speakable(text: str) -> str:
    """What a person would say out loud: no code, markup, links or emoji; lines become sentences."""
    text = cards.to_text(text or "")
    text = _CODE_BLOCK.sub(" ", text)
    text = _HTML.sub(" ", text)
    text = _IMAGE.sub(" ", text)
    text = _LINK.sub(r"\1", text)
    text = _URL.sub(" ", text)
    text = _TABLE_RULE.sub("", text)
    text = _LINE_MARK.sub("", text)
    text = _EMPHASIS.sub("", text)
    text = text.replace("|", ", ")
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("So", "Cs", "Co") and ch != "️")
    lines = []
    for line in text.splitlines():
        line = re.sub(r"\s+", " ", line).strip(" ,")
        if not line:
            continue
        lines.append(line if line[-1] in ".!?…:;" else line + ".")
    out = " ".join(lines)
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)
    return re.sub(r"([.!?])\1+", r"\1", out).strip()


_SENTENCE = re.compile(r"(?<=[.!?…;])\s+")


def split_for_speech(text: str, first_max: int = 160, chunk_max: int = 400) -> list[str]:
    """The first sentence goes alone so speech starts fast; the rest is grouped into chunks the voice reads well."""
    pieces: list[str] = []
    for s in (x.strip() for x in _SENTENCE.split(text)):
        while len(s) > chunk_max:  # one very long sentence: cut at the last comma or space before the limit
            cut = s.rfind(", ", 0, chunk_max) + 1
            if cut < chunk_max // 2:
                cut = s.rfind(" ", 0, chunk_max)
            cut = cut if cut > chunk_max // 3 else chunk_max
            pieces.append(s[:cut + 1].strip())
            s = s[cut + 1:].strip()
        if s:
            pieces.append(s)
    out: list[str] = []
    for s in pieces:
        if len(out) == 1 and len(out[0]) < 40 and len(out[0]) + len(s) < first_max:
            out[0] += " " + s  # "Vâng." alone sounds clipped: keep a very short opener with what follows
        elif len(out) >= 2 and len(out[-1]) + len(s) < chunk_max:
            out[-1] += " " + s
        else:
            out.append(s)
    return out


# Whisper fills silence with lines it learned from video subtitles. A transcript made only of these is empty.
_PHANTOMS = [
    r"h[ãa]y (đăng ký|subscribe)", r"đăng ký kênh", r"cảm ơn (các bạn|mọi người) đã (theo dõi|xem)",
    r"hẹn gặp lại (các bạn )?(trong|ở) (những|các)? ?video", r"ghiền mì gõ", r"like (và|and) share",
    r"subtitles? by", r"thanks? (you )?for watching", r"please subscribe", r"amara\.org",
    r"phụ đề (được )?(tạo|thực hiện) bởi", r"bỏ lỡ những video",
]
_PHANTOM = re.compile("|".join(_PHANTOMS), re.I)


def drop_phantoms(text: str) -> str:
    kept = [s for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s and not _PHANTOM.search(s)]
    return " ".join(kept).strip()
