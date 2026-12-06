"""HTTP transport: auth, rate limiting, safety checks and a real server run."""

import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from mcp_bd_service.config import Settings
from mcp_bd_service.http_app import ConfigError, Gateway, transport_security, validate
from tests.conftest import PROJECT_DIR, env_for, parse_result

pytestmark = pytest.mark.anyio

TOKEN = "test-token-0123456789abcdef"
TOKEN_2 = "rotated-token-0123456789abcdef"


async def ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": scope["state"]["client_id"].encode()})


def client_for(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


# --- Gateway (unit) ---------------------------------------------------------

async def test_health_is_public():
    async with client_for(Gateway(ok_app, [TOKEN], 60)) as c:
        r = await c.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


@pytest.mark.parametrize("header", [None, "Bearer wrong-token-0123456789", f"Basic {TOKEN}", "Bearer "])
async def test_rejects_missing_or_invalid_token(header):
    headers = {"Authorization": header} if header else {}
    async with client_for(Gateway(ok_app, [TOKEN], 60)) as c:
        r = await c.post("/mcp", headers=headers)
    assert r.status_code == 401
    assert r.headers["www-authenticate"].startswith("Bearer")


async def test_accepts_any_configured_token():
    async with client_for(Gateway(ok_app, [TOKEN, TOKEN_2], 60)) as c:
        for token in (TOKEN, TOKEN_2):
            r = await c.post("/mcp", headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 200
            assert r.text.startswith("token:") and token not in r.text


async def test_rate_limit_per_client():
    async with client_for(Gateway(ok_app, [TOKEN, TOKEN_2], 2)) as c:
        auth = {"Authorization": f"Bearer {TOKEN}"}
        assert (await c.post("/mcp", headers=auth)).status_code == 200
        assert (await c.post("/mcp", headers=auth)).status_code == 200
        r = await c.post("/mcp", headers=auth)
        assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
        # Another client has its own budget.
        other = {"Authorization": f"Bearer {TOKEN_2}"}
        assert (await c.post("/mcp", headers=other)).status_code == 200


async def test_without_tokens_uses_client_ip():
    async with client_for(Gateway(ok_app, [], 60)) as c:
        r = await c.post("/mcp")
    assert r.status_code == 200 and r.text.startswith("ip:")


# --- Configuration safety -----------------------------------------------------

def test_validate_rejects_unsafe_configs():
    with pytest.raises(ConfigError, match="at least 16"):
        validate(Settings(auth_tokens=frozenset({"short"})))
    with pytest.raises(ConfigError, match="without authentication"):
        validate(Settings(host="0.0.0.0"))
    validate(Settings(host="0.0.0.0", allow_no_auth=True))
    validate(Settings(host="0.0.0.0", auth_tokens=frozenset({TOKEN})))
    validate(Settings(host="127.0.0.1"))


def test_transport_security():
    local = transport_security(Settings(host="127.0.0.1"))
    assert local.enable_dns_rebinding_protection and "localhost:*" in local.allowed_hosts
    public = transport_security(Settings(host="0.0.0.0"))
    assert not public.enable_dns_rebinding_protection
    pinned = transport_security(Settings(host="0.0.0.0", allowed_hosts=frozenset({"mcp.example.com"})))
    assert pinned.enable_dns_rebinding_protection and pinned.allowed_hosts == ["mcp.example.com"]


# --- Real server over HTTP ------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def http_server(sample_db):
    port = free_port()
    env = {**os.environ, **env_for(sample_db), "MCP_AUTH_TOKENS": TOKEN}
    proc = subprocess.Popen(
        [sys.executable, "-m", "mcp_bd_service.server", "--transport", "http", "--port", str(port)],
        cwd=PROJECT_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{base}/health", timeout=0.5).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if proc.poll() is not None:
                pytest.fail(proc.stdout.read().decode())
            time.sleep(0.1)
        else:
            pytest.fail("HTTP server did not start")
        yield base
    finally:
        proc.terminate()
        proc.wait(timeout=10)


async def test_mcp_over_http_with_token(http_server):
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with httpx.AsyncClient(headers=headers, timeout=30) as http:
        async with streamable_http_client(f"{http_server}/mcp", http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = {t.name for t in (await session.list_tools()).tools}
                assert {"list_tables", "run_query"} <= tools
                result = parse_result(await session.call_tool(
                    "run_query", {"sql": "SELECT COUNT(*) AS n FROM orders"}
                ))
                assert result["rows"] == [{"n": 800}]


async def test_http_requires_token(http_server):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    r = httpx.post(f"{http_server}/mcp", json=body)
    assert r.status_code == 401


async def test_http_rejects_foreign_host_header(http_server):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    r = httpx.post(
        f"{http_server}/mcp", json=body,
        headers={"Authorization": f"Bearer {TOKEN}", "Host": "evil.example.com",
                 "Accept": "application/json, text/event-stream"},
    )
    assert r.status_code >= 400 and r.status_code != 401


def test_cli_refuses_public_bind_without_token(sample_db):
    env = {**os.environ, **env_for(sample_db), "MCP_AUTH_TOKENS": "", "MCP_ALLOW_NO_AUTH": ""}
    result = subprocess.run(
        [sys.executable, "-m", "mcp_bd_service.server", "--transport", "http", "--host", "0.0.0.0",
         "--port", str(free_port())],
        cwd=PROJECT_DIR, env=env, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode != 0
    assert "Refusing to serve on 0.0.0.0" in result.stderr
