"""Runtime configuration, read from environment variables (and .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE_URL = "sqlite:///database/sample.db"

_reset_hooks: list[Callable[[], None]] = []


def _split(value: str | None) -> frozenset[str]:
    if not value:
        return frozenset()
    return frozenset(
        item.strip().lower() for item in value.split(",") if item.strip()
    )


@dataclass(frozen=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL
    db_schema: str | None = None
    max_rows: int = 200
    query_timeout_seconds: float = 10.0
    allowed_tables: frozenset[str] = field(default_factory=frozenset)
    denied_tables: frozenset[str] = field(default_factory=frozenset)
    masked_columns: frozenset[str] = field(default_factory=frozenset)
    catalog_path: Path = PROJECT_DIR / "metadata" / "catalog.yaml"
    count_rows_max_tables: int = 50
    log_level: str = "INFO"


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
        allowed_tables=_split(env.get("ALLOWED_TABLES")),
        denied_tables=_split(env.get("DENIED_TABLES")),
        masked_columns=_split(env.get("MASKED_COLUMNS")),
        catalog_path=(
            Path(catalog).expanduser()
            if catalog
            else PROJECT_DIR / "metadata" / "catalog.yaml"
        ),
        count_rows_max_tables=int(env.get("COUNT_ROWS_MAX_TABLES", "50")),
        log_level=env.get("FASTMCP_LOG_LEVEL", "INFO").upper(),
    )


def on_reset(hook: Callable[[], None]) -> None:
    """Register a cache-clearing function to run on reset()."""
    _reset_hooks.append(hook)


def reset() -> None:
    """Reload settings and drop cached engines/schemas (used by tests and CLI)."""
    get_settings.cache_clear()
    for hook in _reset_hooks:
        hook()
