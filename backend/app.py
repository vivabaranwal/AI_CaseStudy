# app.py — HTTP layer only: validate, limit, hand over to jobs.py. No business logic here.
#
# Run locally from the project root:
#   APP_ENV=development uvicorn backend.app:app --reload --port 8000

import base64
import ipaddress
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from limits.storage import MemoryStorage
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from . import config, extraction, heavy, jobs, retriever, storage
from .errors import UserFacingError
from .exporter import download_name
from .llm import KEY_MISSING
from .middleware import BodyLimit, HideErrors, RateLimit, SecurityHeaders


def client_ip(scope) -> str:
    """
    The visitor's address as seen by the outermost proxy we can trust.

    Proxies append to X-Forwarded-For, so the last public address is the one
    the hosting platform itself saw. Anything further left can be forged.
    On Render that address is Cloudflare's, so there Cloudflare's own header is used.
    """
    peer = scope["client"][0] if scope.get("client") else "unknown"
    headers = Headers(scope=scope)
    hops = [h.strip() for h in ",".join(headers.getlist("x-forwarded-for")).split(",")]
    if config.CLIENT_IP_HEADER:
        hops += headers.getlist(config.CLIENT_IP_HEADER)[-1:]
    try:
        behind_proxy = not ipaddress.ip_address(peer).is_global
    except ValueError:
        behind_proxy = False
    if behind_proxy:
        for hop in reversed(hops):
            try:
                if ipaddress.ip_address(hop).is_global:
                    return hop
            except ValueError:
                continue
    return peer


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not config.GEMINI_API_KEY:
        print(f"[app] {KEY_MISSING}")
    storage.cleanup()
    # Load the embedding model in the background so the port opens at once.
    threading.Thread(target=retriever.warm_up, daemon=True).start()
    yield


app = FastAPI(
    title="CaseIQ API", lifespan=lifespan,
    docs_url="/docs" if config.ENABLE_DOCS else None,
    redoc_url=None,
    openapi_url="/openapi.json" if config.ENABLE_DOCS else None,
)
rate_counters = MemoryStorage()


def _regex(pattern: str | None) -> str | None:
    try:
        return pattern and re.compile(pattern).pattern
    except re.error:
        print("[app] CORS_ORIGIN_REGEX is not a valid pattern and was ignored")
        return None


# The last one added runs first. Errors are hidden inside CORS, so that the
# browser lets the frontend read the message.
app.add_middleware(HideErrors)
app.add_middleware(BodyLimit, upload_limit=config.MAX_BODY_BYTES, default_limit=config.MAX_JSON_BYTES,
                   upload_path="/generate-case")
app.add_middleware(RateLimit, client_ip=client_ip, storage=rate_counters, default=config.RATE_READ,
                   limits={"/generate-case": config.RATE_GENERATE, "/export-pdf": config.RATE_EXPORT})
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                   allow_origin_regex=_regex(config.CORS_ORIGIN_REGEX),
                   allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
app.add_middleware(SecurityHeaders, csp=not config.ENABLE_DOCS)


def _error(status: int, message: str, code: str) -> JSONResponse:
    return JSONResponse({"detail": message, "code": code}, status_code=status)


@app.exception_handler(UserFacingError)
async def _on_user_error(_, e: UserFacingError):
    return _error(e.status, e.message, e.code)


@app.exception_handler(HTTPException)
async def _on_http_error(_, e: HTTPException):
    return _error(e.status_code, str(e.detail), "http_error")


def _validation_message(errors) -> str:
    first = errors[0]
    field = str(first["loc"][-1]) if first.get("loc") else "input"
    return f"Invalid value for {field}: {first['msg']}."


@app.exception_handler(RequestValidationError)
async def _on_validation_error(_, e: RequestValidationError):
    return _error(422, _validation_message(e.errors()), "invalid_input")


class Preferences(BaseModel):
    model_config = ConfigDict(extra="ignore")
    caseLength: Literal["short", "standard", "long"] = "standard"
    tone: Literal["academic", "semi-academic", "consulting", "business-style", "none"] = "academic"
    includeTeachingNote: bool = False
    citationStyle: Literal["general", "apa7", "apa6", "harvard", "chicago", "mla"] = "apa7"
    hookStyle: Literal["cinematic", "statistical", "question"] = "cinematic"
    language: Literal["english-academic", "english-indian"] = "english-academic"


WebUrl = Annotated[str, Field(max_length=2000, pattern=r"^https?://[^\s<>\"]+$")]
_URLS = TypeAdapter(Annotated[list[WebUrl], Field(max_length=config.MAX_URLS)])


class ExportRequest(BaseModel):
    case_id: str = Field(pattern=r"^[0-9a-f]{32}$")


def _parse(validate, raw: str, field: str):
    try:
        return validate(raw)
    except ValidationError as e:
        error = e.errors()[0]
        raise UserFacingError(_validation_message([{**error, "loc": (field, *error["loc"])}]),
                              "invalid_input", 422) from None


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


async def _save_uploads(files: list[UploadFile], case_id: str) -> list[dict]:
    """Check each file and store it under a random name. Copies in small chunks."""
    folder = os.path.join(storage.case_dir(case_id), "uploads")
    saved = []
    for upload in files:
        shown = extraction.display_name(upload.filename)
        if (upload.size or 0) > config.MAX_UPLOAD_BYTES:
            raise UserFacingError(f"{shown} is larger than {config.MAX_UPLOAD_BYTES // config.MB} MB.",
                                  "too_large", 413)
        head = await upload.read(4096)
        kind = extraction.check_type(upload.filename, head)
        await upload.seek(0)
        path = os.path.join(folder, f"{secrets.token_hex(16)}.{kind}")
        with open(path, "wb") as target:
            await run_in_threadpool(shutil.copyfileobj, upload.file, target, 1024 * 1024)
        saved.append({"path": path, "kind": kind, "name": shown})
    return saved


@app.get("/health")
def health():
    """Always answers 200 while the server runs; `ready` says if it can generate."""
    ready = bool(config.GEMINI_API_KEY)
    return {
        "status": "ok",
        "ready": ready,
        "message": "CaseIQ backend is running" if ready else KEY_MISSING,
        "checks": {
            "gemini_key": ready,
            "case_library": retriever.is_ready(),
            "pdf_export": bool(_soffice()),
            "text_recognition": bool(shutil.which("tesseract")),
        },
    }


@app.post("/generate-case", status_code=202)
@app.post("/generate-case/", status_code=202, include_in_schema=False)
async def generate_case(
    company_name: Annotated[str, Form(min_length=1, max_length=120)],
    challenge_text: Annotated[str, Form(max_length=6000)] = "",
    protagonist_name: Annotated[str, Form(max_length=120)] = "",
    protagonist_title: Annotated[str, Form(max_length=120)] = "",
    industry: Annotated[str, Form(max_length=60)] = "",
    period_from: Annotated[str, Form(pattern=r"^(\d{4})?$")] = "",
    period_to: Annotated[str, Form(pattern=r"^(\d{4})?$")] = "",
    preferences: Annotated[str, Form(max_length=2000)] = "{}",
    urls: Annotated[str, Form(max_length=25000)] = "[]",
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    """Accept a case study job. Poll GET /cases/{case_id} for progress and the result."""
    storage.cleanup()
    company = _one_line(company_name)
    if not company:
        raise UserFacingError("Enter a company name.", "invalid_input", 422)
    prefs = _parse(Preferences.model_validate_json, preferences or "{}", "preferences")
    links = _parse(_URLS.validate_json, urls or "[]", "urls")
    uploads = [f for f in files or [] if f.filename]
    if len(uploads) > config.MAX_FILES:
        raise UserFacingError(f"Upload at most {config.MAX_FILES} files.", "too_many_files", 422)
    if not config.GEMINI_API_KEY and not config.ALLOW_MOCK_FALLBACK:
        raise UserFacingError(KEY_MISSING, "ai_not_configured", 503)

    case_id = storage.new_case()
    try:
        jobs.reserve(case_id)
        saved = await _save_uploads(uploads, case_id)
        jobs.start(case_id, {
            "company_name": company,
            "challenge": challenge_text.strip(),
            "uploads": saved,
            "urls": links,
            "want_note": prefs.includeTeachingNote,
            "prefs": prefs.model_dump() | {
                "industry": _one_line(industry),
                "period": "–".join(filter(None, (period_from, period_to))),
                "protagonist": ", ".join(filter(None, (_one_line(protagonist_name), _one_line(protagonist_title)))),
            },
        })
    except BaseException:
        jobs.release(case_id)
        shutil.rmtree(os.path.join(config.OUTPUTS_DIR, case_id), ignore_errors=True)
        raise
    return {"case_id": case_id, "status": "queued"}


def _base64(path: str) -> str | None:
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


NOT_FOUND = "This case study no longer exists. Files are deleted after 24 hours, or when the server restarts. Please generate it again."


@app.get("/cases/{case_id}")
def get_case(case_id: str):
    storage.cleanup()
    status = jobs.status(case_id)
    if status is None:
        raise UserFacingError(NOT_FOUND, "not_found", 404)
    if status["status"] != "done":
        return {"case_id": case_id, **status}
    folder = storage.case_dir(case_id)
    note = _base64(os.path.join(folder, storage.NOTE_FILE))
    return {
        "case_id": case_id,
        "status": "done",
        "case_text": status["case_text"],
        "trace": status["trace"],
        "docx_base64": _base64(os.path.join(folder, storage.CASE_FILE)),
        "filename": download_name(status["company"], "case_study.docx"),
        "teaching_note_base64": note,
        "teaching_note_filename": download_name(status["company"], "teaching_note.docx") if note else None,
    }


def _soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _convert_to_pdf(folder: str) -> str:
    """Convert the case's Word file with LibreOffice. The result is reused."""
    pdf_path = os.path.join(folder, storage.CASE_FILE.replace(".docx", ".pdf"))
    if os.path.exists(pdf_path):
        return pdf_path
    soffice = _soffice()
    if not soffice:
        raise UserFacingError("PDF export is not available on this server. Download the Word file instead.",
                              "pdf_unavailable", 503)
    # A private, throwaway folder: crashed runs cannot block later ones, and a
    # half-written PDF is never served.
    with tempfile.TemporaryDirectory(prefix="caseiq-lo-") as work:
        try:
            heavy.run([soffice, f"-env:UserInstallation=file://{work}/profile", "--headless", "--norestore",
                       "--convert-to", "pdf", "--outdir", work, os.path.join(folder, storage.CASE_FILE)],
                      timeout=config.PDF_TIMEOUT_S, wait=config.PDF_WAIT_S)
        except (heavy.Busy, heavy.Killed, subprocess.TimeoutExpired) as e:
            print(f"[app] PDF conversion refused or stopped: {type(e).__name__}")
            raise UserFacingError("PDF export is busy, try again in a minute. The Word file still works.",
                                  "pdf_busy", 503) from None
        made = os.path.join(work, os.path.basename(pdf_path))
        if not os.path.exists(made):
            raise UserFacingError("The PDF could not be created. Download the Word file instead.",
                                  "pdf_failed", 500)
        shutil.copyfile(made, pdf_path + ".part")
        os.replace(pdf_path + ".part", pdf_path)
    return pdf_path


@app.post("/export-pdf")
@app.post("/export-pdf/", include_in_schema=False)
def export_pdf(data: ExportRequest):
    """Return one case study as PDF. Only someone who knows its random id can ask."""
    storage.cleanup()
    folder = storage.case_dir(data.case_id)
    status = storage.read_status(data.case_id)
    if not folder or not status or status["status"] != "done":
        raise UserFacingError(NOT_FOUND, "not_found", 404)
    return FileResponse(_convert_to_pdf(folder), media_type="application/pdf",
                        filename=download_name(status["company"], "case_study.pdf"))
