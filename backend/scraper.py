# scraper.py — Single responsibility: fetch and clean text from URLs

import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from .config import MAX_URL_CHARS

MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 4
CONNECT_TIMEOUT_S = 10
TOTAL_TIMEOUT_S = 25
RETRY_WAIT_S = 1.5

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip",
    "Connection": "close",
}
# Wikimedia turns away programs that pretend to be a browser, and asks them to
# name themselves instead: https://meta.wikimedia.org/wiki/User-Agent_policy
_WIKIMEDIA_HEADERS = {
    **_HEADERS,
    "User-Agent": "CaseIQ/1.0 (+https://github.com/vivabaranwal/ai_casestudy) python-http.client",
    "Accept": "application/json, text/html;q=0.9",
}
_WIKIPEDIA_HOST = re.compile(r"^(?P<lang>[a-z][a-z0-9-]{1,15})(?:\.m)?\.wikipedia\.org$")
_NOT_ARTICLES = {"special", "file", "image", "media", "talk", "user", "user talk", "category", "template",
                 "help", "portal", "wikipedia", "draft", "module", "mediawiki"}
_TEXT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")


class _Temporary(Exception):
    """A failure worth one more try: rate limit, server error, timeout, dropped connection."""


def public_addresses(host: str, port: int) -> list[str]:
    """
    Resolve `host` and return its addresses, or raise ValueError if any address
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
    # IPv4 first: many hosts have no IPv6 route out, and the IPv6 address often comes first.
    return [str(ip) for ip in sorted(dict.fromkeys(addresses), key=lambda ip: ip.version)]


def public_address(host: str, port: int) -> str:
    """One checked public address of `host` (see public_addresses)."""
    return public_addresses(host, port)[0]


def headers_for(host: str) -> dict:
    wikimedia = host.lower().rstrip(".").endswith((".wikipedia.org", ".wikimedia.org"))
    return _WIKIMEDIA_HEADERS if wikimedia else _HEADERS


def _connect(host: str, port: int) -> socket.socket:
    """Connect to one of the checked addresses. Resolving a second time would let a
    hostile DNS server swap in an internal address (rebinding)."""
    error: OSError | None = None
    for address in public_addresses(host, port):
        try:
            return socket.create_connection((address, port), timeout=CONNECT_TIMEOUT_S)
        except OSError as e:
            error = e
    raise error or OSError("could not connect")


def _fetch_once(url: str, deadline: float):
    """GET one URL without following redirects. Returns (status, headers, body)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("not an http(s) URL")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if port not in (80, 443):
        raise ValueError("port not allowed")

    https = parts.scheme == "https"
    # The class sets the Host header: "host" for its default port, not "host:443".
    conn = (http.client.HTTPSConnection if https else http.client.HTTPConnection)(
        parts.hostname, port, timeout=CONNECT_TIMEOUT_S)
    sock = _connect(parts.hostname, port)
    try:
        if https:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parts.hostname)
        conn.sock = sock
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
        if parts.query:
            path += "?" + quote(parts.query, safe="/%:@!$&'()*+,;=~-._?")
        conn.request("GET", path, headers=headers_for(parts.hostname))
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


def _get(url: str, deadline: float):
    """GET with redirects, each one checked again, and one more try after a temporary
    failure. Returns (headers, body) of the final 200 answer."""
    tried_again = False
    while True:
        try:
            current = url
            for _ in range(MAX_REDIRECTS + 1):
                try:
                    status, headers, body = _fetch_once(current, deadline)
                except ssl.SSLError:
                    raise
                except (OSError, http.client.HTTPException) as e:  # timeouts and resets included
                    raise _Temporary(type(e).__name__) from e
                if status in (301, 302, 303, 307, 308) and headers.get("Location"):
                    current = urljoin(current, headers["Location"])  # re-checked on the next pass
                    continue
                if status == 429 or status >= 500:
                    raise _Temporary(f"HTTP {status}")
                if status != 200:
                    raise ValueError(f"HTTP {status}")
                return headers, _decoded(body, headers)
            raise ValueError("too many redirects")
        except _Temporary:
            if tried_again or time.monotonic() + RETRY_WAIT_S + CONNECT_TIMEOUT_S > deadline:
                raise
            tried_again = True
            time.sleep(RETRY_WAIT_S)


def _decoded(body: bytes, headers) -> bytes:
    encoding = (headers.get("Content-Encoding") or "").strip().lower()
    if encoding in ("", "identity"):
        return body
    if encoding not in ("gzip", "x-gzip", "deflate"):
        raise ValueError(f"unsupported content encoding {encoding}")
    # Bounded, so that a small compressed answer cannot expand into gigabytes.
    try:
        return zlib.decompressobj(zlib.MAX_WBITS | 32).decompress(body, MAX_PAGE_BYTES)
    except zlib.error as e:
        raise ValueError("the page could not be decompressed") from e


def _content_type(headers) -> tuple[str, str | None]:
    if hasattr(headers, "get_content_type"):
        return headers.get_content_type(), headers.get_content_charset()
    kind, _, rest = (headers.get("Content-Type") or "text/html").partition(";")
    charset = re.search(r"charset=\"?([\w.-]+)", rest)
    return kind.strip().lower(), charset.group(1) if charset else None


def _meta(soup, *names) -> str:
    for name in names:
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        if tag and str(tag.get("content", "")).strip():
            return re.sub(r"\s+", " ", str(tag["content"])).strip()[:200]
    return ""


def _clean(body: bytes, headers) -> dict:
    """Readable text, and the details a citation needs, of an HTML or plain-text page."""
    kind, charset = _content_type(headers)
    if kind not in _TEXT_TYPES:
        raise ValueError(f"unsupported content type {kind}")
    try:
        text = body.decode(charset or "utf-8", errors="replace")
    except LookupError:  # a charset Python does not know
        text = body.decode("utf-8", errors="replace")
    page = {"title": "", "site": "", "author": "", "date": ""}
    if kind != "text/plain":
        soup = BeautifulSoup(text, "html.parser")
        heading = soup.find("title")
        page = {
            "title": _meta(soup, "og:title", "citation_title")
                     or (heading.get_text(" ", strip=True)[:200] if heading else ""),
            "site": _meta(soup, "og:site_name", "application-name"),
            "author": _meta(soup, "citation_author", "author", "article:author", "parsely-author"),
            "date": _meta(soup, "citation_publication_date", "article:published_time", "date",
                          "datePublished", "parsely-pub-date"),
        }
        for tag in soup(["head", "script", "style", "nav", "footer", "header", "aside", "iframe", "noscript",
                         "form"]):
            tag.decompose()
        # Prefer the page's marked main content to its menus and teasers.
        main = soup.find("main") or soup.find("article") or soup.find(id="mw-content-text")
        if main is not None and len(main.get_text(strip=True)) > 500:
            soup = main
        text = soup.get_text(separator=" ", strip=True)
    if "://" in page["author"]:
        page["author"] = ""
    return {**page, "text": re.sub(r"\s+", " ", text).strip()[:MAX_URL_CHARS]}


def _wikipedia_title(url: str) -> tuple[str, str] | None:
    """(language, article title) of a Wikipedia article URL, else None."""
    parts = urlsplit(url)
    m = _WIKIPEDIA_HOST.match((parts.hostname or "").lower())
    if not m or m["lang"] == "www" or parts.scheme not in ("http", "https") or parts.port not in (None, 80, 443):
        return None
    if parts.path.startswith("/wiki/"):
        title = unquote(parts.path[len("/wiki/"):])
    elif parts.path == "/w/index.php":
        title = (parse_qs(parts.query).get("title") or [""])[0]
    else:
        return None
    title = title.replace("_", " ").strip()
    namespace = title.split(":", 1)[0].strip().lower() if ":" in title else ""
    if not title or namespace in _NOT_ARTICLES:
        return None
    return m["lang"], title


_WIKI_TAIL = re.compile(r"\n=+\s*(See also|References|Notes|Citations|Further reading|External links|Bibliography)"
                        r"\s*=+.*", re.DOTALL | re.IGNORECASE)


def _read_wikipedia(lang: str, title: str, deadline: float) -> dict:
    """An article as plain text from the Action API, which Wikimedia offers to programs.
    Its HTML pages are meant for browsers, and programs reading them may be turned away."""
    query = urlencode({
        "action": "query", "format": "json", "formatversion": "2", "redirects": "1",
        "prop": "extracts|revisions", "explaintext": "1", "exsectionformat": "wiki",
        "rvprop": "ids|timestamp", "titles": title,
    })
    headers, body = _get(f"https://{lang}.wikipedia.org/w/api.php?{query}", deadline)
    if _content_type(headers)[0] != "application/json":
        raise ValueError("Wikipedia did not answer with JSON")
    pages = (json.loads(body.decode("utf-8")).get("query") or {}).get("pages") or [{}]
    page = pages[0]
    if page.get("missing") or page.get("invalid"):
        raise ValueError("no such Wikipedia article")
    text = _WIKI_TAIL.sub("", page.get("extract") or "")
    text = re.sub(r"\s+", " ", re.sub(r"(?m)^=+\s*(.+?)\s*=+\s*$", r"\1.", text)).strip()
    if not text:
        raise ValueError("the Wikipedia article is empty")
    name = page.get("title") or title
    revision = (page.get("revisions") or [{}])[0]
    if revision.get("revid"):
        query = urlencode({"title": name, "oldid": revision["revid"]})
        permalink = f"https://{lang}.wikipedia.org/w/index.php?{query}"
    else:
        permalink = f"https://{lang}.wikipedia.org/wiki/{quote(name.replace(' ', '_'))}"
    return {"title": name, "site": "Wikipedia", "author": "", "date": str(revision.get("timestamp") or "")[:10],
            "permalink": permalink, "text": text[:MAX_URL_CHARS]}


def read_page(url: str) -> dict:
    """
    {url, text, title, site, author, date, error} for one link. `text` is "" and
    `error` says why when the page could not be read. Never raises.
    """
    page = {"url": url, "text": "", "title": "", "site": "", "author": "", "date": "", "error": ""}
    deadline = time.monotonic() + TOTAL_TIMEOUT_S
    try:
        wiki = _wikipedia_title(url)
        if wiki:
            try:
                return {**page, **_read_wikipedia(*wiki, deadline)}
            except Exception as e:
                print(f"[scraper] Wikipedia API failed, reading the page instead: {type(e).__name__}: {e}")
        headers, body = _get(url, deadline)
        page.update(_clean(body, headers))
        if not page["text"]:
            raise ValueError("the page has no readable text")
        if wiki:
            page["site"] = "Wikipedia"
            page["title"] = re.sub(r"\s+[-–—]\s+Wikipedia$", "", page["title"]) or wiki[1]
        return page
    except Exception as e:
        print(f"[scraper] could not read a link: {type(e).__name__}: {e}")
        return {**page, "text": "", "error": _reason(e)}


def _reason(e: Exception) -> str:
    """Why a link was not read, in a few words for the person, without internal detail."""
    message = str(e)
    if isinstance(e, _Temporary):
        if message == "HTTP 429":
            return "the site refused too many requests (HTTP 429)"
        if message.startswith("HTTP"):
            return f"the site had an error ({message})"
        if "Timeout" in message:
            return "the site did not answer in time"
        return "the site could not be reached"
    if isinstance(e, TimeoutError):
        return "the site did not answer in time"
    if isinstance(e, ssl.SSLError):
        return "its secure connection could not be verified"
    if message in ("HTTP 401", "HTTP 403"):
        return f"the site refused automated reading ({message})"
    if message.startswith("HTTP"):
        return f"the site answered {message}"
    if message in ("address is not public", "port not allowed", "not an http(s) URL", "no address"):
        return "this address is not allowed"
    return message[:80] or type(e).__name__


def scrape_url(url: str) -> str:
    """Return the readable text of a page, or "" on any failure. Never raises."""
    return read_page(url)["text"]


def scrape_multiple(urls: list[str]) -> list[dict]:
    """Read several URLs in parallel. Returns read_page() results, in order."""
    if not urls:
        return []
    with ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(read_page, urls))
