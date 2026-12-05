"""Files inside one project folder: listing, reading and writing, never outside the folder.

Writes carry the version the editor last saw, so the owner's editor and an AI turn cannot silently overwrite each
other (the later writer gets a conflict instead). Line endings are kept as the file had them.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from agentx.core.errors import AppError, NotFound

MAX_READ = 2 * 1024 * 1024
HIDDEN = {".git"}
HEAVY = {"node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".cache", "target", ".mypy_cache",
         ".pytest_cache", ".ruff_cache", ".turbo", ".gradle", ".idea"}
LANGS = {"py": "python", "js": "javascript", "jsx": "javascript", "mjs": "javascript", "cjs": "javascript",
         "ts": "typescript", "tsx": "typescript", "html": "html", "htm": "html", "vue": "html", "svelte": "html",
         "css": "css", "scss": "css", "less": "css", "json": "json", "md": "markdown", "mdx": "markdown"}


class Conflict(AppError):
    status_code = 409


def version_of(p: Path) -> str:
    st = p.stat()
    return f"{st.st_mtime_ns}-{st.st_size}"


class ProjectFiles:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def path(self, rel: str, *, for_write: bool = False) -> Path:
        rel = (rel or "").replace("\\", "/").strip("/")
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise AppError("Đường dẫn nằm ngoài dự án")
        if for_write and any(part in HIDDEN for part in p.relative_to(self.root).parts):
            raise AppError("Không sửa thư mục .git từ đây, dùng tab Git")
        return p

    def rel(self, p: Path) -> str:
        return p.relative_to(self.root).as_posix()

    def list(self, rel: str = "") -> list[dict]:
        d = self.path(rel)
        if not d.is_dir():
            raise NotFound("Không có thư mục này")
        out = []
        try:
            entries = list(os.scandir(d))
        except OSError as exc:
            raise AppError(f"Không đọc được thư mục: {exc.strerror}") from exc
        for e in entries:
            if e.name in HIDDEN:
                continue
            try:
                is_dir = e.is_dir()
                size = 0 if is_dir else e.stat().st_size
            except OSError:
                continue
            out.append({"name": e.name, "path": self.rel(Path(e.path)), "dir": is_dir, "size": size,
                        "heavy": is_dir and e.name in HEAVY})
        out.sort(key=lambda x: (not x["dir"], x["name"].lower()))
        return out

    def read(self, rel: str) -> dict:
        p = self.path(rel)
        if not p.is_file():
            raise NotFound("Không có tệp này")
        size = p.stat().st_size
        info = {"path": self.rel(p), "size": size, "version": version_of(p),
                "language": LANGS.get(p.suffix.lower().lstrip("."), "")}
        if size > MAX_READ:
            return {**info, "too_big": True, "content": ""}
        raw = p.read_bytes()
        if b"\0" in raw[:8000]:
            return {**info, "binary": True, "content": ""}
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
            info["encoding"] = "latin-1"
        eol = "crlf" if "\r\n" in text else "lf"
        return {**info, "eol": eol, "content": text.replace("\r\n", "\n")}

    def write(self, rel: str, content: str, version: str | None = None, eol: str | None = None) -> dict:
        p = self.path(rel, for_write=True)
        if p.is_dir():
            raise AppError("Đây là thư mục")
        if version and p.exists() and version_of(p) != version:
            raise Conflict("Tệp vừa bị thay đổi ở nơi khác (có thể bởi AI). Tải lại hoặc ghi đè.")
        if version and not p.exists():
            raise Conflict("Tệp vừa bị xoá ở nơi khác.")
        if eol is None and p.exists():
            try:
                eol = "crlf" if b"\r\n" in p.read_bytes()[:65536] else "lf"
            except OSError:
                eol = "lf"
        text = content.replace("\r\n", "\n")
        if eol == "crlf":
            text = text.replace("\n", "\r\n")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
        return {"path": self.rel(p), "version": version_of(p), "size": p.stat().st_size}

    def create(self, rel: str, folder: bool = False) -> dict:
        p = self.path(rel, for_write=True)
        if p.exists():
            raise AppError("Đã có tệp hoặc thư mục cùng tên")
        if folder:
            p.mkdir(parents=True)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        return {"path": self.rel(p), "dir": folder}

    def rename(self, rel: str, to: str) -> dict:
        src, dst = self.path(rel, for_write=True), self.path(to, for_write=True)
        if src == self.root:
            raise AppError("Không đổi tên thư mục gốc")
        if not src.exists():
            raise NotFound("Không có tệp này")
        if dst.exists():
            raise AppError("Đã có tệp hoặc thư mục cùng tên")
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        return {"path": self.rel(dst)}

    def delete(self, rel: str) -> None:
        p = self.path(rel, for_write=True)
        if p == self.root:
            raise AppError("Không xoá thư mục gốc")
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
        else:
            raise NotFound("Không có tệp này")

    def search(self, query: str, glob: str = "", limit: int = 200, regex: bool = False) -> list[dict]:
        """Plain text search over the project's text files (skips heavy folders and big files)."""
        if not query:
            return []
        pat = re.compile(query if regex else re.escape(query), re.IGNORECASE)
        hits: list[dict] = []
        for dirpath, dirs, files in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in HIDDEN and d not in HEAVY]
            for name in files:
                p = Path(dirpath) / name
                if glob and not p.match(glob):
                    continue
                try:
                    if p.stat().st_size > 1024 * 1024:
                        continue
                    raw = p.read_bytes()
                except OSError:
                    continue
                if b"\0" in raw[:4000]:
                    continue
                for i, line in enumerate(raw.decode("utf-8", "replace").splitlines(), 1):
                    if pat.search(line):
                        hits.append({"path": self.rel(p), "line": i, "text": line.strip()[:240]})
                        if len(hits) >= limit:
                            return hits
        return hits
