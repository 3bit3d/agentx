"""Text out of PDF, Word, Excel and PowerPoint files, for the assistant (brain_read) and the customer bots."""
import asyncio
import zipfile

import pytest

from agentx.brain.documents import extract_text, is_document
from agentx.core.errors import AppError
from agentx.services import grounding
from agentx.tools.registry import ToolContext

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def make_docx(path):
    body = (f'<w:document {W}><w:body>'
            '<w:p><w:r><w:t>Hợp đồng cung cấp cà phê</w:t></w:r></w:p>'
            '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Sản phẩm</w:t></w:r></w:p></w:tc>'
            '<w:tc><w:p><w:r><w:t>Giá</w:t></w:r></w:p></w:tc></w:tr>'
            '<w:tr><w:tc><w:p><w:r><w:t>Arabica</w:t></w:r></w:p></w:tc>'
            '<w:tc><w:p><w:r><w:t>250.000đ</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
            '</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", body)


def make_xlsx(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {S} {R}><sheets><sheet name="Bảng giá" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst {S}><si><t>Món</t></si><si><t>Cold brew</t></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml",
                   f'<worksheet {S}><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>Giá</t></is></c></row>'
                   '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2"><v>45000</v></c></row></sheetData></worksheet>')


def make_pptx(path):
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    with zipfile.ZipFile(path, "w") as z:
        for i, line in ((1, "Kế hoạch Tết"), (2, "Ngân sách 20 triệu")):
            z.writestr(f"ppt/slides/slide{i}.xml", f'<p:sld xmlns:p="p" {a}><a:p><a:r><a:t>{line}</a:t></a:r></a:p></p:sld>')


def make_pdf(path, text="Bao gia thang 12: Arabica 250000"):
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)
    path.write_bytes(out)


def test_extract_each_type(tmp_path):
    make_docx(tmp_path / "a.docx")
    make_xlsx(tmp_path / "b.xlsx")
    make_pptx(tmp_path / "c.pptx")
    make_pdf(tmp_path / "d.pdf")
    doc = extract_text(tmp_path / "a.docx")
    assert "Hợp đồng cung cấp cà phê" in doc and "| Arabica | 250.000đ |" in doc
    sheet = extract_text(tmp_path / "b.xlsx")
    assert "Trang tính: Bảng giá" in sheet and "Món | Giá" in sheet and "Cold brew | 45000" in sheet
    slides = extract_text(tmp_path / "c.pptx")
    assert "Trang chiếu 1" in slides and "Ngân sách 20 triệu" in slides
    assert "Arabica 250000" in extract_text(tmp_path / "d.pdf")
    assert is_document("x/Y.PDF") and not is_document("note.md")


def test_bad_and_long_files(tmp_path):
    (tmp_path / "bad.docx").write_bytes(b"not a zip")
    with pytest.raises(AppError):
        extract_text(tmp_path / "bad.docx")
    make_pdf(tmp_path / "long.pdf", "x" * 300)
    assert "đã cắt" in extract_text(tmp_path / "long.pdf", max_chars=100)


def test_brain_read_and_bot_grounding(container):
    brain = container.settings.get("active_brain")
    vault = container.brains.get(brain)
    (vault.root / "sources").mkdir(exist_ok=True)
    make_xlsx(vault.root / "sources" / "bang-gia.xlsx")
    ctx = ToolContext(brain=brain, actor="test", mode="auto")
    ok, out = asyncio.run(container.tools.call(ctx, "brain_read", {"path": "sources/bang-gia.xlsx"}))
    assert ok and "Cold brew | 45000" in out
    hits = grounding.search(vault, ["sources"], "cold brew giá bao nhiêu")
    assert any(rel == "sources/bang-gia.xlsx" and "Cold brew" in text for rel, text in hits)
