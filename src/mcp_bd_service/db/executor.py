"""Execute validated read-only queries with row limits, timeouts and masking."""

from __future__ import annotations

import datetime as dt
import decimal
import uuid
from typing import Any, Iterable

from sqlalchemy import select

from mcp_bd_service import config
from mcp_bd_service.db.engine import (
    get_engine,
    limited_connection,
    query_scope,
    sqlglot_dialect,
)
from mcp_bd_service.db.introspect import TableInfo, get_schema, sa_table
from mcp_bd_service.db.query_guard import validate_query

MASK = "***"


def jsonable(value: Any) -> Any:
    if isinstance(value, dict):  # BigQuery STRUCT / JSON
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):  # BigQuery ARRAY
        return [jsonable(v) for v in value]
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<binary {len(bytes(value))} bytes>"
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def is_masked(column: str, table: str | None = None) -> bool:
    masked = config.get_settings().masked_columns
    col = column.lower()
    if col in masked:
        return True
    return bool(table) and f"{table.lower()}.{col}" in masked


def _rows(
    columns: list[str], raw_rows: Iterable, table: str | None = None
) -> list[dict[str, Any]]:
    masked = [is_masked(c, table) for c in columns]
    return [
        {
            col: MASK if hide and value is not None else jsonable(value)
            for col, value, hide in zip(columns, row, masked)
        }
        for row in raw_rows
    ]


def run_query(sql: str) -> dict[str, Any]:
    settings = config.get_settings()
    catalog, schema = query_scope()
    validate_query(
        sql,
        dialect=sqlglot_dialect(),
        visible_tables=get_schema().keys(),
        allowed_tables=settings.allowed_tables,
        denied_tables=settings.denied_tables,
        schema=schema,
        catalog=catalog,
    )

    statement = sql.strip().rstrip(";").strip()
    if get_engine().dialect.paramstyle in ("pyformat", "format"):
        statement = statement.replace("%", "%%")

    with limited_connection() as conn:
        result = conn.exec_driver_sql(statement)
        if not result.returns_rows:
            raise ValueError("The query does not return rows.")
        columns = list(result.keys())
        fetched = result.fetchmany(settings.max_rows + 1)

    truncated = len(fetched) > settings.max_rows
    rows = _rows(columns, fetched[: settings.max_rows])
    response: dict[str, Any] = {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
    }
    if truncated:
        response["note"] = (
            f"Only the first {settings.max_rows} rows are shown. "
            "Use COUNT/GROUP BY or filters instead of reading all rows."
        )
    return response


def sample_rows(info: TableInfo, limit: int) -> list[dict[str, Any]]:
    limit = max(0, min(int(limit), config.get_settings().max_rows))
    if limit == 0:
        return []
    with limited_connection() as conn:
        if conn.dialect.name == "bigquery":
            from mcp_bd_service.db import bigquery

            preview = bigquery.preview_rows(conn, info.name, limit)
            if preview is not None:
                columns, fetched = preview
                return _rows(columns, fetched, table=info.name)
        result = conn.execute(select(sa_table(info)).limit(limit))
        columns = list(result.keys())
        return _rows(columns, result.fetchall(), table=info.name)
