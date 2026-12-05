"""A brain: a folder of markdown files (Obsidian compatible).

Every path that comes from a user or a model goes through ``resolve()``, which refuses
anything outside the brain root (``..``, absolute paths, symlinks pointing out).
"""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from typing import Any

import yaml

from agentx.core.errors import AppError, Forbidden, NotFound

HIDDEN = {".git", ".obsidian", ".trash", "__pycache__", ".agentx"}
TEXT_EXT = {".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".html", ".css", ".js", ".ts", ".py", ".toml", ".xml"}
MAX_READ = 2_000_000

STANDARD_STRUCTURE: dict[str, str] = {
    "CLAUDE.md": "# Cấu trúc bộ não\n\nBộ não này là một kho ghi chú markdown do AgentX quản lý.\n\n"
                 "- `memory/` trí nhớ dài hạn: mục lục `MEMORY.md` + mỗi điều một file trong `memory/facts/`\n"
                 "- `sources/` ghi chú gốc (nguồn sự thật)\n- `wiki/` kiến thức đã chắt lọc, nối bằng [[wikilink]]\n"
                 "- `agents/` trợ lý, `workflows/` quy trình nhiều bước, `skills/<slug>/SKILL.md` kỹ năng\n",
    "memory/MEMORY.md": "# Trí nhớ\n\n<!-- Mỗi dòng một ký ức: - [Tiêu đề](facts/file.md) - gợi ý -->\n",
    "wiki/index.md": "# Wiki\n\nBắt đầu từ đây. Nối các ghi chú bằng [[wikilink]].\n",
    "sources/README.md": "# Nguồn\n\nThả ghi chú thô, bài viết, bản ghi cuộc họp vào đây.\n",
    "agents/assistant.md": "---\nname: Trợ lý\nrole: Trợ lý đa năng\nmodel: ''\ncolor: '#4680FF'\n"
                           "skills: []\n---\nBạn là trợ lý thân thiện, chính xác. Trả lời ngắn gọn và hành động khi được nhờ.\n",
    "agents/researcher.md": "---\nname: Nhà nghiên cứu\nrole: Tìm và tóm tắt thông tin\nmodel: ''\n"
                            "color: '#2CA87F'\nskills: [summarize]\n---\nBạn nghiên cứu một chủ đề, ghi rõ nguồn đã đọc và viết "
                            "bản tóm tắt có cấu trúc vào wiki khi hữu ích.\n",
    "workflows/daily-brief.md": "---\nname: Bản tin buổi sáng\ndescription: Tổng hợp việc đang mở và lên kế hoạch trong ngày\n"
                                "steps:\n  - agent: researcher\n    prompt: Liệt kê những việc đang mở trong bộ não và trong nhiệm vụ.\n"
                                "  - agent: assistant\n    prompt: Biến kết quả bước trước thành kế hoạch hôm nay gồm 5 gạch đầu dòng.\n"
                                "---\n",
    "skills/summarize/SKILL.md": "---\nname: summarize\ndescription: Tóm tắt tài liệu hoặc cuộc trò chuyện thành ý chính, "
                                 "quyết định và việc cần làm tiếp.\n---\n# Tóm tắt\n\n1. Đọc hết nội dung.\n"
                                 "2. Viết 3-7 ý chính.\n3. Liệt kê quyết định và việc cần làm tiếp.\n",
    "inbox/.keep": "",
    "attachments/.keep": "",
}


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    if text.startswith("---"):
        m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", text, flags=re.S)
        if m:
            try:
                meta = yaml.safe_load(m.group(1)) or {}
                if isinstance(meta, dict):
                    return meta, m.group(2)
            except yaml.YAMLError:
                pass
    return {}, text


def join_frontmatter(meta: dict[str, Any], body: str) -> str:
    if not meta:
        return body
    return "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n" + body.lstrip("\n")


class Vault:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    @property
    def name(self) -> str:
        return self.root.name

    def ensure_scaffold(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for rel, content in STANDARD_STRUCTURE.items():
            p = self.root / rel
            if not p.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")

    def resolve(self, rel: str) -> Path:
        rel = (rel or "").replace("\\", "/").strip().lstrip("/")
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise Forbidden("Đường dẫn nằm ngoài bộ não")
        return p

    def rel(self, p: Path) -> str:
        return p.resolve().relative_to(self.root).as_posix()

    # ---- reading ---------------------------------------------------------------------------
    def tree(self, rel: str = "") -> list[dict[str, Any]]:
        base = self.resolve(rel)
        if not base.is_dir():
            raise NotFound("Không tìm thấy thư mục")
        out = []
        for p in sorted(base.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
            if p.name in HIDDEN or p.name == ".keep":
                continue
            st = p.stat()
            out.append({"name": p.name, "path": self.rel(p), "type": "dir" if p.is_dir() else "file",
                        "size": st.st_size, "modified": st.st_mtime})
        return out

    def read(self, rel: str) -> str:
        p = self.resolve(rel)
        if not p.is_file():
            raise NotFound(f"Không tìm thấy file: {rel}")
        if p.stat().st_size > MAX_READ:
            raise AppError("File quá lớn để mở")
        return p.read_text(encoding="utf-8", errors="replace")

    def exists(self, rel: str) -> bool:
        return self.resolve(rel).exists()

    def iter_markdown(self):
        for p in self.root.rglob("*.md"):
            if any(part in HIDDEN for part in p.relative_to(self.root).parts):
                continue
            yield p

    def search(self, query: str, limit: int = 30) -> list[dict[str, Any]]:
        q = query.lower().strip()
        if not q:
            return []
        hits = []
        for p in self.iter_markdown():
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            low = text.lower()
            score = (5 if q in p.stem.lower() else 0) + low.count(q)
            if score:
                i = low.find(q)
                snippet = text[max(0, i - 60): i + 120].replace("\n", " ") if i >= 0 else text[:160]
                hits.append({"path": self.rel(p), "title": p.stem, "score": score, "snippet": snippet})
        hits.sort(key=lambda h: -h["score"])
        return hits[:limit]

    # ---- writing ---------------------------------------------------------------------------
    def write(self, rel: str, content: str) -> dict[str, Any]:
        p = self.resolve(rel)
        if p == self.root:
            raise AppError("Cần nhập tên file")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return {"path": self.rel(p), "size": p.stat().st_size, "modified": time.time()}

    def write_bytes(self, rel: str, data: bytes) -> dict[str, Any]:
        p = self.resolve(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return {"path": self.rel(p), "size": len(data)}

    def mkdir(self, rel: str) -> None:
        self.resolve(rel).mkdir(parents=True, exist_ok=True)

    def move(self, src: str, dst: str) -> str:
        s, d = self.resolve(src), self.resolve(dst)
        if not s.exists():
            raise NotFound("Không tìm thấy nguồn")
        if d.exists():
            raise AppError("Đích đã tồn tại")
        d.parent.mkdir(parents=True, exist_ok=True)
        s.rename(d)
        return self.rel(d)

    def delete(self, rel: str) -> None:
        """Soft delete into .trash so nothing the user wrote is lost by one click."""
        p = self.resolve(rel)
        if p == self.root:
            raise Forbidden("Không thể xoá thư mục gốc của bộ não")
        if not p.exists():
            raise NotFound("Không tìm thấy")
        trash = self.root / ".trash" / time.strftime("%Y%m%d-%H%M%S")
        target = trash / self.rel(p)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(target))

    def stats(self) -> dict[str, int]:
        notes = list(self.iter_markdown())
        return {
            "notes": len(notes),
            "wiki": sum(1 for p in notes if self.rel(p).startswith("wiki/")),
            "sources": sum(1 for p in notes if self.rel(p).startswith("sources/")),
            "memories": sum(1 for p in notes if self.rel(p).startswith("memory/facts/")),
        }


class BrainRegistry:
    """Lists, creates and resolves brains inside ``brains_dir``."""

    def __init__(self, brains_dir: Path) -> None:
        self.dir = brains_dir
        self.dir.mkdir(parents=True, exist_ok=True)

    def names(self) -> list[str]:
        return sorted(p.name for p in self.dir.iterdir() if p.is_dir() and not p.name.startswith("."))

    def get(self, name: str) -> Vault:
        if not name or "/" in name or "\\" in name or name.startswith("."):
            raise AppError("Tên bộ não không hợp lệ")
        v = Vault(self.dir / name)
        if not v.root.exists():
            raise NotFound(f"Không tìm thấy bộ não: {name}")
        return v

    def create(self, name: str) -> Vault:
        name = name.strip()
        if not re.fullmatch(r"[\w\- ]{1,60}", name, flags=re.UNICODE):
            raise AppError("Tên bộ não chỉ gồm chữ, số, khoảng trắng, - và _")
        v = Vault(self.dir / name)
        v.ensure_scaffold()
        return v
