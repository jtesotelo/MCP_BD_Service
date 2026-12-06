"""End-to-end tests of the MCP tools through an in-memory MCP client."""

import sqlite3

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy import text

from mcp_bd_service import config
from mcp_bd_service.db.engine import get_engine
from mcp_bd_service.server import mcp
from tests.conftest import ToolCallError, parse_result

pytestmark = pytest.mark.anyio

EXPECTED_TOOLS = {
    "list_tables", "describe_table", "get_relationships", "search_schema",
    "sample_rows", "profile_column", "run_query",
}


@pytest.fixture
async def session(configured):
    async with create_connected_server_and_client_session(mcp._mcp_server) as s:
        yield s


async def call(session, name, args=None):
    return parse_result(await session.call_tool(name, args or {}))


async def test_tools_are_listed_and_read_only(session):
    tools = (await session.list_tools()).tools
    assert {t.name for t in tools} == EXPECTED_TOOLS
    assert all(t.annotations and t.annotations.readOnlyHint for t in tools)


async def test_list_tables(session):
    data = await call(session, "list_tables")
    tables = {t["table"]: t for t in data["tables"]}
    assert set(tables) == {"customers", "orders", "products", "order_items", "order_totals"}
    assert tables["customers"]["rows"] == 120
    assert tables["order_totals"]["kind"] == "view"
    assert "Synthetic" in data["database"]
    assert data["dialect"] == "sqlite"


async def test_describe_table(session):
    data = await call(session, "describe_table", {"table": "ORDERS"})
    assert data["table"] == "orders"
    assert data["foreign_keys"][0]["references_table"] == "customers"
    assert any(r["table"] == "order_items" for r in data["referenced_by"])
    assert len(data["sample_rows"]) == 3
    status = next(c for c in data["columns"] if c["name"] == "status")
    assert "cancelled" in status["description"]


async def test_masked_column_in_describe_and_sample(session):
    data = await call(session, "describe_table", {"table": "customers"})
    email = next(c for c in data["columns"] if c["name"] == "email")
    assert email["masked"] is True
    assert all(row["email"] == "***" for row in data["sample_rows"])
    rows = (await call(session, "sample_rows", {"table": "customers", "limit": 2}))["rows"]
    assert len(rows) == 2 and rows[0]["email"] == "***"


async def test_unknown_table_suggests_names(session):
    with pytest.raises(ToolCallError, match="Did you mean: orders"):
        await call(session, "describe_table", {"table": "order"})


async def test_relationships(session):
    edges = (await call(session, "get_relationships"))["relationships"]
    pairs = {(e["from_table"], e["to_table"]) for e in edges}
    assert pairs == {("orders", "customers"), ("order_items", "orders"),
                     ("order_items", "products")}


async def test_search_schema_uses_catalog_synonyms_and_accents(session):
    data = await call(session, "search_schema", {"keyword": "clientes"})
    assert data["tables"][0]["table"] == "customers"
    data = await call(session, "search_schema", {"keyword": "categoría"})
    assert {"table": "products", "column": "category"}.items() <= data["columns"][0].items()


async def test_profile_column(session):
    data = await call(session, "profile_column", {"table": "products", "column": "category"})
    assert data["distinct_values"] == 4
    assert {v["value"] for v in data["top_values"]} == {"Electrónica", "Hogar", "Deportes", "Libros"}
    price = await call(session, "profile_column", {"table": "products", "column": "price"})
    assert price["min"] <= price["avg"] <= price["max"]
    email = await call(session, "profile_column", {"table": "customers", "column": "email"})
    assert "top_values" not in email and "min" not in email


async def test_run_query_matches_sqlite(session, configured):
    sql = "SELECT status, COUNT(*) AS n FROM orders GROUP BY status ORDER BY status"
    data = await call(session, "run_query", {"sql": sql})
    with sqlite3.connect(configured) as conn:
        expected = [{"status": s, "n": n} for s, n in conn.execute(sql)]
    assert data["rows"] == expected
    assert data["truncated"] is False


async def test_run_query_masks_columns(session):
    data = await call(session, "run_query", {"sql": "SELECT email FROM customers LIMIT 3"})
    assert [r["email"] for r in data["rows"]] == ["***"] * 3


async def test_run_query_truncates(session, monkeypatch):
    monkeypatch.setenv("MAX_ROWS", "10")
    config.reset()
    data = await call(session, "run_query", {"sql": "SELECT * FROM orders"})
    assert data["row_count"] == 10 and data["truncated"] is True
    assert "COUNT" in data["note"]


async def test_run_query_rejects_writes_and_keeps_data(session, configured):
    with pytest.raises(ToolCallError, match="read queries"):
        await call(session, "run_query", {"sql": "DELETE FROM orders"})
    with sqlite3.connect(configured) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 800


async def test_run_query_timeout(session, monkeypatch):
    monkeypatch.setenv("QUERY_TIMEOUT_SECONDS", "0.5")
    config.reset()
    infinite = ("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) "
                "SELECT COUNT(*) FROM c")
    with pytest.raises(ToolCallError, match="time limit"):
        await call(session, "run_query", {"sql": infinite})


async def test_connection_is_read_only_even_without_guard(configured):
    with get_engine().connect() as conn:
        with pytest.raises(Exception, match="readonly|read-only|attempt to write"):
            conn.execute(text("DELETE FROM orders"))


async def test_schema_overview_resource(session):
    result = await session.read_resource("schema://overview")
    body = result.contents[0].text
    assert "orders (table)" in body and "customer_id -> customers(customer_id)" in body
