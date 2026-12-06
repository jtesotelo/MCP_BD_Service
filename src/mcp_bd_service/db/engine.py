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

    engine = create_engine(url, pool_pre_ping=True)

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


def sqlglot_dialect() -> str | None:
    return SQLGLOT_DIALECTS.get(dialect_name())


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
        try:
            yield conn
        except Exception as exc:
            text = str(exc).lower()
            if (
                "interrupted" in text
                or "statement timeout" in text
                or "max_execution_time" in text
            ):
                raise QueryTimeout(
                    f"Query exceeded the {timeout:g}s time limit. "
                    "Add filters or aggregate the data."
                ) from exc
            raise
        finally:
            if raw is not None:
                raw.set_progress_handler(None, 0)
            conn.rollback()


config.on_reset(get_engine.cache_clear)
