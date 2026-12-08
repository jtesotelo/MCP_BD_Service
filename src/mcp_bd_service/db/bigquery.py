"""Google BigQuery specifics (install with: pip install "mcp-bd-service[bigquery]").

BigQuery bills by bytes read, so this module keeps exploration cheap:
every query carries a bytes-billed cap and a job timeout, sample rows come
from the free table preview API, and row counts from table metadata.
Read-only access is enforced by IAM: use a service account with the
BigQuery Data Viewer and BigQuery Job User roles only.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection

from mcp_bd_service import config


def job_config(settings: config.Settings) -> Any:
    """Per-query limits: BigQuery rejects jobs that would bill more bytes."""
    from google.cloud.bigquery import QueryJobConfig

    return QueryJobConfig(
        maximum_bytes_billed=settings.max_bytes_billed,
        job_timeout_ms=int(settings.query_timeout_seconds * 1000),
    )


def _client(conn: Connection) -> Any:
    return conn.connection.driver_connection._client


def table_id(conn: Connection, name: str) -> str:
    dialect = conn.dialect
    dataset = config.get_settings().db_schema or dialect.dataset_id
    return f"{dialect.project_id}.{dataset}.{name}"


def _native_table(conn: Connection, name: str) -> Any | None:
    """The table's metadata, or None for views and external (lake) tables,
    whose rows cannot be counted or previewed for free."""
    table = _client(conn).get_table(
        table_id(conn, name), timeout=config.get_settings().query_timeout_seconds
    )
    return table if table.table_type == "TABLE" else None


def metadata_row_count(conn: Connection, name: str) -> int | None:
    table = _native_table(conn, name)
    if table is None or table.num_rows is None:
        return None
    return int(table.num_rows)


def preview_rows(
    conn: Connection, name: str, limit: int
) -> tuple[list[str], list[tuple]] | None:
    """First rows through the table preview API, which is not billed.
    Returns None when the table cannot be previewed (views, external tables)."""
    table = _native_table(conn, name)
    if table is None:
        return None
    rows = _client(conn).list_rows(
        table, max_results=limit, timeout=config.get_settings().query_timeout_seconds
    )
    fetched = [tuple(row.values()) for row in rows]
    return [field.name for field in rows.schema], fetched
