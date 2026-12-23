# extraction_worker.py — Runs as a child process: python -m backend.extraction_worker <path> <kind>
# Prints one JSON object: {"text", "note"} or {"error"}. Nothing in a file is ever executed.

import json
import sys
import zipfile

from .config import MAX_DOC_CHARS, MAX_IMAGE_PIXELS, MAX_OCR_PAGES, MAX_PDF_PAGES

MAX_UNZIPPED_BYTES = 100 * 1024 * 1024
MEMORY_LIMIT_BYTES = 2 * 1024 ** 3
MIN_TEXT_CHARS = 20
OCR_TIMEOUT_S = 90  # per page; a page takes about 27 s on Render's free 0.1 CPU


class Unreadable(Exception):
    pass


def _ocr(image) -> str:
    import pytesseract
    try:
        return pytesseract.image_to_string(image, lang="eng", timeout=OCR_TIMEOUT_S).strip()
    except pytesseract.TesseractNotFoundError:
        raise Unreadable("this is a scan or photo, and text recognition is not available on this server.")
    except RuntimeError:
        return ""  # one page timed out


def _pdf(path: str) -> dict:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower() or "security" in str(e).lower():
            raise Unreadable("this PDF is password-protected. Remove the password and upload it again.")
        raise Unreadable("this PDF is corrupt or incomplete and could not be opened.")
    if raw.FPDF_GetSecurityHandlerRevision(pdf) != -1:
        raise Unreadable("this PDF is encrypted. Save an unprotected copy and upload that.")
    pages = len(pdf)
    if pages == 0:
        raise Unreadable("this PDF has no pages.")
    if pages > MAX_PDF_PAGES:
        raise Unreadable(f"this PDF has {pages} pages; the limit is {MAX_PDF_PAGES}. "
                         "Upload only the pages that matter.")

    parts = [pdf[i].get_textpage().get_text_bounded().strip() for i in range(pages)]
    text = "\n".join(p for p in parts if p)
    if len(text) >= MIN_TEXT_CHARS:
        return {"text": text, "note": f"{pages} page{'s' if pages != 1 else ''}"}

    # No text layer: a scan. Read it with OCR.
    scanned = []
    for i in range(min(pages, MAX_OCR_PAGES)):
        page = pdf[i]
        longest = max(page.get_size())
        scale = min(200 / 72, 2500 / longest)  # caps the bitmap whatever the page size claims
        scanned.append(_ocr(page.render(scale=scale).to_pil()))
    text = "\n".join(p for p in scanned if p)
    if len(text) < MIN_TEXT_CHARS:
        raise Unreadable("this looks like a scan, and no readable text was found in it.")
    note = "scan read with text recognition"
    if pages > MAX_OCR_PAGES:
        note += f"; only the first {MAX_OCR_PAGES} of {pages} pages"
    return {"text": text, "note": note}


def _image(path: str) -> dict:
    from PIL import Image, ImageOps, UnidentifiedImageError
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(path, formats=["PNG", "JPEG"]) as image:
            # The header is enough to know the size; nothing is decoded yet.
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise Unreadable("this image is too large. Use one under 40 megapixels.")
            # Shrink first: every later step makes another copy.
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            image.thumbnail((3000, 3000))
            text = _ocr(ImageOps.exif_transpose(image).convert("RGB"))
    except Image.DecompressionBombError:
        raise Unreadable("this image is too large. Use one under 40 megapixels.")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise Unreadable("this image is corrupt and could not be opened.")
    if len(text) < MIN_TEXT_CHARS:
        raise Unreadable("no readable text was found in this image.")
    return {"text": text, "note": "image read with text recognition"}


def _docx(path: str) -> dict:
    from docx import Document
    try:
        with zipfile.ZipFile(path) as z:
            names = {i.filename for i in z.infolist()}
            if "word/document.xml" not in names:
                raise Unreadable("this is not a Word document.")
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED_BYTES:
                raise Unreadable("this document is too large when unpacked.")
        document = Document(path)
        lines = [p.text for p in document.paragraphs]
        for table in document.tables:
            lines += [" | ".join(cell.text for cell in row.cells) for row in table.rows]
    except Unreadable:
        raise
    except Exception:
        raise Unreadable("this Word document is corrupt and could not be opened.")
    text = "\n".join(line for line in lines if line.strip())
    if not text:
        raise Unreadable("this Word document contains no text.")
    return {"text": text, "note": "Word document"}


def _txt(path: str) -> dict:
    with open(path, "rb") as f:
        data = f.read()
    if b"\x00" in data:
        raise Unreadable("this is not a plain text file.")
    text = data.decode("utf-8-sig", errors="replace").strip()
    if not text:
        raise Unreadable("this text file is empty.")
    return {"text": text, "note": "text file"}


def main(path: str, kind: str) -> dict:
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
    except (ImportError, ValueError, OSError):
        pass  # not available on Windows/macOS development machines
    try:
        result = {"pdf": _pdf, "png": _image, "jpg": _image, "docx": _docx, "txt": _txt}[kind](path)
        result["text"] = result["text"][:MAX_DOC_CHARS]
        return result
    except Unreadable as e:
        return {"error": str(e)}
    except Exception:
        return {"error": "this file could not be read. It may be corrupt."}


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], sys.argv[2])))
