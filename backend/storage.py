# storage.py — One private folder per case: OUTPUTS_DIR/<case_id>/

import json
import os
import re
import secrets
import shutil
import time

from . import config

_ID = re.compile(r"[0-9a-f]{32}")
CASE_FILE = "case_study.docx"
NOTE_FILE = "teaching_note.docx"


def new_case() -> str:
    case_id = secrets.token_hex(16)
    os.makedirs(os.path.join(config.OUTPUTS_DIR, case_id, "uploads"), mode=0o700)
    return case_id


def case_dir(case_id: str) -> str | None:
    """Folder of an existing case, or None. Only a well-formed id touches the disk."""
    if not _ID.fullmatch(case_id or ""):
        return None
    path = os.path.join(config.OUTPUTS_DIR, case_id)
    return path if os.path.isdir(path) else None


def write_status(case_id: str, status: dict) -> None:
    path = case_dir(case_id)
    if not path:
        return
    temporary = os.path.join(path, "status.tmp")
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(status, f)
    os.replace(temporary, os.path.join(path, "status.json"))  # readers never see half a file


def read_status(case_id: str) -> dict | None:
    path = case_dir(case_id)
    if not path:
        return None
    try:
        with open(os.path.join(path, "status.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def delete_uploads(case_id: str) -> None:
    path = case_dir(case_id)
    if path:
        shutil.rmtree(os.path.join(path, "uploads"), ignore_errors=True)


def cleanup(now: float | None = None) -> int:
    """Delete case folders older than 24 hours. Leaves anything else alone."""
    now = now or time.time()
    removed = 0
    try:
        entries = list(os.scandir(config.OUTPUTS_DIR))
    except FileNotFoundError:
        return 0
    for entry in entries:
        try:
            if _ID.fullmatch(entry.name) and entry.is_dir(follow_symlinks=False) \
                    and now - entry.stat().st_mtime > config.CASE_TTL_S:
                shutil.rmtree(entry.path, ignore_errors=True)
                removed += 1
        except FileNotFoundError:
            pass  # another request removed it first
    return removed
