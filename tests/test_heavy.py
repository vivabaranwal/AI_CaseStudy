import subprocess
import sys
import threading
import time

import pytest

from backend import app as app_module
from backend import config, heavy


def python(code, **options):
    return heavy.run([sys.executable, "-c", code], **{"timeout": 20, **options})


def test_children_do_not_get_the_api_key():
    out = python("import os; print('GEMINI_API_KEY' in os.environ, os.environ['EXTRA'])", extra_env={"EXTRA": "1"})
    assert out.split() == [b"False", b"1"]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux only")
def test_children_are_killed_before_the_api():
    assert python("print(open('/proc/self/oom_score_adj').read())").strip() == b"1000"


def test_a_killed_child_is_noticed():
    with pytest.raises(heavy.Killed):
        python("import os; os.kill(os.getpid(), 9)")
    # LibreOffice's launcher reports the death of its own child this way.
    with pytest.raises(heavy.Killed):
        python("raise SystemExit(137)")


def test_timeout_also_stops_grandchildren_and_frees_the_slot(tmp_path):
    marker = tmp_path / "alive"
    with pytest.raises(subprocess.TimeoutExpired):
        heavy.run(["sh", "-c", f"(sleep 2; touch {marker}) & wait"], timeout=0.5)
    time.sleep(2)
    assert not marker.exists()
    assert python("print(1)", wait=0.1).strip() == b"1"


def test_one_at_a_time():
    started = threading.Event()

    def first():
        started.set()
        python("import time; time.sleep(1.5)")

    thread = threading.Thread(target=first)
    thread.start()
    started.wait()
    time.sleep(0.3)
    with pytest.raises(heavy.Busy):
        python("print(1)", wait=0.1)
    thread.join()


@pytest.mark.parametrize("failure", [heavy.Killed(), heavy.Busy(), subprocess.TimeoutExpired("soffice", 1)])
def test_pdf_trouble_is_a_clear_503_and_word_still_works(client, generate, monkeypatch, failure):
    monkeypatch.setattr(app_module, "_soffice", lambda: "/usr/bin/soffice")
    case_id = generate()["case_id"]

    def fail(*_, **options):
        assert options["timeout"] + options["wait"] < 180  # nginx gives up then
        raise failure

    monkeypatch.setattr(heavy, "run", fail)
    response = client.post("/export-pdf", json={"case_id": case_id})
    assert (response.status_code, response.json()["code"]) == (503, "pdf_busy")
    assert response.json()["detail"].startswith("PDF export is busy, try again")
    assert client.get(f"/cases/{case_id}").json()["docx_base64"]


def test_a_finished_pdf_is_reused(client, generate, monkeypatch):
    monkeypatch.setattr(app_module, "_soffice", lambda: "/usr/bin/soffice")
    case_id = generate()["case_id"]
    with open(f"{config.OUTPUTS_DIR}/{case_id}/case_study.pdf", "wb") as f:
        f.write(b"%PDF-1.7")
    monkeypatch.setattr(heavy, "run", None)
    assert client.post("/export-pdf", json={"case_id": case_id}).content == b"%PDF-1.7"
