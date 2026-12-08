"""Plain text out of office documents, so every model can read a contract, a quote or a price list.

PDF goes through pypdf; Word, Excel and PowerPoint files are zip archives of XML and are read with the
standard library. A PDF that is only scanned images has no text layer: the caller is told so.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from agentx.core.errors import AppError

DOCUMENT_TYPES = {".pdf", ".docx", ".xlsx", ".xlsm", ".pptx"}
MAX_FILE = 40 * 1024 * 1024
MAX_CHARS = 60_000

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def is_document(path: str | Path) -> bool:
    return Path(path).suffix.lower() in DOCUMENT_TYPES


def extract_text(path: Path, max_chars: int = MAX_CHARS) -> str:
    """The document's text, cut to ``max_chars`` with a note when it is longer."""
    if path.stat().st_size > MAX_FILE:
        raise AppError("Tệp quá lớn để đọc (tối đa 40 MB)")
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            text = _pdf(path)
        elif ext == ".docx":
            text = _docx(path)
        elif ext in (".xlsx", ".xlsm"):
            text = _xlsx(path)
        elif ext == ".pptx":
            text = _pptx(path)
        else:
            raise AppError(f"Chưa đọc được loại tệp {ext}")
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError) as exc:
        raise AppError(f"Tệp {path.name} bị hỏng hoặc không đúng định dạng") from exc
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        if ext == ".pdf":
            return "(PDF này không có lớp chữ, có thể là ảnh scan. Hãy gửi ảnh chụp các trang để đọc.)"
        if ext == ".pptx":
            return "(Các trang chiếu chỉ có hình ảnh, không có chữ để đọc. Hãy gửi ảnh chụp trang chiếu để đọc.)"
        return "(Tệp không có chữ.)"
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n\n[… đã cắt, tệp còn khoảng {len(text) - max_chars:,} ký tự nữa]"
    return text


def _pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # pragma: no cover - pypdf is in requirements.txt
        raise AppError("Chưa cài thư viện đọc PDF (pypdf)") from exc
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise AppError("PDF có mật khẩu, chưa đọc được")
        pages = []
        for i, page in enumerate(reader.pages, 1):
            body = (page.extract_text() or "").strip()
            if body:
                pages.append(f"--- Trang {i} ---\n{body}")
        return "\n\n".join(pages)
    except PdfReadError as exc:
        raise AppError(f"PDF {path.name} bị hỏng: {exc}") from exc


def _docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
    out: list[str] = []
    body = root.find(f"{W}body")
    for block in (body if body is not None else []):
        if block.tag == f"{W}p":
            out.append(_para(block))
        elif block.tag == f"{W}tbl":
            for row in block.iter(f"{W}tr"):
                cells = [" ".join(_para(p) for p in tc.iter(f"{W}p")).strip() for tc in row.findall(f"{W}tc")]
                out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def _para(p: ElementTree.Element) -> str:
    parts = []
    for el in p.iter():
        if el.tag == f"{W}t" and el.text:
            parts.append(el.text)
        elif el.tag == f"{W}tab":
            parts.append("\t")
        elif el.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts)


def _xlsx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{S}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{S}t")))
        book = ElementTree.fromstring(z.read("xl/workbook.xml"))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for rel in ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels")):
                rels[rel.get("Id")] = rel.get("Target", "")
        out: list[str] = []
        for sheet in book.iter(f"{S}sheet"):
            target = rels.get(sheet.get(f"{R}id") or "", "")
            target = target.lstrip("/")
            part = target if target.startswith("xl/") else "xl/" + target
            if part not in names:
                continue
            rows = []
            for row in ElementTree.fromstring(z.read(part)).iter(f"{S}row"):
                cells = []
                for c in row.findall(f"{S}c"):
                    kind = c.get("t")
                    v = c.find(f"{S}v")
                    if kind == "inlineStr":
                        cells.append("".join(t.text or "" for t in c.iter(f"{S}t")))
                    elif v is None or v.text is None:
                        cells.append("")
                    elif kind == "s":
                        i = int(v.text)
                        cells.append(shared[i] if i < len(shared) else "")
                    elif kind == "b":
                        cells.append("TRUE" if v.text == "1" else "FALSE")
                    else:
                        cells.append(v.text)
                while cells and not cells[-1]:
                    cells.pop()
                if cells:
                    rows.append(" | ".join(cells))
            out.append(f"## Trang tính: {sheet.get('name')}\n" + ("\n".join(rows) if rows else "(trống)"))
        return "\n\n".join(out)


def _pptx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                        key=lambda n: int(re.findall(r"\d+", n)[-1]))
        out = []
        for i, name in enumerate(slides, 1):
            root = ElementTree.fromstring(z.read(name))
            lines = ["".join(t.text or "" for t in p.iter(f"{A}t")) for p in root.iter(f"{A}p")]
            body = "\n".join(line for line in lines if line.strip())
            if body:
                out.append(f"--- Trang chiếu {i} ---\n{body}")
        return "\n\n".join(out)
