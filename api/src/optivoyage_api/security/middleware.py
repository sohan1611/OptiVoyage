"""Request limits, rate limits, security headers and safe access logs (pure ASGI)."""

import json
import logging
import re
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable, MutableMapping, Sequence
from typing import Any, cast
from uuid import uuid4

from starlette.concurrency import run_in_threadpool

from optivoyage_api.errors import ProblemError
from optivoyage_api.security import identity
from optivoyage_api.services.accounts import AccountStore
from optivoyage_api.settings import Settings

type Scope = MutableMapping[str, Any]
type Message = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]
type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

logger = logging.getLogger("optivoyage_api.access")
UNLIMITED_PATHS = ("/api/v1/health", "/api/v1/ready")
IMPORT_PREFIX = "/api/v1/imports"
READ_METHODS = {"GET", "HEAD", "OPTIONS"}
REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{8,64}")
SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
]
API_CSP = (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")


class _BodyTooLargeError(Exception):
    pass


def problem(
    status: int, title: str, detail: str, headers: Sequence[tuple[bytes, bytes]] = ()
) -> tuple[Message, Message]:
    """Build an RFC 9457 problem response as raw ASGI messages."""
    body = json.dumps(
        {"type": "about:blank", "title": title, "status": status, "detail": detail}
    ).encode()
    start = {
        "type": "http.response.start",
        "status": status,
        "headers": [
            (b"content-type", b"application/problem+json"),
            (b"content-length", str(len(body)).encode()),
            *headers,
        ],
    }
    return start, {"type": "http.response.body", "body": body}


def client_key(scope: Scope) -> str:
    """First forwarded hop when behind the hosting proxy, else the socket peer."""
    for name, value in scope.get("headers", []):
        if name == b"x-forwarded-for":
            first = str(value.decode("latin-1")).split(",", 1)[0].strip()
            if first:
                return first
    client = scope.get("client")
    return str(client[0]) if client else "unknown"


class SlidingWindow:
    """Per-client request counts over the last 60 seconds, bounded in memory."""

    def __init__(self, limit: int, max_clients: int = 10_000) -> None:
        self.limit = limit
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._max_clients = max_clients

    def hit(self, key: str, now: float) -> int:
        """Record a request; return seconds to wait (0 when admitted)."""
        with self._lock:
            if len(self._hits) > self._max_clients:
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now - 60}
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - 60:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(1, int(hits[0] + 60 - now) + 1)
            hits.append(now)
            return 0


class SecurityMiddleware:
    """Bound request size and rate, add security headers and a request ID, log safely."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.requests = (
            SlidingWindow(settings.rate_limit_requests_per_minute)
            if settings.rate_limit_requests_per_minute
            else None
        )
        self.writes = (
            SlidingWindow(settings.rate_limit_writes_per_minute)
            if settings.rate_limit_writes_per_minute
            else None
        )

    def _limit(self, path: str) -> int:
        if path.startswith(IMPORT_PREFIX):
            return self.settings.import_max_bytes + 1_000_000
        return self.settings.max_request_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        method = str(scope.get("method", "GET"))
        path = str(scope.get("path", ""))
        incoming = next(
            (v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"x-request-id"),
            "",
        )
        request_id = incoming if REQUEST_ID.fullmatch(incoming) else uuid4().hex
        status = 500
        headers_sent = False

        async def send_with_headers(message: Message) -> None:
            nonlocal status, headers_sent
            if message["type"] == "http.response.start":
                status = int(message["status"])
                headers_sent = True
                extra = [*SECURITY_HEADERS, (b"x-request-id", request_id.encode())]
                if not path.startswith("/api/docs"):
                    extra.append(API_CSP)
                if self.settings.environment == "prod":
                    extra.append(
                        (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                    )
                existing = {name.lower() for name, _ in message.get("headers", [])}
                message["headers"] = [
                    *message.get("headers", []),
                    *[(name, value) for name, value in extra if name not in existing],
                ]
            await send(message)

        async def reject(
            status_code: int,
            title: str,
            detail: str,
            extra: Sequence[tuple[bytes, bytes]] = (),
        ) -> None:
            start, body = problem(status_code, title, detail, extra)
            await send_with_headers(start)
            await send_with_headers(body)

        try:
            if not path.startswith(UNLIMITED_PATHS) and method != "OPTIONS":
                now = time.monotonic()
                key = client_key(scope)
                for window, kind in ((self.requests, "requests"), (self.writes, "changes")):
                    if window is None or (kind == "changes" and method in READ_METHODS):
                        continue
                    wait = window.hit(key, now)
                    if wait:
                        await reject(
                            429,
                            "Too Many Requests",
                            f"Too many {kind} from this client; retry in {wait} s.",
                            [(b"retry-after", str(wait).encode())],
                        )
                        return
            limit = self._limit(path)
            declared = next(
                (v for k, v in scope.get("headers", []) if k == b"content-length"), None
            )
            if declared is not None and declared.isdigit() and int(declared) > limit:
                await reject(
                    413, "Payload Too Large", f"Requests may be at most {limit // 1000} kB."
                )
                return
            received = 0

            async def bounded_receive() -> Message:
                nonlocal received
                message = await receive()
                if message["type"] == "http.request":
                    received += len(message.get("body", b""))
                    if received > limit:
                        raise _BodyTooLargeError
                return message

            try:
                await self.app(scope, bounded_receive, send_with_headers)
            except _BodyTooLargeError:
                if not headers_sent:
                    await reject(
                        413, "Payload Too Large", f"Requests may be at most {limit // 1000} kB."
                    )
        finally:
            route = scope.get("route")
            template = getattr(route, "path", None) or "unmatched"
            logger.info(
                "request method=%s route=%s status=%d elapsed_ms=%d request_id=%s",
                method,
                template,
                status,
                (time.perf_counter() - started) * 1000,
                request_id,
            )


OPEN_PATHS = ("/api/v1/health", "/api/v1/ready", "/api/v1/openapi.json", "/api/docs")


class IdentityMiddleware:
    """Resolve the caller once per request and bind it for handlers and the jobs they start."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = str(scope.get("path", ""))
        if scope["type"] != "http" or scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return
        if path == "/api/v1/auth/google" and scope.get("method") == "POST":
            await self.app(scope, receive, send)
            return
        headers = {
            name.decode("latin-1").lower(): value.decode("latin-1")
            for name, value in scope.get("headers", [])
        }
        verify_account = self.settings.auth_mode == "accounts" and "authorization" in headers
        if path.startswith(OPEN_PATHS) and not verify_account:
            await self.app(scope, receive, send)
            return
        try:
            if verify_account:
                accounts = cast(AccountStore | None, getattr(scope["app"].state, "accounts", None))
                principal = await run_in_threadpool(
                    identity.resolve, self.settings, headers, accounts.resolve if accounts else None
                )
            else:
                principal = identity.resolve(self.settings, headers)
        except ProblemError as exc:
            extra = [(b"www-authenticate", b"Bearer")] if exc.status == 401 else []
            start, body = problem(exc.status, exc.title, exc.detail or exc.title, extra)
            await send(start)
            await send(body)
            return
        token = identity.use(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            identity.reset(token)
