import gzip
import json
import socket
from email.message import Message
from urllib.parse import parse_qs, urlsplit

import pytest

from backend import scraper


def headers(content_type="text/html; charset=utf-8", **extra):
    message = Message()
    message["Content-Type"] = content_type
    for name, value in extra.items():
        message[name.replace("_", "-")] = value
    return message


ARTICLE = {"query": {"pages": [{
    "pageid": 1, "title": "Blinkit",
    "extract": "Blinkit, formerly Grofers, is an Indian quick commerce company.\n\n== History ==\n"
               "Zomato bought Blinkit in 2022.\n\n== References ==\nSingh, M. (2021). TechCrunch.",
    "revisions": [{"revid": 123, "timestamp": "2026-11-02T08:00:00Z"}]}]}}
PAGE = b"""<html><head><title>Blinkit - Wikipedia</title></head><body><nav>Menu</nav>
<main>""" + b"Blinkit is a quick commerce company. " * 30 + b"""</main><footer>Footer</footer></body></html>"""


class FakeWeb:
    """Stands in for _fetch_once: answers by URL, and records every request."""

    def __init__(self, answers):
        self.answers = answers
        self.urls = []

    def __call__(self, url, deadline):
        self.urls.append(url)
        for prefix, answer in self.answers.items():
            if url.startswith(prefix):
                answer = answer.pop(0) if isinstance(answer, list) else answer
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f"unexpected request {url}")


@pytest.fixture
def web(monkeypatch):
    def install(answers):
        fake = FakeWeb(answers)
        monkeypatch.setattr(scraper, "_fetch_once", fake)
        monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
        return fake
    return install


def test_wikipedia_articles_are_read_through_the_api(web):
    answer = (200, headers("application/json"), json.dumps(ARTICLE).encode())
    fake = web({"https://en.wikipedia.org/w/api.php": answer})
    page = scraper.read_page("https://en.m.wikipedia.org/wiki/Blinkit#History")
    query = parse_qs(urlsplit(fake.urls[0]).query)
    assert query["titles"] == ["Blinkit"] and query["explaintext"] == ["1"]
    assert page["error"] == "" and page["title"] == "Blinkit" and page["site"] == "Wikipedia"
    assert page["date"] == "2026-11-02" and "oldid=123" in page["permalink"]
    assert "Zomato bought Blinkit in 2022." in page["text"]
    assert "Singh" not in page["text"]  # the article's own reference list is left out


@pytest.mark.parametrize("url, title", [
    ("https://en.wikipedia.org/wiki/Zomato", "Zomato"),
    ("https://en.wikipedia.org/wiki/Tata_Consultancy_Services", "Tata Consultancy Services"),
    ("https://hi.wikipedia.org/wiki/%E0%A4%9C%E0%A4%BC%E0%A5%8B%E0%A4%AE%E0%A5%88%E0%A4%9F%E0%A5%8B", "ज़ोमैटो"),
    ("https://en.wikipedia.org/w/index.php?title=Swiggy&oldid=5", "Swiggy"),
    ("https://en.wikipedia.org/wiki/Special:Random", None),
    ("https://en.wikipedia.org.evil.example/wiki/Zomato", None),
    ("https://example.com/wiki/Zomato", None),
])
def test_wikipedia_article_urls_are_recognised(url, title):
    found = scraper._wikipedia_title(url)
    assert (found[1] if found else None) == title


def test_wikipedia_page_is_read_when_the_api_fails(web):
    fake = web({"https://en.wikipedia.org/w/api.php": (503, headers(), b""),
                "https://en.wikipedia.org/wiki/Blinkit": (200, headers(), PAGE)})
    page = scraper.read_page("https://en.wikipedia.org/wiki/Blinkit")
    assert page["title"] == "Blinkit" and page["site"] == "Wikipedia"
    assert page["text"].startswith("Blinkit is a quick commerce company.") and "Menu" not in page["text"]
    assert sum("api.php" in u for u in fake.urls) == 2  # one more try after the 503


def test_wikimedia_gets_a_named_client_and_other_sites_a_browser():
    assert scraper.headers_for("en.wikipedia.org")["User-Agent"].startswith("CaseIQ/")
    assert scraper.headers_for("upload.wikimedia.org")["User-Agent"].startswith("CaseIQ/")
    assert scraper.headers_for("wikipedia.org.evil.example")["User-Agent"].startswith("Mozilla/")


def test_a_refused_link_says_why(web):
    web({"https://shop.example/": (403, headers(), b"")})
    page = scraper.read_page("https://shop.example/")
    assert page["text"] == "" and page["error"] == "the site refused automated reading (HTTP 403)"


def test_a_rate_limit_is_tried_once_more(web):
    fake = web({"https://news.example/a": [(429, headers(), b""), (200, headers(), PAGE)]})
    assert scraper.read_page("https://news.example/a")["text"]
    assert len(fake.urls) == 2


def test_a_missing_page_is_not_tried_again(web):
    fake = web({"https://news.example/a": (404, headers(), b"")})
    assert scraper.read_page("https://news.example/a")["error"] == "the site answered HTTP 404"
    assert len(fake.urls) == 1


def test_a_timeout_is_reported(web):
    web({"https://slow.example/": [TimeoutError("page took too long"), TimeoutError("page took too long")]})
    assert scraper.read_page("https://slow.example/")["error"] == "the site did not answer in time"


def test_relative_redirects_are_followed(web):
    fake = web({"https://news.example/old": (301, {"Location": "/new"}, b""),
                "https://news.example/new": (200, headers(), PAGE)})
    assert scraper.read_page("https://news.example/old")["text"]
    assert fake.urls == ["https://news.example/old", "https://news.example/new"]


def test_compressed_pages_are_unpacked(web):
    web({"https://news.example/": (200, headers(Content_Encoding="gzip"), gzip.compress(PAGE))})
    assert scraper.read_page("https://news.example/")["text"].startswith("Blinkit is a quick commerce")


def test_page_details_for_citations_are_kept():
    html = b"""<html><head><title>Ignored</title><meta property="og:title" content="Zomato Q3 results">
    <meta property="og:site_name" content="Livemint"><meta name="author" content="Priya Rao">
    <meta property="article:published_time" content="2024-02-08T10:00:00Z"></head><body>Text</body></html>"""
    page = scraper._clean(html, headers())
    assert page == {"title": "Zomato Q3 results", "site": "Livemint", "author": "Priya Rao",
                    "date": "2024-02-08T10:00:00Z", "text": "Text"}


def test_other_content_types_are_refused(web):
    web({"https://files.example/a.zip": (200, headers("application/zip"), b"PK")})
    assert "unsupported content type" in scraper.read_page("https://files.example/a.zip")["error"]


def test_ipv4_is_tried_first_and_a_dead_address_is_skipped(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2620:0:861:ed1a::1", 443, 0, 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("208.80.154.224", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("208.80.154.225", 443))])
    tried = []

    def connect(address, timeout):
        tried.append(address[0])
        if len(tried) == 1:
            raise OSError("unreachable")
        return "socket"
    monkeypatch.setattr(socket, "create_connection", connect)
    assert scraper.public_addresses("en.wikipedia.org", 443)[0] == "208.80.154.224"
    assert scraper._connect("en.wikipedia.org", 443) == "socket"
    assert tried == ["208.80.154.224", "208.80.154.225"]


def test_scrape_multiple_keeps_the_order_and_the_reasons(web):
    web({"https://a.example/": (200, headers(), PAGE), "https://b.example/": (403, headers(), b"")})
    pages = scraper.scrape_multiple(["https://a.example/", "https://b.example/"])
    assert [p["url"] for p in pages] == ["https://a.example/", "https://b.example/"]
    assert pages[0]["text"] and pages[1]["error"].endswith("(HTTP 403)")
