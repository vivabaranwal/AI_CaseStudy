# scraper.py — Single responsibility: fetch and clean text from URLs

import http.client
import ipaddress
import re
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urljoin, urlsplit

from bs4 import BeautifulSoup

from .config import MAX_URL_CHARS

MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 4
CONNECT_TIMEOUT_S = 10
TOTAL_TIMEOUT_S = 25

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
    "Accept-Language": "en-US,en;q=0.9",
    "Connection": "close",
}


def public_address(host: str, port: int) -> str:
    """
    Resolve `host` and return one address, or raise ValueError if any address
    is private, loopback, link-local (cloud metadata) or otherwise not public.
    """
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
    for ip in addresses:
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise ValueError("address is not public")
    if not addresses:
        raise ValueError("no address")
    return str(addresses[0])


def _fetch_once(url: str, deadline: float):
    """GET one URL without following redirects. Returns (status, headers, body)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("not an http(s) URL")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if port not in (80, 443):
        raise ValueError("port not allowed")

    # Connect to the exact address that was checked. Resolving a second time
    # would let a hostile DNS server swap in an internal address (rebinding).
    address = public_address(parts.hostname, port)
    conn = http.client.HTTPConnection(parts.hostname, port, timeout=CONNECT_TIMEOUT_S)
    sock = socket.create_connection((address, port), timeout=CONNECT_TIMEOUT_S)
    try:
        if parts.scheme == "https":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parts.hostname)
        conn.sock = sock
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
        if parts.query:
            path += "?" + quote(parts.query, safe="/%:@!$&'()*+,;=~-._?")
        conn.request("GET", path, headers=_HEADERS)
        response = conn.getresponse()
        body = b""
        while len(body) < MAX_PAGE_BYTES:
            if time.monotonic() > deadline:
                raise TimeoutError("page took too long")
            chunk = response.read1(65536)
            if not chunk:
                break
            body += chunk
        return response.status, response.headers, body
    finally:
        sock.close()
        conn.close()


def _clean(body: bytes, headers) -> str:
    kind = headers.get_content_type()
    if kind not in ("text/html", "application/xhtml+xml", "text/plain"):
        raise ValueError(f"unsupported content type {kind}")
    text = body.decode(headers.get_content_charset() or "utf-8", errors="replace")
    if kind != "text/plain":
        soup = BeautifulSoup(text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "iframe", "noscript"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()[:MAX_URL_CHARS]


def scrape_url(url: str) -> str:
    """Return the readable text of a page, or "" on any failure. Never raises."""
    deadline = time.monotonic() + TOTAL_TIMEOUT_S
    try:
        for _ in range(MAX_REDIRECTS + 1):
            status, headers, body = _fetch_once(url, deadline)
            if status in (301, 302, 303, 307, 308) and headers.get("Location"):
                url = urljoin(url, headers["Location"])  # re-checked on the next pass
                continue
            if status != 200:
                raise ValueError(f"HTTP {status}")
            return _clean(body, headers)
        raise ValueError("too many redirects")
    except Exception as e:
        print(f"[scraper] could not read a link: {type(e).__name__}: {e}")
        return ""


def scrape_multiple(urls: list[str]) -> list[dict]:
    """Fetch several URLs in parallel. Returns [{url, text}], text "" on failure."""
    if not urls:
        return []
    with ThreadPoolExecutor(max_workers=5) as pool:
        return [{"url": u, "text": t} for u, t in zip(urls, pool.map(scrape_url, urls))]
