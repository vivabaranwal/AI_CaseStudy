import json
import os
import re
import socket
import tempfile
import time

# Set before backend.config is imported.
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["APP_ENV"] = "production"
os.environ["OUTPUTS_DIR"] = tempfile.mkdtemp(prefix="caseiq-tests-")
os.environ["CORS_ORIGINS"] = "https://caseiq.example"
os.environ["CORS_ORIGIN_REGEX"] = r"^https://caseiq-[a-z0-9-]+-my-team\.vercel\.app$"
for name in ("ALLOW_MOCK_FALLBACK", "ENABLE_DOCS", "RATE_GENERATE", "MAX_PDF_PAGES"):
    os.environ[name] = ""

import pytest
from fastapi.testclient import TestClient

from backend import app as app_module
from backend import config, llm, pipeline, retriever

GOOD_DRAFT = """BACKGROUND
Acme opened its first plant in 1998 (Acme Annual Report, 2023).

THEMES
Quality became the main theme (Acme Annual Report, 2023).

INTERVENTION
Acme retrained every operator (Acme Annual Report, 2023).

RESULTS
Defects fell by 12 percent (Acme Annual Report, 2023).

REFERENCES
Acme Annual Report. (2023). Annual report. Acme Ltd. https://acme.example/report"""

NOTE = "LEARNING OUTCOMES\n• Explain quality costs\n\nDISCUSSION QUESTIONS\n1. What changed?\n\nANALYSIS\nA short analysis."


class FakeGemini:
    """Stands in for the one function that calls Gemini, and records each call."""

    def __init__(self):
        self.prompts = []
        self.draft = self.revised = GOOD_DRAFT
        self.issues = []
        self.note = NOTE
        self.fail = {}  # agent name -> exception

    @property
    def agents(self):
        return [name for name, _, _ in self.prompts]

    def __call__(self, system, user, max_tokens, json_mode, temperature):
        if "fact and citation checker" in system:
            name, answer = "checker", json.dumps({"issues": self.issues})
        elif "teaching notes" in system:
            name, answer = "note", self.note
        elif "A checker found the problems" in user:
            name, answer = "reviser", self.revised
        else:
            name, answer = "writer", self.draft
        self.prompts.append((name, system, user))
        if name in self.fail:
            raise self.fail[name]
        return answer


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    real = socket.socket.connect

    def guarded(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError(f"test tried to use the network: {address}")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture(autouse=True)
def gemini(monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(llm, "_request", fake)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    return fake


@pytest.fixture(autouse=True)
def library(monkeypatch):
    monkeypatch.setattr(retriever, "warm_up", lambda: None)
    monkeypatch.setattr(pipeline, "search_library",
                        lambda query: [{"title": "Old case", "company": "Other Ltd", "text": "Other Ltd grew."}])


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "OUTPUTS_DIR", str(tmp_path))
    app_module.rate_counters.reset()
    with TestClient(app_module.app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def generate(client):
    """Submit a case and wait for its final status."""
    def run(files=None, **fields):
        data = {"company_name": "Acme", "challenge_text": "Quality problems.", **fields}
        response = client.post("/generate-case", data=data, files=files)
        assert response.status_code == 202, response.text
        case_id = response.json()["case_id"]
        assert re.fullmatch(r"[0-9a-f]{32}", case_id)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            app_module.rate_counters.reset()
            result = client.get(f"/cases/{case_id}").json()
            if result["status"] in ("done", "failed"):
                return result
            time.sleep(0.05)
        raise AssertionError("the job never finished")
    return run
