"""Runtime configuration, read from environment variables (and .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv

DEFAULT_DATABASE_URL = "sqlite:///database/sample.db"

_reset_hooks: list[Callable[[], None]] = []


def _split(value: str | None, lower: bool = True) -> frozenset[str]:
    if not value:
        return frozenset()
    return frozenset(
        (item.strip().lower() if lower else item.strip())
        for item in value.split(",")
        if item.strip()
    )


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL
    db_schema: str | None = None
    max_rows: int = 200
    query_timeout_seconds: float = 10.0
    max_bytes_billed: int = 1_000_000_000  # BigQuery: bytes a query may bill
    allowed_tables: frozenset[str] = field(default_factory=frozenset)
    denied_tables: frozenset[str] = field(default_factory=frozenset)
    masked_columns: frozenset[str] = field(default_factory=frozenset)
    catalog_path: Path = Path("metadata") / "catalog.yaml"
    count_rows_max_tables: int = 50
    log_level: str = "INFO"
    # HTTP transport
    transport: str = "stdio"
    host: str = "127.0.0.1"
    port: int = 8000
    auth_tokens: frozenset[str] = field(default_factory=frozenset)
    allow_no_auth: bool = False
    allowed_hosts: frozenset[str] = field(default_factory=frozenset)
    cors_origins: frozenset[str] = field(default_factory=frozenset)
    rate_limit_per_minute: int = 60
    stateless_http: bool = True
    trust_proxy: bool = False


@lru_cache
def get_settings() -> Settings:
    load_dotenv(Path.cwd() / ".env")
    env = os.environ
    catalog = env.get("CATALOG_PATH")
    return Settings(
        database_url=env.get("DATABASE_URL", DEFAULT_DATABASE_URL),
        db_schema=env.get("DB_SCHEMA") or None,
        max_rows=int(env.get("MAX_ROWS", "200")),
        query_timeout_seconds=float(env.get("QUERY_TIMEOUT_SECONDS", "10")),
        max_bytes_billed=int(env.get("MAX_BYTES_BILLED", "1000000000")),
        allowed_tables=_split(env.get("ALLOWED_TABLES")),
        denied_tables=_split(env.get("DENIED_TABLES")),
        masked_columns=_split(env.get("MASKED_COLUMNS")),
        catalog_path=(
            Path(catalog).expanduser()
            if catalog
            else Path("metadata") / "catalog.yaml"
        ),
        count_rows_max_tables=int(env.get("COUNT_ROWS_MAX_TABLES", "50")),
        log_level=env.get("FASTMCP_LOG_LEVEL", "INFO").upper(),
        transport=env.get("MCP_TRANSPORT", "stdio").lower(),
        host=env.get("MCP_HOST", "127.0.0.1"),
        port=int(env.get("MCP_PORT") or env.get("PORT") or "8000"),
        auth_tokens=_split(env.get("MCP_AUTH_TOKENS"), lower=False),
        allow_no_auth=_bool(env.get("MCP_ALLOW_NO_AUTH")),
        allowed_hosts=_split(env.get("MCP_ALLOWED_HOSTS"), lower=False),
        cors_origins=_split(env.get("MCP_CORS_ORIGINS"), lower=False),
        rate_limit_per_minute=int(env.get("MCP_RATE_LIMIT_PER_MINUTE", "60")),
        stateless_http=_bool(env.get("MCP_STATELESS_HTTP"), default=True),
        trust_proxy=_bool(env.get("MCP_TRUST_PROXY")),
    )


def on_reset(hook: Callable[[], None]) -> None:
    """Register a cache-clearing function to run on reset()."""
    _reset_hooks.append(hook)


def reset() -> None:
    """Reload settings and drop cached engines/schemas (used by tests and CLI)."""
    get_settings.cache_clear()
    for hook in _reset_hooks:
        hook()
