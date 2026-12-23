import socket

import pytest
from fastapi.testclient import TestClient

from backend import app as app_module
from backend import config, jobs, scraper

FORM = {"company_name": "Acme"}


@pytest.mark.parametrize("data", [
    {}, {"company_name": "   "}, {"company_name": "x" * 121}, {**FORM, "challenge_text": "x" * 6001},
    {**FORM, "protagonist_name": "x" * 121}, {**FORM, "period_from": "last year"},
    {**FORM, "preferences": "not json"}, {**FORM, "preferences": '{"citationStyle": "evil"}'},
    {**FORM, "urls": '["file:///etc/passwd"]'}, {**FORM, "urls": '"x"'},
    {**FORM, "urls": str(["https://a.example"] * 11).replace("'", '"')},
])
def test_bad_input_gets_a_clear_4xx(client, data):
    response = client.post("/generate-case", data=data)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_oversized_body_is_refused(client, monkeypatch):
    big = {"files": ("a.pdf", b"%PDF-" + b"0" * (config.MAX_BODY_BYTES + 1))}
    assert client.post("/generate-case", data=FORM, files=big).status_code == 413
    assert client.post("/export-pdf", content=b"x" * (config.MAX_JSON_BYTES + 1)).status_code == 413


def test_oversized_body_without_a_declared_length_is_refused(client):
    def chunks():
        for _ in range(10):
            yield b"x" * config.MAX_JSON_BYTES
    response = client.post("/export-pdf", content=chunks(), headers={"content-type": "application/json"})
    assert response.status_code == 413 and "too large" in response.json()["detail"]


def test_rate_limit_answers_429_per_visitor(client):
    with TestClient(app_module.app, client=("127.0.0.1", 1)) as proxied:
        def post(ip):
            return proxied.post("/generate-case", data={}, headers={"x-forwarded-for": ip})

        # Invalid requests count as well.
        assert [post("8.8.8.8").status_code for _ in range(4)] == [422, 422, 422, 429]
        assert post("8.8.4.4").status_code == 422
        body = post("8.8.8.8").json()
    assert body["code"] == "rate_limited" and "wait a minute" in body["detail"]


@pytest.mark.parametrize("peer, forwarded, expected", [
    ("127.0.0.1", "8.8.8.8, 10.0.0.4", "8.8.8.8"),
    ("127.0.0.1", "1.1.1.1, 8.8.8.8", "8.8.8.8"),  # the left part is forged by the visitor
    ("127.0.0.1", "", "127.0.0.1"),
    ("9.9.9.9", "8.8.8.8", "9.9.9.9"),             # no proxy in front: ignore the header
])
def test_client_address_cannot_be_forged(peer, forwarded, expected):
    scope = {"type": "http", "client": (peer, 1), "headers": [(b"x-forwarded-for", forwarded.encode())]}
    assert app_module.client_ip(scope) == expected


@pytest.mark.parametrize("origin, allowed", [
    ("https://caseiq.example", True),
    ("https://caseiq-git-fix-my-team.vercel.app", True),
    ("https://evil.example", False),
    ("https://evil.vercel.app", False),
    ("https://caseiq-x-my-team.vercel.app.evil.example", False),
    ("null", False),
])
def test_cors_allows_only_known_origins(client, origin, allowed):
    response = client.get("/health", headers={"origin": origin})
    assert response.headers.get("access-control-allow-origin") == (origin if allowed else None)
    assert "access-control-allow-credentials" not in response.headers


def test_unexpected_errors_reveal_nothing(client, monkeypatch):
    def explode(case_id):
        raise RuntimeError("secret detail in /srv/app/backend")
    monkeypatch.setattr(jobs, "status", explode)
    response = client.get("/cases/" + "0" * 32, headers={"origin": "https://caseiq.example"})
    assert response.status_code == 500
    assert not any(word in response.text for word in ("secret", "/srv", "Traceback", "RuntimeError"))
    assert response.headers["access-control-allow-origin"]  # so the page can show the message


def test_unexpected_job_errors_reveal_nothing(generate, gemini):
    gemini.fail["writer"] = RuntimeError("secret detail in /srv/app")
    result = generate()
    assert result["status"] == "failed" and "secret" not in str(result) and "/srv" not in str(result)


def test_security_headers_and_docs_are_off(client):
    headers = client.get("/health").headers
    assert headers["x-content-type-options"] == "nosniff" and headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] and headers["content-security-policy"]
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.1", "100.64.0.1", "::1", "::ffff:127.0.0.1", "fd00::1", "0.0.0.0"])
def test_scraper_refuses_internal_addresses(monkeypatch, address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(family, socket.SOCK_STREAM, 6, "", (address, 80))])
    with pytest.raises(ValueError):
        scraper.public_address("harmless.example", 80)
    assert scraper.scrape_url("http://harmless.example/") == ""


def test_scraper_checks_every_redirect(monkeypatch):
    seen = []

    def fake_fetch(url, deadline):
        seen.append(url)
        if len(seen) > 1:
            scraper.public_address("169.254.169.254", 80)
        return 302, {"Location": "http://169.254.169.254/latest/meta-data"}, b""
    monkeypatch.setattr(scraper, "_fetch_once", fake_fetch)
    assert scraper.scrape_url("https://a.example/") == ""
    assert len(seen) == 2


def test_scraper_refuses_other_ports():
    assert scraper.scrape_url("http://8.8.8.8:6379/") == ""


def test_visitor_address_on_render(monkeypatch):
    def seen(*cloudflare):
        headers = [(b"x-forwarded-for", b"6.6.6.6, 8.8.8.8, 172.68.1.1, 10.0.0.1")]
        headers += [(b"cf-connecting-ip", value) for value in cloudflare]
        return app_module.client_ip({"type": "http", "client": ("127.0.0.1", 1), "headers": headers})

    assert seen(b"8.8.8.8") == "172.68.1.1"  # elsewhere the header could be forged, so it is ignored
    monkeypatch.setattr(config, "CLIENT_IP_HEADER", "cf-connecting-ip")
    assert seen(b"8.8.8.8") == "8.8.8.8"
    assert seen() == "172.68.1.1"
