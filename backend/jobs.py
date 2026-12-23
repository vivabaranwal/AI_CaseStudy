# jobs.py — Run case studies in the background and keep their status on disk.

import os
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import config, exporter, storage
from .errors import UserFacingError
from .pipeline import CasePipeline

_pool = ThreadPoolExecutor(max_workers=config.MAX_RUNNING_JOBS, thread_name_prefix="case")
_active: set[str] = set()
_lock = threading.Lock()


def reserve(case_id: str) -> None:
    """Claim a place in the queue, or refuse when it is full."""
    with _lock:
        if len(_active) >= config.MAX_RUNNING_JOBS + config.MAX_WAITING_JOBS:
            raise UserFacingError("The server is busy with other case studies. Try again in a few minutes.",
                                  "server_busy", 429)
        _active.add(case_id)


def release(case_id: str) -> None:
    with _lock:
        _active.discard(case_id)


def start(case_id: str, inputs: dict) -> None:
    storage.write_status(case_id, {"status": "queued", "stage": None})
    _pool.submit(_run, case_id, inputs)


def _run(case_id: str, inputs: dict) -> None:
    started = time.time()

    def progress(stage: str) -> None:
        storage.write_status(case_id, {"status": "running", "stage": stage})

    try:
        result = CasePipeline(on_progress=progress).run(**inputs)
        progress("export")
        folder = storage.case_dir(case_id)
        company, style = inputs["company_name"], inputs["prefs"]["citationStyle"]
        exporter.export(company, result["case_text"], style, os.path.join(folder, storage.CASE_FILE))
        if result["teaching_note"]:
            exporter.export_teaching_note(company, result["teaching_note"], style,
                                          os.path.join(folder, storage.NOTE_FILE))
        final = {"status": "done", "company": company, "case_text": result["case_text"], "trace": result["trace"]}
    except UserFacingError as e:
        final = {"status": "failed", "error": e.message, "code": e.code}
    except Exception:
        traceback.print_exc()  # log only
        final = {"status": "failed", "error": "Something went wrong while writing the case study. Please try again.",
                 "code": "internal"}
    try:
        storage.delete_uploads(case_id)  # before the status: "done" means they are gone
        storage.write_status(case_id, final)
        print(f"[jobs] case finished: {final['status']} in {time.time() - started:.0f}s")
    finally:
        release(case_id)


def status(case_id: str) -> dict | None:
    # Look at the queue first: a job writes its final status before it leaves it.
    with _lock:
        active = case_id in _active
    current = storage.read_status(case_id)
    if current and current["status"] in ("queued", "running") and not active:
        # The process that owned this job is gone, so it will never finish.
        return {"status": "failed", "code": "restarted",
                "error": "The server restarted while writing this case study. Please generate it again."}
    return current
