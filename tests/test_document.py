import io

from audit_agent.document import DOCX, PDF, build_document, decode_text, truncate


def test_decode_cp1251():
    assert decode_text("Привет".encode("cp1251")) == "Привет"


def test_docx_with_table():
    import docx

    d = docx.Document()
    d.add_paragraph("Раздел 1")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "DN", "50"
    buf = io.BytesIO()
    d.save(buf)
    doc = build_document("spec.docx", DOCX, buf.getvalue())
    assert "Раздел 1" in doc.text and "DN | 50" in doc.text


def test_pdf_is_passed_as_attachment():
    doc = build_document("a.pdf", PDF, b"%PDF-1.4 fake")
    assert doc.attachment[0] == PDF and doc.has_content


def test_unsupported_format_is_partial():
    doc = build_document("a.bin", "application/octet-stream", b"\x00")
    assert doc.partial and not doc.has_content


def test_truncate():
    doc = truncate(build_document("a.txt", "text/plain", b"x" * 100), 10)
    assert len(doc.text) == 10 and doc.partial
