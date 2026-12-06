"""Start the real server as a subprocess over stdio, like an MCP client does."""

import os
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from tests.conftest import PROJECT_DIR, env_for, parse_result

pytestmark = pytest.mark.anyio


async def test_server_over_stdio(sample_db):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_bd_service.server"],
        cwd=str(PROJECT_DIR),
        env={**os.environ, **env_for(sample_db)},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name for t in (await session.list_tools()).tools}
            assert "run_query" in tools
            result = parse_result(await session.call_tool(
                "run_query", {"sql": "SELECT COUNT(*) AS n FROM customers"}
            ))
            assert result["rows"] == [{"n": 120}]
