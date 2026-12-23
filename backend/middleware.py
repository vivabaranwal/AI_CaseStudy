# middleware.py — Plain ASGI middleware applied to every request.

import json

from limits import parse_many
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter

SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"strict-transport-security", b"max-age=31536000"),
    (b"cache-control", b"no-store"),
]
API_CSP = (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")


async def _send_json(send, status: int, message: str, code: str) -> None:
    body = json.dumps({"detail": message, "code": code}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


class SecurityHeaders:
    def __init__(self, app, csp: bool = True):
        self.app = app
        self.headers = SECURITY_HEADERS + ([API_CSP] if csp else [])

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), *self.headers]}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class HideErrors:
    """Turn an unexpected exception into a plain 500. Details go to the log only."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def track(message):
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, track)
        except Exception:
            import traceback
            traceback.print_exc()
            if not started:
                await _send_json(send, 500, "Something went wrong on the server. Please try again.", "internal")


class _BodyTooLarge(Exception):
    pass


class BodyLimit:
    """
    Refuse a body over the limit while it is still arriving, before it is parsed.
    nginx applies the same rule in front of the app; this covers running without it.
    """

    def __init__(self, app, upload_limit: int, default_limit: int, upload_path: str):
        self.app = app
        self.upload_limit, self.default_limit, self.upload_path = upload_limit, default_limit, upload_path

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self.upload_limit if scope["path"].rstrip("/") == self.upload_path else self.default_limit
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        received = 0
        started = exceeded = False

        async def refuse():
            await _send_json(send, 413, f"The request is too large. The limit is {max(limit // 1024, 1)} KB."
                             if limit < 1024 * 1024 else
                             f"The files are too large. The limit is {limit // (1024 * 1024)} MB in total.",
                             "too_large")

        if not declared.isdigit() or int(declared) > limit:
            return await refuse()

        async def limited_receive():
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def track(message):
            nonlocal started
            if exceeded and not started:
                return  # the framework's own generic error; refuse() answers instead
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, limited_receive, track)
        except _BodyTooLarge:
            pass
        if exceeded and not started:
            await refuse()


class RateLimit:
    """
    Per-visitor limits, counted before the body is read, so that rejected and
    malformed requests count too. Counters live in memory: run one worker.
    """

    def __init__(self, app, limits: dict[str, str], default: str, client_ip, storage: MemoryStorage):
        self.app = app
        self.limits = {path: parse_many(rule) for path, rule in limits.items()}
        self.default = parse_many(default)
        self.client_ip = client_ip
        self.limiter = FixedWindowRateLimiter(storage)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"].rstrip("/")
        group = path if path in self.limits else "other"
        ip = self.client_ip(scope)
        if all([self.limiter.hit(rule, group, ip) for rule in self.limits.get(group, self.default)]):
            return await self.app(scope, receive, send)
        await _send_json(send, 429, "You have made too many requests. Please wait a minute and try again. "
                                    "There is also a daily limit per visitor.", "rate_limited")
