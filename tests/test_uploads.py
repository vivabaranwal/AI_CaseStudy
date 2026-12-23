import io
import os
import shutil
import zipfile

import pytest
from docx import Document
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from backend import config, extraction, extraction_worker

SENTENCE = "Quarterly revenue reached 4200 crore rupees"
needs_ocr = pytest.mark.skipif(not shutil.which("tesseract"), reason="needs Tesseract")


def page_photo(fmt, text=SENTENCE):
    image = Image.new("RGB", (1400, 400), "white")
    ImageDraw.Draw(image).text((60, 150), text, fill="black", font=ImageFont.load_default(56))
    out = io.BytesIO()
    image.save(out, fmt)
    return out.getvalue()


def text_pdf(pages=1, encrypt=None):
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4, encrypt=encrypt)
    for _ in range(pages):
        c.drawString(72, 700, SENTENCE)
        c.showPage()
    c.save()
    return out.getvalue()


def scanned_pdf(text=SENTENCE):
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    c.drawImage(ImageReader(io.BytesIO(page_photo("PNG", text))), 40, 500, width=500, height=143)
    c.save()
    return out.getvalue()


def docx():
    out = io.BytesIO()
    d = Document()
    d.add_paragraph(SENTENCE)
    d.save(out)
    return out.getvalue()


def upload(name, data):
    return [("files", (name, data, "application/pdf"))]


@pytest.mark.parametrize("name, data", [
    ("report.pdf", text_pdf()),
    ("notes.docx", docx()),
    ("notes.txt", SENTENCE.encode()),
    pytest.param("scan.pdf", scanned_pdf(), marks=needs_ocr),
    pytest.param("page.png", page_photo("PNG"), marks=needs_ocr),
    pytest.param("page.jpg", page_photo("JPEG"), marks=needs_ocr),
])
def test_readable_files_reach_the_writer(generate, gemini, name, data):
    result = generate(files=upload(name, data))
    assert result["status"] == "done", result
    assert "4200 crore" in gemini.prompts[0][2]
    assert name in result["trace"]["stages"][0]["detail"]


@pytest.mark.parametrize("name, data, message", [
    ("locked.pdf", text_pdf(encrypt="pw"), "password-protected"),
    ("corrupt.pdf", b"%PDF-1.7\n" + b"garbage " * 50, "corrupt"),
    ("long.pdf", text_pdf(pages=31), "31 pages; the limit is 30"),
    ("fake.docx", b"PK\x03\x04" + b"junk" * 50, "corrupt"),
    ("broken.png", page_photo("PNG")[:200], "corrupt"),
    pytest.param("blank.pdf", scanned_pdf(text=""), "no readable text", marks=needs_ocr),
])
def test_unusable_files_fail_with_a_reason(generate, gemini, name, data, message):
    result = generate(files=upload(name, data))
    assert result["status"] == "failed"
    assert name in result["error"] and message in result["error"]
    assert gemini.prompts == []
    assert not os.path.exists(os.path.join(config.OUTPUTS_DIR, result["case_id"], "uploads"))


def test_owner_locked_pdf_is_refused(generate):
    from reportlab.lib.pdfencrypt import StandardEncryption
    result = generate(files=upload("owner.pdf", text_pdf(encrypt=StandardEncryption("", ownerPassword="x"))))
    assert result["status"] == "failed" and "encrypted" in result["error"]


@pytest.mark.parametrize("name, data", [
    ("program.pdf", b"MZ\x90\x00\x03" + b"\x00" * 200),
    ("program.txt", b"MZ plain looking"),
    ("page.gif", b"GIF89a\x01\x00"),
    ("photo.pdf", page_photo("PNG")),
    ("text.pdf", b"just some text"),
    ("empty.pdf", b""),
])
def test_wrong_types_are_refused_at_once(client, name, data):
    response = client.post("/generate-case", data={"company_name": "Acme"}, files=upload(name, data))
    assert response.status_code == 415
    assert "not supported" in response.json()["detail"]
    assert os.listdir(config.OUTPUTS_DIR) == []


def test_oversized_file_is_refused(client):
    data = b"%PDF-" + b"0" * config.MAX_UPLOAD_BYTES
    response = client.post("/generate-case", data={"company_name": "Acme"}, files=upload("big.pdf", data))
    assert response.status_code == 413 and "larger than 20 MB" in response.json()["detail"]


def test_scan_without_ocr_is_explained(monkeypatch, tmp_path):
    import pytesseract
    monkeypatch.setattr(pytesseract.pytesseract, "tesseract_cmd", "/nonexistent")
    path = tmp_path / "scan.pdf"
    path.write_bytes(scanned_pdf())
    monkeypatch.setattr("resource.setrlimit", lambda *a: None)
    assert "text recognition is not available" in extraction_worker.main(str(path), "pdf")["error"]


def test_huge_image_is_refused_before_decoding(monkeypatch, tmp_path):
    monkeypatch.setattr("resource.setrlimit", lambda *a: None)
    path = tmp_path / "bomb.png"
    Image.new("1", (12000, 12000)).save(path)
    assert path.stat().st_size < 100_000
    assert "too large" in extraction_worker.main(str(path), "png")["error"]


def test_zip_bomb_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr("resource.setrlimit", lambda *a: None)
    monkeypatch.setattr(extraction_worker, "MAX_UNZIPPED_BYTES", 1000)
    path = tmp_path / "bomb.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "0" * 5000)
    assert "too large when unpacked" in extraction_worker.main(str(path), "docx")["error"]


def test_slow_file_is_stopped(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "EXTRACT_TIMEOUT_S", 0.01)
    path = tmp_path / "a.pdf"
    path.write_bytes(text_pdf())
    with pytest.raises(extraction.UserFacingError, match="took too long"):
        extraction.extract(str(path), "pdf", "a.pdf")


@pytest.mark.parametrize("given, shown", [
    ("../../etc/passwd", "passwd"), ("C:\\temp\\r<b>.pdf", "rb.pdf"), ("", "file"), (None, "file")])
def test_display_name_has_no_path(given, shown):
    assert extraction.display_name(given) == shown
