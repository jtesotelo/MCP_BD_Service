"""Generic, read-only MCP server for any SQL database.

The server knows nothing about the data in advance: it discovers the
schema at runtime, so any MCP client (Claude, Copilot, Cursor, ChatGPT,
local models...) can explore the database and answer questions about it.

Run:  mcp-bd-service [--db-url URL] [--transport stdio|http]
      (or python -m mcp_bd_service.server)
"""

from __future__ import annotations

import argparse
import os
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_bd_service import __version__, config
from mcp_bd_service.analytics.profile import profile_column as _profile_column
from mcp_bd_service.catalog import catalog
from mcp_bd_service.db import executor
from mcp_bd_service.db.engine import dialect_name
from mcp_bd_service.db.introspect import (
    get_schema,
    referenced_by,
    relationships,
    resolve_table,
    row_count,
)

INSTRUCTIONS = """
Read-only access to a SQL database whose content is not known in advance.
Recommended workflow:
1. list_tables (or search_schema with a keyword from the question) to find
   relevant tables.
2. describe_table on those tables to learn columns, keys, relationships and
   example rows. Use profile_column to see the real values of a column
   (categories, ranges) before filtering on it.
3. run_query with a single SELECT. Compute counts, sums, averages and
   rankings in SQL (COUNT/SUM/AVG/GROUP BY); never count rows by hand.
Only use table and column names returned by these tools. Never invent data:
if a result is truncated, it is not the complete set.
"""

READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

mcp = FastMCP(
    "MCP_BD_Service",
    instructions=INSTRUCTIONS,
    log_level=os.getenv("FASTMCP_LOG_LEVEL", "INFO").upper(),
)


@mcp.tool(annotations=READ_ONLY)
def list_tables() -> dict[str, Any]:
    """List all tables and views with their description, column count and row count."""
    settings = config.get_settings()
    schema = get_schema()
    count_rows = len(schema) <= settings.count_rows_max_tables
    tables = []
    for info in schema.values():
        entry: dict[str, Any] = {
            "table": info.name,
            "kind": info.kind,
            "columns": len(info.columns),
        }
        if count_rows:
            entry["rows"] = row_count(info)
        description = catalog.table_doc(info.name)["description"]
        if description:
            entry["description"] = description
        tables.append(entry)
    return {
        "database": catalog.database_description(),
        "dialect": dialect_name(),
        "tables": tables,
    }


@mcp.tool(annotations=READ_ONLY)
def describe_table(table: str, sample_rows: int = 3) -> dict[str, Any]:
    """Columns (type, nullability, keys, description), foreign keys, tables that
    reference it, synonyms and a few example rows of one table."""
    info = resolve_table(table)
    doc = catalog.table_doc(info.name)
    return {
        "table": info.name,
        "kind": info.kind,
        "description": doc["description"],
        "synonyms": doc["synonyms"],
        "columns": [
            {
                "name": c.name,
                "type": c.type,
                "nullable": c.nullable,
                "primary_key": c.primary_key,
                **({"masked": True} if executor.is_masked(c.name, info.name) else {}),
                **({"description": d} if (d := doc["columns"].get(c.name.lower())) else {}),
            }
            for c in info.columns
        ],
        "foreign_keys": info.foreign_keys,
        "referenced_by": [
            {"table": e["from_table"], "columns": e["from_columns"],
             "references_columns": e["to_columns"]}
            for e in referenced_by(info.name)
        ],
        "sample_rows": executor.sample_rows(info, sample_rows),
    }


@mcp.tool(annotations=READ_ONLY)
def get_relationships() -> dict[str, Any]:
    """All foreign-key relationships between tables (how to JOIN them)."""
    return {"relationships": relationships()}


@mcp.tool(annotations=READ_ONLY)
def search_schema(keyword: str) -> dict[str, Any]:
    """Find tables and columns whose name, description or synonyms match a
    keyword (accent-insensitive, any language used in the catalog)."""
    return catalog.search(keyword, get_schema())


@mcp.tool(annotations=READ_ONLY)
def sample_rows(table: str, limit: int = 5) -> dict[str, Any]:
    """Return the first rows of a table to see what the data looks like."""
    info = resolve_table(table)
    return {"table": info.name, "rows": executor.sample_rows(info, limit)}


@mcp.tool(annotations=READ_ONLY)
def profile_column(table: str, column: str, top: int = 10) -> dict[str, Any]:
    """Statistics of a column: nulls, distinct values, min/max/avg and the most
    frequent values. Use it to learn valid filter values."""
    return _profile_column(table, column, top)


@mcp.tool(annotations=READ_ONLY)
def run_query(sql: str) -> dict[str, Any]:
    """Run ONE read-only SQL query (SELECT or WITH ... SELECT) in the database's
    SQL dialect. Results are limited in rows and execution time."""
    return executor.run_query(sql)


@mcp.resource("schema://overview")
def schema_overview() -> str:
    """Compact overview of every table, its columns and relationships."""
    lines = []
    description = catalog.database_description()
    if description:
        lines += [description, ""]
    for info in get_schema().values():
        doc = catalog.table_doc(info.name)
        cols = ", ".join(
            f"{c.name} {c.type}{' PK' if c.primary_key else ''}" for c in info.columns
        )
        header = f"- {info.name} ({info.kind})"
        if doc["description"]:
            header += f": {doc['description']}"
        lines += [header, f"    columns: {cols}"]
        for fk in info.foreign_keys:
            lines.append(
                f"    {', '.join(fk['columns'])} -> "
                f"{fk['references_table']}({', '.join(fk['references_columns'])})"
            )
    return "\n".join(lines)


@mcp.prompt()
def explore_database(question: str) -> str:
    """Prompt template to answer a question about the database step by step."""
    return (
        f"Answer this question using the database tools: {question}\n\n"
        f"{INSTRUCTIONS.strip()}\n"
        "Answer in the same language as the question and mention the query used."
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="mcp-bd-service",
        description="Read-only MCP server for SQL databases. "
        "Other commands: catalog init, sample-db, chat.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--db-url", help="SQLAlchemy URL (overrides DATABASE_URL).")
    parser.add_argument("--transport", choices=["stdio", "http"],
                        help="stdio for local clients, http for remote ones "
                             "(overrides MCP_TRANSPORT; default stdio).")
    parser.add_argument("--host", help="HTTP bind address (overrides MCP_HOST).")
    parser.add_argument("--port", type=int, help="HTTP port (overrides MCP_PORT).")
    args = parser.parse_args(argv)

    overrides = {
        "DATABASE_URL": args.db_url,
        "MCP_TRANSPORT": args.transport,
        "MCP_HOST": args.host,
        "MCP_PORT": str(args.port) if args.port else None,
    }
    for key, value in overrides.items():
        if value:
            os.environ[key] = value
    config.reset()
    settings = config.get_settings()

    if settings.transport == "http":
        from mcp_bd_service import http_app

        try:
            http_app.run(mcp, settings)
        except http_app.ConfigError as exc:
            raise SystemExit(f"Configuration error: {exc}") from None
    elif settings.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        raise SystemExit("MCP_TRANSPORT must be 'stdio' or 'http'.")


if __name__ == "__main__":
    main()
