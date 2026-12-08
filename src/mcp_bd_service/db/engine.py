"""Read-only SQLAlchemy engine for any supported database."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Iterator

from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from mcp_bd_service import config

# SQLAlchemy dialect name -> sqlglot dialect name.
SQLGLOT_DIALECTS = {
    "sqlite": "sqlite",
    "postgresql": "postgres",
    "mysql": "mysql",
    "mariadb": "mysql",
    "mssql": "tsql",
    "oracle": "oracle",
    "duckdb": "duckdb",
    "snowflake": "snowflake",
    "bigquery": "bigquery",
}


class QueryTimeout(Exception):
    pass


class QueryTooExpensive(Exception):
    pass


def _sqlite_engine(database: str | None) -> Engine:
    if not database or database == ":memory:":
        raise ValueError("DATABASE_URL must point to a SQLite file.")
    path = Path(database).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(
            f"SQLite database not found: {path}. "
            "Set DATABASE_URL, or create a demo database with: mcp-bd-service sample-db"
        )
    uri = path.as_uri() + "?mode=ro"

    def connect():
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False, timeout=10)
        conn.execute("PRAGMA query_only = ON")
        return conn

    return create_engine("sqlite://", creator=connect, poolclass=NullPool)


@lru_cache
def get_engine() -> Engine:
    settings = config.get_settings()
    url = make_url(settings.database_url)
    backend = url.get_backend_name()

    if backend == "sqlite":
        return _sqlite_engine(url.database)
    if backend == "bigquery" and not (url.database or settings.db_schema):
        raise ValueError(
            "BigQuery URLs must include the dataset: bigquery://PROJECT/DATASET"
        )

    # BigQuery's client is stateless HTTP: a pre-ping would be an extra job per query.
    engine = create_engine(url, pool_pre_ping=backend != "bigquery")

    read_only_sql = {
        "postgresql": "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY",
        "mysql": "SET SESSION TRANSACTION READ ONLY",
        "mariadb": "SET SESSION TRANSACTION READ ONLY",
    }.get(backend)

    if read_only_sql:
        @event.listens_for(engine, "connect")
        def _set_read_only(dbapi_conn, _record):
            cursor = dbapi_conn.cursor()
            cursor.execute(read_only_sql)
            cursor.close()

    return engine


def dialect_name() -> str:
    return get_engine().dialect.name


def query_scope() -> tuple[str | None, str | None]:
    """(catalog, schema) that queries may reference: BigQuery's project and
    dataset, or DB_SCHEMA for other databases. None means unrestricted."""
    settings = config.get_settings()
    url = make_url(settings.database_url)
    if url.get_backend_name() == "bigquery":
        return url.host or None, settings.db_schema or url.database
    return None, settings.db_schema


def _limit_error(exc: Exception, timeout: float) -> Exception | None:
    text = str(exc).lower()
    if "bytesbilledlimitexceeded" in text or "limit for bytes billed" in text:
        limit = config.get_settings().max_bytes_billed
        return QueryTooExpensive(
            f"Query would read more than {limit:,} bytes (MAX_BYTES_BILLED). "
            "Select only the needed columns and filter on partition or "
            "clustering columns; avoid SELECT *."
        )
    if (
        "interrupted" in text
        or "statement timeout" in text
        or "max_execution_time" in text
        or "timed out" in text
    ):
        return QueryTimeout(
            f"Query exceeded the {timeout:g}s time limit. "
            "Add filters or aggregate the data."
        )
    return None


def sqlglot_dialect() -> str | None:
    # From the URL, so validating a query never needs a connection or
    # cloud credentials.
    backend = make_url(config.get_settings().database_url).get_backend_name()
    return SQLGLOT_DIALECTS.get(backend)


@contextmanager
def limited_connection() -> Iterator[Connection]:
    """Connection that aborts queries running longer than the timeout."""
    settings = config.get_settings()
    timeout = settings.query_timeout_seconds
    engine = get_engine()
    name = engine.dialect.name

    with engine.connect() as conn:
        raw = None
        if name == "sqlite":
            raw = conn.connection.driver_connection
            deadline = time.monotonic() + timeout
            raw.set_progress_handler(
                lambda: 1 if time.monotonic() > deadline else 0, 1000
            )
        elif name == "postgresql":
            conn.exec_driver_sql(f"SET statement_timeout = {int(timeout * 1000)}")
        elif name in ("mysql", "mariadb"):
            conn.exec_driver_sql(
                f"SET SESSION MAX_EXECUTION_TIME = {int(timeout * 1000)}"
            )
        elif name == "bigquery":
            from mcp_bd_service.db import bigquery

            conn.execution_options(job_config=bigquery.job_config(settings))
        try:
            yield conn
        except Exception as exc:
            friendly = _limit_error(exc, timeout)
            if friendly is not None:
                raise friendly from exc
            raise
        finally:
            if raw is not None:
                raw.set_progress_handler(None, 0)
            conn.rollback()


config.on_reset(get_engine.cache_clear)
