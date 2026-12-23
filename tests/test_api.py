import base64
import io
import os
import shutil
import time

import openai
import pytest
from docx import Document

from backend import app as app_module
from backend import config, jobs, storage
from tests.test_pipeline import api_error


def test_health(client, monkeypatch):
    body = client.get("/health").json()
    assert (body["status"], body["ready"]) == ("ok", True)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["ready"] is False and "GEMINI_API_KEY" in response.json()["message"]


def test_missing_key_is_explained(client, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    response = client.post("/generate-case", data={"company_name": "Acme"})
    assert response.status_code == 503 and "GEMINI_API_KEY" in response.json()["detail"]


def test_generate_stores_files_under_the_case_id(client, generate):
    result = generate(preferences='{"includeTeachingNote": true, "citationStyle": "apa7"}')
    assert result["status"] == "done"
    assert Document(io.BytesIO(base64.b64decode(result["docx_base64"]))).paragraphs
    assert Document(io.BytesIO(base64.b64decode(result["teaching_note_base64"]))).paragraphs
    assert result["filename"] == "Acme_case_study.docx"
    assert len(result["trace"]["stages"]) == 5
    folder = os.path.join(config.OUTPUTS_DIR, result["case_id"])
    assert sorted(os.listdir(folder)) == ["case_study.docx", "status.json", "teaching_note.docx"]


def test_same_company_gets_separate_cases(generate):
    assert generate()["case_id"] != generate()["case_id"]


@pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="needs LibreOffice")
def test_export_pdf_uses_the_case_id(client, generate):
    case_id = generate()["case_id"]
    response = client.post("/export-pdf", json={"case_id": case_id})
    assert response.status_code == 200 and response.content.startswith(b"%PDF-")
    assert response.headers["content-type"] == "application/pdf"
    assert "Acme_case_study.pdf" in response.headers["content-disposition"]


def test_unknown_and_malformed_ids_are_refused(client):
    assert client.post("/export-pdf", json={"case_id": "0" * 32}).status_code == 404
    assert client.get("/cases/" + "0" * 32).status_code == 404
    assert client.get("/cases/..%2f..%2fetc").status_code == 404
    assert client.post("/export-pdf", json={"case_id": "../../etc/passwd"}).status_code == 422
    assert client.post("/export-pdf", json={"company_name": "Acme"}).status_code == 422


def test_cases_older_than_a_day_are_deleted_on_a_request(client):
    old, recent = storage.new_case(), storage.new_case()
    other = os.path.join(config.OUTPUTS_DIR, "not-a-case")
    os.mkdir(other)
    for path, hours in ((storage.case_dir(old), 25), (storage.case_dir(recent), 23), (other, 99)):
        stamp = time.time() - hours * 3600
        os.utime(path, (stamp, stamp))
    client.get("/cases/" + "0" * 32)
    assert storage.case_dir(old) is None
    assert storage.case_dir(recent) and os.path.isdir(other)


def test_ai_quota_reaches_the_visitor(generate, gemini):
    gemini.fail["writer"] = api_error(openai.RateLimitError, 429)
    result = generate()
    assert (result["status"], result["error"]) == ("failed", "AI quota busy, try again in a minute.")


def test_job_lost_in_a_restart_fails_instead_of_spinning(client):
    case_id = storage.new_case()
    storage.write_status(case_id, {"status": "running", "stage": "draft"})
    assert client.get(f"/cases/{case_id}").json()["code"] == "restarted"


def test_full_queue_is_refused(client, monkeypatch):
    monkeypatch.setattr(jobs, "_active", {str(i) for i in range(config.MAX_RUNNING_JOBS + config.MAX_WAITING_JOBS)})
    response = client.post("/generate-case", data={"company_name": "Acme"})
    assert response.status_code == 429 and response.json()["code"] == "server_busy"
    assert os.listdir(config.OUTPUTS_DIR) == []


def test_all_inputs_reach_the_writer(generate, gemini):
    generate(industry="Retail", period_from="2020", period_to="2022", protagonist_name="A. Rao",
             protagonist_title="CEO", preferences='{"language": "english-indian"}')
    prompt = gemini.prompts[0][2]
    for expected in ("Retail", "2020–2022", "A. Rao, CEO", "lakh/crore"):
        assert expected in prompt
