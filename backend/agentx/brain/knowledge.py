"""Knowledge built on top of a vault: wikilink graph, memory, skills, agents, workflows."""
from __future__ import annotations

import re
import unicodedata
import time
from typing import Any

from agentx.brain.vault import Vault, join_frontmatter, split_frontmatter
from agentx.core.errors import AppError, NotFound

WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
MDLINK = re.compile(r"\]\(([^)]+\.md)\)")


def slugify(text: str) -> str:
    """ASCII file-safe slug; Vietnamese accents are folded ("Sở thích" -> "so-thich")."""
    folded = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9\s_-]", "", folded).strip()
    return re.sub(r"[\s_]+", "-", s)[:60] or f"item-{int(time.time())}"


# ---- graph -----------------------------------------------------------------------------------
def build_graph(vault: Vault) -> dict[str, Any]:
    files = {p: vault.rel(p) for p in vault.iter_markdown()}
    by_stem: dict[str, str] = {}
    for p, rel in files.items():
        by_stem.setdefault(p.stem.lower(), rel)
    nodes: dict[str, dict[str, Any]] = {}
    links: list[dict[str, str]] = []
    for p, rel in files.items():
        group = rel.split("/")[0] if "/" in rel else "root"
        nodes[rel] = {"id": rel, "label": p.stem, "group": group, "degree": 0, "size": p.stat().st_size}
    for p, rel in files.items():
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        targets = {m.strip().lower().split("/")[-1].removesuffix(".md") for m in WIKILINK.findall(text)}
        targets |= {m.split("/")[-1].removesuffix(".md").lower() for m in MDLINK.findall(text)}
        for t in targets:
            dst = by_stem.get(t)
            if dst and dst != rel:
                links.append({"source": rel, "target": dst})
                nodes[rel]["degree"] += 1
                nodes[dst]["degree"] += 1
    return {"nodes": list(nodes.values()), "links": links}


# ---- memory ----------------------------------------------------------------------------------
class MemoryStore:
    INDEX = "memory/MEMORY.md"

    def __init__(self, vault: Vault) -> None:
        self.vault = vault

    def index_text(self) -> str:
        return self.vault.read(self.INDEX) if self.vault.exists(self.INDEX) else ""

    def list(self) -> list[dict[str, Any]]:
        base = self.vault.resolve("memory/facts")
        if not base.exists():
            return []
        out = []
        for p in sorted(base.glob("*.md"), key=lambda x: -x.stat().st_mtime):
            meta, body = split_frontmatter(p.read_text(encoding="utf-8", errors="ignore"))
            out.append({"slug": p.stem, "title": meta.get("title", p.stem), "type": meta.get("type", "fact"),
                        "body": body.strip(), "created": meta.get("created", ""), "modified": p.stat().st_mtime})
        return out

    def save(self, title: str, body: str, kind: str = "fact") -> dict[str, Any]:
        slug = slugify(title)
        rel = f"memory/facts/{slug}.md"
        meta = {"title": title, "type": kind, "created": time.strftime("%Y-%m-%d %H:%M")}
        self.vault.write(rel, join_frontmatter(meta, body.strip() + "\n"))
        self._rebuild_index()
        return {"slug": slug, "path": rel, "title": title}

    def delete(self, slug: str) -> None:
        rel = f"memory/facts/{slug}.md"
        if not self.vault.exists(rel):
            raise NotFound("Không tìm thấy ký ức")
        self.vault.delete(rel)
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        lines = ["# Trí nhớ", "", "<!-- AgentX tự dựng lại file này. Mỗi dòng một ký ức. -->"]
        for m in self.list():
            hook = m["body"].splitlines()[0][:100] if m["body"] else ""
            lines.append(f"- [{m['title']}](facts/{m['slug']}.md) - {hook}")
        self.vault.write(self.INDEX, "\n".join(lines) + "\n")


# ---- skills ----------------------------------------------------------------------------------
class SkillStore:
    def __init__(self, vault: Vault) -> None:
        self.vault = vault

    def list(self, disabled: set[str] | None = None) -> list[dict[str, Any]]:
        disabled = disabled or set()
        base = self.vault.resolve("skills")
        out = []
        if base.exists():
            for d in sorted(base.iterdir()):
                f = d / "SKILL.md"
                if d.is_dir() and f.exists():
                    meta, body = split_frontmatter(f.read_text(encoding="utf-8", errors="ignore"))
                    out.append({"slug": d.name, "name": meta.get("name", d.name),
                                "description": str(meta.get("description", ""))[:1024],
                                "path": f"skills/{d.name}/SKILL.md", "enabled": d.name not in disabled,
                                "body": body})
        return out

    def get(self, slug: str) -> dict[str, Any]:
        for s in self.list():
            if s["slug"] == slug:
                return s
        raise NotFound("Không tìm thấy kỹ năng")

    def save(self, slug: str, name: str, description: str, body: str) -> dict[str, Any]:
        slug = slugify(slug or name)
        if len(description) > 1024:
            raise AppError("Mô tả tối đa 1024 ký tự")
        self.vault.write(f"skills/{slug}/SKILL.md",
                         join_frontmatter({"name": name, "description": description}, body))
        return self.get(slug)

    def delete(self, slug: str) -> None:
        self.vault.delete(f"skills/{slug}")

    MAX_FILES = 2000
    MAX_BYTES = 100 * 1024 * 1024  # unpacked

    def import_file(self, filename: str, data: bytes, overwrite: bool = False) -> dict[str, Any]:
        """Add a skill from a SKILL.md file or a .zip holding a skill folder (SKILL.md at the top or in one folder).
        The files next to SKILL.md (scripts, references, assets) come along. Raises a 409 when the name is taken
        and ``overwrite`` is off."""
        name = (filename or "").replace("\\", "/").split("/")[-1]
        if name.lower().endswith(".md"):
            files = {"SKILL.md": data}
            folder = ""
        elif name.lower().endswith(".zip"):
            files, folder = self._unzip(data)
        else:
            raise AppError("Chỉ nhận file .zip hoặc SKILL.md")
        meta, body = split_frontmatter(files["SKILL.md"].decode("utf-8", errors="replace"))
        if not body.strip() and not meta:
            raise AppError("SKILL.md trống")
        stem = re.sub(r"-v?\d+(\.\d+)*$", "", name.rsplit(".", 1)[0])  # my-skill-v1.2.0.zip -> my-skill
        fallback = stem if stem.upper() != "SKILL" else "skill"
        slug = slugify(str(meta.get("name") or folder or fallback))
        if not slug:
            raise AppError("Không đặt được tên cho kỹ năng: thêm name: trong SKILL.md")
        target = f"skills/{slug}"
        if self.vault.exists(f"{target}/SKILL.md"):
            if not overwrite:
                raise AppError(f"Đã có kỹ năng “{slug}”. Ghi đè?", status_code=409)
            self.vault.delete(target)
        for rel, content in files.items():
            self.vault.write_bytes(f"{target}/{rel}", content)
        return {**self.get(slug), "files": len(files)}

    def _unzip(self, data: bytes) -> tuple[dict[str, bytes], str]:
        import io
        import zipfile
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise AppError("File zip bị hỏng hoặc không phải zip") from exc
        entries = []
        for info in z.infolist():
            path = info.filename.replace("\\", "/")  # PowerShell's Compress-Archive writes backslashes
            parts = [p for p in path.split("/") if p not in ("", ".")]
            if info.is_dir() or path.endswith("/") or not parts:
                continue
            if path.startswith("/") or ".." in parts or ":" in parts[0]:
                raise AppError(f"File zip có đường dẫn không an toàn: {info.filename}")
            if parts[0] == "__MACOSX" or parts[-1] in (".DS_Store", "Thumbs.db"):
                continue
            entries.append((parts, info))
        skills = sorted((p for p, _ in entries if p[-1].upper() == "SKILL.MD"), key=len)
        if not skills:
            raise AppError("Trong file zip không có SKILL.md")
        prefix = skills[0][:-1]
        if len(skills) > 1 and len(skills[1]) == len(skills[0]):
            raise AppError("File zip có nhiều kỹ năng cùng cấp: tải lên từng kỹ năng một")
        picked = [(p[len(prefix):], i) for p, i in entries if p[:len(prefix)] == prefix]
        if len(picked) > self.MAX_FILES:
            raise AppError(f"Kỹ năng có quá nhiều file (tối đa {self.MAX_FILES})")
        if sum(i.file_size for _, i in picked) > self.MAX_BYTES:
            raise AppError("Kỹ năng quá lớn khi giải nén (tối đa 100 MB)")
        files: dict[str, bytes] = {}
        for rel, info in picked:
            key = "/".join(rel)
            files["SKILL.md" if key.upper() == "SKILL.MD" else key] = z.read(info)
        return files, (prefix[-1] if prefix else "")


# ---- agents and workflows --------------------------------------------------------------------
class AgentStore:
    FOLDER = "agents"

    def __init__(self, vault: Vault) -> None:
        self.vault = vault

    def list(self) -> list[dict[str, Any]]:
        base = self.vault.resolve(self.FOLDER)
        if not base.exists():
            return []
        return [self._load(p.stem) for p in sorted(base.glob("*.md"))]

    def _load(self, slug: str) -> dict[str, Any]:
        rel = f"{self.FOLDER}/{slug}.md"
        if not self.vault.exists(rel):
            raise NotFound(f"Không tìm thấy trợ lý: {slug}")
        meta, body = split_frontmatter(self.vault.read(rel))
        budget = meta.get("budget") if isinstance(meta.get("budget"), dict) else {}
        judge = meta.get("judge") if isinstance(meta.get("judge"), dict) else {}
        auto = meta.get("auto") if isinstance(meta.get("auto"), dict) else {}
        return {"slug": slug, "name": meta.get("name", slug), "role": meta.get("role", ""),
                "model": meta.get("model", "") or "", "color": meta.get("color", "#4680FF"),
                "skills": meta.get("skills", []) or [], "avatar": str(meta.get("avatar", "") or ""),
                "budget": {"daily_tokens": _int(budget.get("daily_tokens")),
                           "monthly_usd": _float(budget.get("monthly_usd"))},
                "judge": {"enabled": bool(judge.get("enabled", True)),
                          "min_score": min(10, max(1, _int(judge.get("min_score")) or DEFAULT_MIN_SCORE)),
                          "retry": bool(judge.get("retry", False)),
                          "auto_approve": bool(judge.get("auto_approve", False))},
                "auto": clean_auto(auto),
                "prompt": body.strip(), "path": rel}

    def get(self, slug: str) -> dict[str, Any]:
        return self._load(slug)

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        slug = slugify(data.get("slug") or data["name"])
        budget = data.get("budget") or {}
        judge = data.get("judge") or {}
        meta = {"name": data["name"], "role": data.get("role", ""), "model": data.get("model", ""),
                "color": data.get("color", "#4680FF"), "skills": data.get("skills", []),
                "avatar": clean_avatar(data.get("avatar", "")),
                "budget": {"daily_tokens": max(0, _int(budget.get("daily_tokens"))),
                           "monthly_usd": max(0.0, _float(budget.get("monthly_usd")))},
                "judge": {"enabled": bool(judge.get("enabled", True)),
                          "min_score": min(10, max(1, _int(judge.get("min_score")) or DEFAULT_MIN_SCORE)),
                          "retry": bool(judge.get("retry", False)),
                          "auto_approve": bool(judge.get("auto_approve", False))},
                "auto": clean_auto(data.get("auto") or {})}
        self.vault.write(f"{self.FOLDER}/{slug}.md", join_frontmatter(meta, data.get("prompt", "") + "\n"))
        return self._load(slug)

    def delete(self, slug: str) -> None:
        self.vault.delete(f"{self.FOLDER}/{slug}.md")
        if self.vault.exists(f"{LessonStore.FOLDER}/{slug}.md"):
            self.vault.delete(f"{LessonStore.FOLDER}/{slug}.md")


DEFAULT_MIN_SCORE = 6
AVATAR_IMAGE = re.compile(r"^[^\x00-\x1f<>\"|?*:\\]+\.(png|jpe?g|webp|gif|svg)$", re.I)


def _int(v: Any) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _float(v: Any) -> float:
    try:
        return round(float(v or 0), 4)
    except (TypeError, ValueError):
        return 0.0


def clean_auto(auto: dict[str, Any]) -> dict[str, Any]:
    """Auto mode of an agent: off by default, every 1 to 168 hours, an optional focus line."""
    return {"enabled": bool(auto.get("enabled", False)),
            "every_hours": min(168, max(1, _int(auto.get("every_hours")) or 24)),
            "focus": str(auto.get("focus") or "")[:500]}


def clean_avatar(value: Any) -> str:
    """An avatar is an emoji (a few characters) or an image path inside the brain; anything else is dropped."""
    v = str(value or "").strip()
    if not v:
        return ""
    if AVATAR_IMAGE.match(v) and ".." not in v and not v.startswith("/"):
        return v
    return v if len(v) <= 8 and not any(ch.isalnum() and ch.isascii() for ch in v) else ""


class LessonStore:
    """Lessons an agent learned, one markdown file per agent: ``agents/lessons/<slug>.md``.

    Each lesson is one bullet ``- text <!-- source date -->`` so the owner can also edit the file in Obsidian.
    The newest lessons go into the agent's prompt (``PROMPT_LIMIT``); the file never grows past ``CAP``:
    the oldest learned lesson goes first, lessons the owner wrote are kept."""

    FOLDER = "agents/lessons"
    CAP = 40
    PROMPT_LIMIT = 12
    TEXT_MAX = 300
    SOURCES = ("owner", "judge", "feedback")
    LINE = re.compile(r"^- (.+?)\s*(?:<!--\s*(\w+)\s+([\d-]+)\s*-->)?\s*$")

    def __init__(self, vault: Vault, slug: str) -> None:
        self.vault = vault
        self.slug = slug
        self.rel = f"{self.FOLDER}/{slug}.md"

    REVOKED = "revoked"
    REVOKED_CAP = 100

    @staticmethod
    def norm(text: str) -> str:
        """Compare lessons ignoring case, Vietnamese diacritics, punctuation and spacing."""
        t = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
        t = "".join(ch for ch in t if not unicodedata.combining(ch))
        return " ".join(re.findall(r"\w+", t))

    def _all(self) -> list[dict[str, Any]]:
        if not self.vault.exists(self.rel):
            return []
        out = []
        for line in self.vault.read(self.rel).splitlines():
            m = self.LINE.match(line.strip())
            if m:
                out.append({"text": m.group(1).strip(), "source": m.group(2) or "owner", "date": m.group(3) or ""})
        return out

    def _split(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        rows = self._all()
        return [r for r in rows if r["source"] != self.REVOKED], [r for r in rows if r["source"] == self.REVOKED]

    def list(self) -> list[dict[str, Any]]:
        return [{"id": n, **r} for n, r in enumerate(self._split()[0])]

    def _write(self, items: list[dict[str, Any]], revoked: list[dict[str, Any]] | None = None) -> None:
        revoked = self._split()[1] if revoked is None else revoked
        lines = [f"# Bài học của trợ lý {self.slug}", "",
                 "Mỗi dòng là một bài học trợ lý áp dụng khi làm việc. Sửa hoặc xoá dòng nào cũng được.", ""]
        lines += [f"- {i['text']} <!-- {i['source']} {i['date']} -->" for i in items]
        if revoked:
            lines += ["", "## Đã bỏ (trợ lý không tự học lại)", ""]
            lines += [f"- {i['text']} <!-- {self.REVOKED} {i['date']} -->" for i in revoked[-self.REVOKED_CAP:]]
        self.vault.write(self.rel, "\n".join(lines) + "\n")

    def add(self, text: str, source: str = "owner") -> dict[str, Any] | None:
        """Add a lesson; returns None when it is empty, already known, or one the owner removed
        (an automatic source cannot bring back a lesson the owner deleted; the owner can)."""
        text = re.sub(r"\s+", " ", str(text)).strip().lstrip("-• ").strip()[: self.TEXT_MAX]
        if not text or "<!--" in text or "-->" in text:
            return None
        source = source if source in self.SOURCES else "owner"
        items, revoked = self._split()
        key = self.norm(text)
        if not key or any(self.norm(i["text"]) == key for i in items):
            return None
        if any(self.norm(r["text"]) == key for r in revoked):
            if source != "owner":
                return None
            revoked = [r for r in revoked if self.norm(r["text"]) != key]
        item = {"text": text, "source": source, "date": time.strftime("%Y-%m-%d")}
        items.append(item)
        while len(items) > self.CAP:
            learned = [i for i in items if i["source"] != "owner"]
            items.remove(learned[0] if learned else items[0])
        self._write(items, revoked)
        return item

    def update(self, idx: int, text: str) -> None:
        items, revoked = self._split()
        if not 0 <= idx < len(items):
            raise NotFound("Không tìm thấy bài học")
        text = re.sub(r"\s+", " ", text).strip()[: self.TEXT_MAX]
        if not text or "<!--" in text:
            raise AppError("Bài học không được để trống")
        items[idx] = {**items[idx], "text": text, "source": "owner"}
        self._write(items, revoked)

    def delete(self, idx: int) -> None:
        """Remove a lesson and remember it as revoked, so the judge or feedback cannot learn it again."""
        items, revoked = self._split()
        if not 0 <= idx < len(items):
            raise NotFound("Không tìm thấy bài học")
        gone = items.pop(idx)
        key = self.norm(gone["text"])
        revoked = [r for r in revoked if self.norm(r["text"]) != key]
        revoked.append({"text": gone["text"], "source": self.REVOKED, "date": time.strftime("%Y-%m-%d")})
        self._write(items, revoked)

    def prompt_text(self) -> str:
        return "\n".join(f"- {i['text']}" for i in self.list()[-self.PROMPT_LIMIT:])


class WorkflowStore:
    FOLDER = "workflows"

    def __init__(self, vault: Vault) -> None:
        self.vault = vault

    def list(self) -> list[dict[str, Any]]:
        base = self.vault.resolve(self.FOLDER)
        if not base.exists():
            return []
        return [self.get(p.stem) for p in sorted(base.glob("*.md"))]

    def get(self, slug: str) -> dict[str, Any]:
        rel = f"{self.FOLDER}/{slug}.md"
        if not self.vault.exists(rel):
            raise NotFound("Không tìm thấy quy trình")
        meta, body = split_frontmatter(self.vault.read(rel))
        steps = [s for s in (meta.get("steps") or []) if isinstance(s, dict) and s.get("prompt")]
        return {"slug": slug, "name": meta.get("name", slug), "description": meta.get("description", ""),
                "steps": steps, "notes": body.strip(), "path": rel}

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        slug = slugify(data.get("slug") or data["name"])
        steps = [{"agent": s.get("agent") or "", "prompt": s["prompt"]} for s in data.get("steps", []) if s.get("prompt")]
        if not steps:
            raise AppError("Quy trình cần ít nhất một bước")
        meta = {"name": data["name"], "description": data.get("description", ""), "steps": steps}
        self.vault.write(f"{self.FOLDER}/{slug}.md", join_frontmatter(meta, data.get("notes", "")))
        return self.get(slug)

    def delete(self, slug: str) -> None:
        self.vault.delete(f"{self.FOLDER}/{slug}.md")


class TeamStore:
    """Teams live in the brain as ``teams/<slug>.md``: settings in the frontmatter, notes for the lead in the body.

    A team is a lead agent (plans, reviews every step, writes the final result) plus the members it may hand
    steps to. The lead is always a member too.
    """
    FOLDER = "teams"
    MAX_MEMBERS = 8

    def __init__(self, vault: Vault) -> None:
        self.vault = vault

    def list(self) -> list[dict[str, Any]]:
        base = self.vault.resolve(self.FOLDER)
        if not base.exists():
            return []
        return [self.get(p.stem) for p in sorted(base.glob("*.md"))]

    def get(self, slug: str) -> dict[str, Any]:
        rel = f"{self.FOLDER}/{slug}.md"
        if not self.vault.exists(rel):
            raise NotFound("Không tìm thấy đội")
        meta, body = split_frontmatter(self.vault.read(rel))
        return {"slug": slug, **self._clean(meta), "notes": body.strip(), "path": rel}

    @classmethod
    def _clean(cls, data: dict[str, Any]) -> dict[str, Any]:
        lead = str(data.get("lead") or "").strip()
        members: list[dict[str, str]] = []
        for m in data.get("members") or []:
            agent = str((m or {}).get("agent") or "").strip() if isinstance(m, dict) else str(m or "").strip()
            if agent and agent not in {x["agent"] for x in members}:
                members.append({"agent": agent, "duty": str((m or {}).get("duty") or "").strip()[:300]
                                if isinstance(m, dict) else ""})
        if lead and lead not in {m["agent"] for m in members}:
            members.insert(0, {"agent": lead, "duty": ""})
        review = data.get("review") if isinstance(data.get("review"), dict) else {}
        return {
            "name": str(data.get("name") or "").strip(), "description": str(data.get("description") or "").strip(),
            "lead": lead, "members": members[: cls.MAX_MEMBERS],
            "approve_plan": bool(data.get("approve_plan", False)),
            # what members may do while working a step: suggest = read only, auto = also write in the brain,
            # full = also shell and risky tools (same three modes as a chat turn)
            "mode": data.get("mode") if data.get("mode") in ("suggest", "auto", "full") else "auto",
            "parallel": bool(data.get("parallel", True)),
            "max_steps": min(10, max(1, _int(data.get("max_steps")) or 6)),
            "review": {"enabled": bool(review.get("enabled", True)),
                       "min_score": min(10, max(1, _int(review.get("min_score")) or 7)),
                       "retries": min(3, max(0, _int(review.get("retries")) if review.get("retries") is not None else 1))},
        }

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        clean = self._clean(data)
        if not clean["name"]:
            raise AppError("Đội cần có tên")
        if not clean["lead"]:
            raise AppError("Chọn một trợ lý làm trưởng nhóm")
        slug = slugify(data.get("slug") or clean["name"])
        self.vault.write(f"{self.FOLDER}/{slug}.md", join_frontmatter(clean, str(data.get("notes") or "").strip() + "\n"))
        return self.get(slug)

    def delete(self, slug: str) -> None:
        self.vault.delete(f"{self.FOLDER}/{slug}.md")
