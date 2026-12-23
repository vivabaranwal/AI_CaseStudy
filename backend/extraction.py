# extraction.py — Turn an untrusted upload into plain text, safely.
#
# Cheap checks (size, real file type) run while the visitor waits. Parsing runs
# later in a separate process with a time and memory limit, so a hostile or
# broken file can only take down that process.

import json
import os
import re
import signal
import subprocess
import sys

from . import config
from .errors import UserFacingError

ACCEPTED = "PDF, Word (.docx), text (.txt), PNG and JPG"
_EXTENSIONS = {
    "pdf": {"pdf"}, "docx": {"docx"}, "png": {"png"}, "jpg": {"jpg", "jpeg"}, "txt": {"txt", "md", "csv"},
}


def display_name(filename: str | None) -> str:
    """A filename that is safe to show. It is never used as a path."""
    name = re.split(r"[\\/]", filename or "")[-1]
    name = re.sub(r"[^\w .()\-]", "", name).strip(" .")
    return name[-80:] or "file"


def detect_kind(head: bytes) -> str | None:
    """Real file type from its first bytes; the extension is not trusted."""
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"PK\x03\x04"):
        return "docx"  # confirmed in the worker, which looks inside the zip
    if head and b"\x00" not in head and not head.startswith(b"MZ"):
        control = sum(b < 32 and b not in (9, 10, 12, 13) for b in head)
        if control == 0:
            return "txt"
    return None


def check_type(filename: str | None, head: bytes) -> str:
    """Return the file kind, or raise with a message the visitor can act on."""
    shown = display_name(filename)
    kind = detect_kind(head)
    extension = shown.rsplit(".", 1)[-1].lower() if "." in shown else ""
    if kind is None or extension not in _EXTENSIONS[kind]:
        raise UserFacingError(
            f"{shown}: this file type is not supported, or the content does not match its name. "
            f"Accepted files: {ACCEPTED}.", "unsupported_file", 415)
    return kind


def extract(path: str, kind: str, shown_name: str) -> dict:
    """Extract text in a child process. Returns {text, note}; raises UserFacingError."""
    process = subprocess.Popen(
        [sys.executable, "-m", "backend.extraction_worker", path, kind],
        cwd=config.PROJECT_ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        start_new_session=True,
        # The parser never needs the API key, so it does not get it.
        env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR", "TESSDATA_PREFIX",
                                                          "MAX_PDF_PAGES", "VIRTUAL_ENV")}
        | {"OMP_THREAD_LIMIT": "1"},
    )
    try:
        out, _ = process.communicate(timeout=config.EXTRACT_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)  # includes any OCR child
        process.communicate()
        raise UserFacingError(f"{shown_name}: reading this file took too long.", "file_timeout", 422) from None
    try:
        result = json.loads(out)
    except ValueError:
        result = {"error": "this file could not be read. It may be corrupt."}
    if result.get("error"):
        raise UserFacingError(f"{shown_name}: {result['error']}", "unreadable_file", 422)
    return result
