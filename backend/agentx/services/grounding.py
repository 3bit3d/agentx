"""Find the parts of the owner's documents that answer a customer's question.

Only the folders the bot is allowed to read are searched; ``memory/``, ``agents/``, ``workflows/``, ``skills/`` and
``inbox/`` are never searched, whatever the owner picks, because they hold the owner's private notes, prompts and
uploads. Documents are cut at headings and scored by matching words, accent-insensitive and weighted by rarity,
so "giá ship" finds "Giá giao hàng" sections that mention "ship".
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from agentx.brain.documents import extract_text, is_document
from agentx.brain.vault import Vault
from agentx.core.errors import AppError

NEVER = {"memory", "agents", "workflows", "skills", "inbox", ".trash"}
CHUNK = 1500
BUDGET = 7000
MAX_FILES = 600
STOP = set("la va cua co cho khong nhe a o thi ma voi nhung cac mot nay do de den tu duoc em anh chi ban minh "
           "the and or of to in is are for on with what how do does i you".split())


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower()).replace("đ", "d")
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", fold(text)) if len(w) > 1 and w not in STOP]


def allowed_folders(folders: list[str]) -> list[str]:
    out = []
    for f in folders:
        f = (f or "").replace("\\", "/").strip().strip("/")
        if f and f.split("/")[0] not in NEVER and ".." not in f.split("/"):
            out.append(f)
    return out


_DOC_CACHE: dict[str, tuple[float, int, str]] = {}


def _document_text(p) -> str:
    """A PDF, Word or Excel file's text, kept until the file changes (parsing a PDF per message is slow)."""
    st = p.stat()
    hit = _DOC_CACHE.get(str(p))
    if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
        return hit[2]
    text = extract_text(p)
    _DOC_CACHE[str(p)] = (st.st_mtime, st.st_size, text)
    return text


def chunks(vault: Vault, folders: list[str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    seen = 0
    for folder in allowed_folders(folders):
        try:
            base = vault.resolve(folder)
        except Exception:
            continue
        files = [base] if base.is_file() else (sorted(base.rglob("*.md")) + sorted(base.rglob("*.txt"))
                                               + sorted(f for f in base.rglob("*") if is_document(f)))
        for p in files:
            if seen >= MAX_FILES:
                return out
            rel = vault.rel(p)
            if rel.split("/")[0] in NEVER:
                continue
            seen += 1
            try:
                text = _document_text(p) if is_document(p) else p.read_text(encoding="utf-8", errors="replace")
            except (OSError, AppError):
                continue
            text = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.S)
            for part in re.split(r"\n(?=#{1,3} )", text):
                part = part.strip()
                while part:
                    out.append((rel, part[:CHUNK]))
                    part = part[CHUNK:]
    return out


def search(vault: Vault, folders: list[str], question: str, budget: int = BUDGET) -> list[tuple[str, str]]:
    pieces = chunks(vault, folders)
    query = Counter(words(question))
    if not pieces or not query:
        return []
    docs = [set(words(text)) for _, text in pieces]
    n = len(docs)
    df = Counter(w for d in docs for w in d if w in query)
    scored = []
    for (rel, text), terms in zip(pieces, docs):
        name_terms = set(words(Path(rel).stem))
        score = sum(math.log(1 + n / (1 + df[w])) * (1.5 if w in name_terms else 1)
                    for w in query if w in terms or w in name_terms)
        if score > 0:
            scored.append((score, rel, text))
    scored.sort(key=lambda x: -x[0])
    picked, used = [], 0
    for _, rel, text in scored:
        if used + len(text) > budget:
            continue
        picked.append((rel, text))
        used += len(text)
    return picked
