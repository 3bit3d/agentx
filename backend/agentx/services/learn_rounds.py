"""Every time AgentX learns on its own (memories from recent chats, a lesson from a judge score or from your
feedback) the files it changed are written down as one *round*, with their text before and after. Undo puts the
files back as they were before that round, in one click.

A file you edited by hand after the round is not overwritten silently: undo stops and names it, and you can undo
anyway (``force``).
"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Iterator

from agentx.brain.vault import Vault
from agentx.core.errors import AppError, NotFound

if TYPE_CHECKING:
    from agentx.container import Container

KEEP = 200  # rounds kept; older ones can no longer be undone
MAX_FILE = 512 * 1024


def snapshot(vault: Vault, folder: str) -> dict[str, str]:
    """Text of every markdown file under ``folder`` (one level of sub-folders is plenty for memory and lessons)."""
    base = vault.resolve(folder)
    out: dict[str, str] = {}
    if base.is_file():
        return {folder: base.read_text(encoding="utf-8", errors="replace")}
    if base.is_dir():
        for p in base.rglob("*.md"):
            if p.is_file() and p.stat().st_size <= MAX_FILE:
                out[vault.rel(p)] = p.read_text(encoding="utf-8", errors="replace")
    return out


def _diff(before: dict[str, str], after: dict[str, str]) -> list[dict[str, Any]]:
    return [{"rel": rel, "before": before.get(rel), "after": after.get(rel)}
            for rel in sorted(set(before) | set(after)) if before.get(rel) != after.get(rel)]


class LearnRounds:
    def __init__(self, c: "Container") -> None:
        self.c = c

    @contextmanager
    def round(self, brain: str, kind: str, title: str, folder: str, ref: str = "") -> Iterator[dict[str, Any]]:
        """Wrap the writes of one learning step. Yields a dict where the caller may refine ``title``."""
        vault = self.c.brains.get(brain)
        before = snapshot(vault, folder)
        info = {"title": title}
        yield info
        files = _diff(before, snapshot(vault, folder))
        if files:
            self.c.db.execute("INSERT INTO learn_rounds(brain, kind, title, ref, files, created_at) VALUES(?,?,?,?,?,?)",
                              (brain, kind, str(info["title"])[:200], ref, json.dumps(files, ensure_ascii=False),
                               time.time()))
            self.c.db.execute("DELETE FROM learn_rounds WHERE id NOT IN (SELECT id FROM learn_rounds ORDER BY id DESC "
                              "LIMIT ?)", (KEEP,))

    def list(self, brain: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        where, args = ("WHERE brain=?", (brain,)) if brain else ("", ())
        rows = self.c.db.query(f"SELECT * FROM learn_rounds {where} ORDER BY id DESC LIMIT ?", (*args, limit))
        out = []
        for r in rows:
            files = json.loads(r.pop("files") or "[]")
            r["files"] = [{"rel": f["rel"], "change": "added" if f["before"] is None else
                           "removed" if f["after"] is None else "changed"} for f in files]
            out.append(r)
        return out

    def undo(self, rid: int, force: bool = False) -> dict[str, Any]:
        row = self.c.db.one("SELECT * FROM learn_rounds WHERE id=?", (rid,))
        if not row:
            raise NotFound("Không tìm thấy lượt học này")
        if row["undone_at"]:
            raise AppError("Lượt học này đã được hoàn tác rồi")
        vault = self.c.brains.get(row["brain"])
        files = json.loads(row["files"] or "[]")
        current = {f["rel"]: (vault.read(f["rel"]) if vault.exists(f["rel"]) else None) for f in files}
        touched = [f["rel"] for f in files if current[f["rel"]] != f["after"]]
        if touched and not force:
            raise AppError("Các tệp này đã đổi sau lượt học, hoàn tác sẽ ghi đè: " + ", ".join(touched), 409)
        for f in files:
            if f["before"] is None:
                if vault.exists(f["rel"]):
                    vault.delete(f["rel"])
            else:
                vault.write(f["rel"], f["before"])
        self.c.db.execute("UPDATE learn_rounds SET undone_at=? WHERE id=?", (time.time(), rid))
        self.c.bus.publish("memory.changed", {})
        return {"ok": True, "files": [f["rel"] for f in files]}
