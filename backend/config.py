# config.py — Central configuration. Every tunable is an environment variable.
import os

from dotenv import load_dotenv

# Anchor every path to this file so the app works from any working directory.
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)

# Local development only; real environment variables always win.
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
load_dotenv(os.path.join(BACKEND_DIR, ".env"))


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        print(f"[config] {name} is not a number; using {default}")
        return default


# Anything other than an explicit "development" is treated as production.
IS_PRODUCTION = os.environ.get("APP_ENV", "production").strip().lower() != "development"
ENABLE_DOCS = _flag("ENABLE_DOCS")

# Gemini API (OpenAI-compatible endpoint)
_key = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_API_KEY = "" if _key.lower().startswith("your_") else _key
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-2.5-flash"
# Models tried in order when the main one is retired (HTTP 404), overloaded (HTTP 5xx),
# unreachable or returns nothing. Comma-separated; GEMINI_FALLBACK_MODEL is the older single name.
GEMINI_FALLBACK_MODELS = [
    m.strip() for m in (
        os.environ.get("GEMINI_FALLBACK_MODELS", "").strip()
        or os.environ.get("GEMINI_FALLBACK_MODEL", "").strip()
        or "gemini-2.5-flash-lite,gemini-flash-latest"
    ).split(",") if m.strip() and m.strip() != GEMINI_MODEL
]
GEMINI_FALLBACK_MODEL = GEMINI_FALLBACK_MODELS[0] if GEMINI_FALLBACK_MODELS else GEMINI_MODEL
GEMINI_BASE_URL = (
    os.environ.get("GEMINI_BASE_URL", "").strip()
    or "https://generativelanguage.googleapis.com/v1beta/openai/"
)
MAX_LLM_CALLS = 4  # per case study, retries included

# The mock text is about one fixed company, so it is never allowed in production.
ALLOW_MOCK_FALLBACK = _flag("ALLOW_MOCK_FALLBACK") and not IS_PRODUCTION

# ChromaDB
CHROMA_PATH = os.path.join(PROJECT_ROOT, "data", "embeddings")
CHROMA_COLLECTION = "case_studies"
# Folder holding onnx/model.onnx. Unset: Chroma's cache, downloaded on first use.
EMBED_MODEL_DIR = os.environ.get("EMBED_MODEL_DIR", "").strip()

# Uploads
MB = 1024 * 1024
MAX_FILES = 8
MAX_UPLOAD_BYTES = 20 * MB          # per file
MAX_BODY_BYTES = 40 * MB            # whole request; nginx enforces a slightly larger cap first
MAX_JSON_BYTES = 16 * 1024          # /export-pdf body
MAX_PDF_PAGES = _int("MAX_PDF_PAGES", 30)
MAX_OCR_PAGES = 10
MAX_IMAGE_PIXELS = 40_000_000
EXTRACT_TIMEOUT_S = 400             # per file, in a separate process; 10 scanned pages on 0.1 CPU

# PDF export. Together they stay below nginx's proxy_read_timeout (180 s).
PDF_WAIT_S = 20                     # for another conversion or file to finish
PDF_TIMEOUT_S = 150

# Context given to the model
MAX_URLS = 10
MAX_URL_CHARS = 8000
MAX_DOC_CHARS = 40000               # shared by all uploaded documents

# Output
OUTPUTS_DIR = os.environ.get("OUTPUTS_DIR", "").strip() or os.path.join(PROJECT_ROOT, "outputs")
CASE_TTL_S = 24 * 3600

# Abuse limits (syntax: "3/minute;20/day"), per client IP
RATE_GENERATE = os.environ.get("RATE_GENERATE", "").strip() or "3/minute;20/day"
# Render (which sets RENDER) is behind Cloudflare, which overwrites this header with the
# visitor's address. Elsewhere a visitor could forge it, so it is ignored.
CLIENT_IP_HEADER = "cf-connecting-ip" if _flag("RENDER") else ""
RATE_EXPORT = "10/minute"
RATE_READ = "120/minute"
MAX_RUNNING_JOBS = 2
MAX_WAITING_JOBS = 6

# CORS
_LOCAL_ORIGINS = [
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (3000, 5500, 8080)
]
_origins = [o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
if "*" in _origins:
    print("[config] CORS_ORIGINS='*' is ignored; list the exact frontend origins instead")
    _origins = [o for o in _origins if o != "*"]
# With nothing configured only localhost works, so a forgotten setting fails closed.
CORS_ORIGINS = _origins or _LOCAL_ORIGINS
CORS_ORIGIN_REGEX = os.environ.get("CORS_ORIGIN_REGEX", "").strip() or None
