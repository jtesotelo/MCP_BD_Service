"""Streamable HTTP transport with bearer-token auth, rate limiting and CORS.

Layers, outermost first:
    CORS (optional) -> Gateway (/health, auth, rate limit) -> FastMCP app (/mcp)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from collections import defaultdict, deque
from collections.abc import Iterable

from mcp.server.transport_security import TransportSecuritySettings
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from mcp_bd_service.config import Settings

logger = logging.getLogger("mcp_bd_service.http")

MCP_PATH = "/mcp"
HEALTH_PATH = "/health"
MIN_TOKEN_LENGTH = 16
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class ConfigError(Exception):
    pass


async def _send_json(send: Send, status: int, body: dict, headers=()) -> None:
    payload = json.dumps(body).encode()
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode()),
            *headers,
        ],
    })
    await send({"type": "http.response.body", "body": payload})


class RateLimiter:
    """Sliding one-minute window per client key (in memory, per process)."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> float | None:
        """Return None if allowed, else seconds until the next request is allowed."""
        if self.per_minute <= 0:
            return None
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] >= 60:
            hits.popleft()
        if len(hits) >= self.per_minute:
            return max(0.0, 60 - (now - hits[0]))
        hits.append(now)
        return None


class Gateway:
    """Public health check, bearer-token authentication and rate limiting."""

    def __init__(self, app: ASGIApp, tokens: Iterable[str], rate_limit_per_minute: int):
        self.app = app
        self.tokens = [t.encode() for t in tokens]
        self.limiter = RateLimiter(rate_limit_per_minute)

    def _authorized(self, header: str) -> str | None:
        """Return a stable, non-secret client id if the token is valid."""
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return None
        candidate = token.strip().encode()
        valid = False
        for expected in self.tokens:  # check all tokens: constant time per token
            valid |= hmac.compare_digest(candidate, expected)
        if not valid:
            return None
        return "token:" + hashlib.sha256(candidate).hexdigest()[:12]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if scope["path"] == HEALTH_PATH and scope["method"] in ("GET", "HEAD"):
            await _send_json(send, 200, {"status": "ok"})
            return

        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        if self.tokens:
            client_id = self._authorized(headers.get("authorization", ""))
            if client_id is None:
                logger.warning("Rejected unauthenticated request to %s", scope["path"])
                await _send_json(
                    send, 401,
                    {"error": "unauthorized",
                     "message": "Send a valid 'Authorization: Bearer <token>' header."},
                    headers=[(b"www-authenticate", b'Bearer realm="mcp"')],
                )
                return
        else:
            client = scope.get("client") or ("unknown", 0)
            client_id = f"ip:{client[0]}"

        retry_after = self.limiter.check(client_id)
        if retry_after is not None:
            await _send_json(
                send, 429,
                {"error": "rate_limited",
                 "message": f"Too many requests. Retry in {retry_after:.0f}s."},
                headers=[(b"retry-after", str(int(retry_after) + 1).encode())],
            )
            return

        scope.setdefault("state", {})["client_id"] = client_id
        await self.app(scope, receive, send)


def validate(settings: Settings) -> None:
    """Refuse unsafe HTTP configurations before starting."""
    short = [t for t in settings.auth_tokens if len(t) < MIN_TOKEN_LENGTH]
    if short:
        raise ConfigError(
            f"MCP_AUTH_TOKENS must be at least {MIN_TOKEN_LENGTH} characters. "
            'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )
    if (
        not settings.auth_tokens
        and settings.host not in LOOPBACK_HOSTS
        and not settings.allow_no_auth
    ):
        raise ConfigError(
            f"Refusing to serve on {settings.host} without authentication. "
            "Set MCP_AUTH_TOKENS (recommended) or MCP_ALLOW_NO_AUTH=true."
        )


def transport_security(settings: Settings) -> TransportSecuritySettings:
    """DNS-rebinding protection: always on loopback, on elsewhere if hosts are listed."""
    hosts = set(settings.allowed_hosts)
    origins = set(settings.cors_origins)
    if settings.host in LOOPBACK_HOSTS:
        hosts |= {"127.0.0.1:*", "localhost:*", "[::1]:*"}
        origins |= {"http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"}
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=bool(hosts),
        allowed_hosts=sorted(hosts),
        allowed_origins=sorted(origins),
    )


def build_app(mcp, settings: Settings) -> ASGIApp:
    validate(settings)
    mcp.settings.streamable_http_path = MCP_PATH
    mcp.settings.stateless_http = settings.stateless_http
    mcp.settings.json_response = settings.stateless_http
    mcp.settings.transport_security = transport_security(settings)

    app: ASGIApp = Gateway(
        mcp.streamable_http_app(),
        tokens=settings.auth_tokens,
        rate_limit_per_minute=settings.rate_limit_per_minute,
    )
    if settings.cors_origins:
        app = CORSMiddleware(
            app,
            allow_origins=sorted(settings.cors_origins),
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id",
                           "Mcp-Protocol-Version", "Last-Event-ID"],
            expose_headers=["Mcp-Session-Id"],
        )
    return app


def run(mcp, settings: Settings) -> None:
    import uvicorn

    app = build_app(mcp, settings)
    if not settings.auth_tokens:
        logger.warning("HTTP server running WITHOUT authentication.")
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        proxy_headers=settings.trust_proxy,
        forwarded_allow_ips="*" if settings.trust_proxy else None,
    )
