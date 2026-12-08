"""Discover tables, columns and relationships of the configured database."""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from sqlalchemy import column as sa_column, func, inspect, select, table as sa_table_
from sqlalchemy.sql.expression import TableClause

from mcp_bd_service import config
from mcp_bd_service.db.engine import get_engine, limited_connection


@dataclass
class ColumnInfo:
    name: str
    type: str
    nullable: bool
    primary_key: bool
    python_type: type | None = None


@dataclass
class TableInfo:
    name: str
    kind: str  # "table" or "view"
    columns: list[ColumnInfo] = field(default_factory=list)
    foreign_keys: list[dict[str, Any]] = field(default_factory=list)

    def column(self, name: str) -> ColumnInfo:
        by_lower = {c.name.lower(): c for c in self.columns}
        found = by_lower.get(name.strip().lower())
        if found:
            return found
        names = [c.name for c in self.columns]
        hint = difflib.get_close_matches(name, names, n=3)
        raise ValueError(
            f"Unknown column '{name}' in table '{self.name}'. "
            + (f"Did you mean: {', '.join(hint)}? " if hint else "")
            + f"Columns: {', '.join(names)}."
        )


def _python_type(sa_type) -> type | None:
    try:
        return sa_type.python_type
    except (NotImplementedError, AttributeError):
        return None


def _is_visible(name: str) -> bool:
    settings = config.get_settings()
    lower = name.lower()
    if lower.startswith("sqlite_"):
        return False
    if lower in settings.denied_tables:
        return False
    if settings.allowed_tables and lower not in settings.allowed_tables:
        return False
    return True


@lru_cache
def get_schema() -> dict[str, TableInfo]:
    """All visible tables and views, keyed by their real name."""
    schema_name = config.get_settings().db_schema
    inspector = inspect(get_engine())

    entries = [(n, "table") for n in inspector.get_table_names(schema=schema_name)]
    entries += [(n, "view") for n in inspector.get_view_names(schema=schema_name)]

    tables: dict[str, TableInfo] = {}
    for name, kind in sorted(entries):
        if not _is_visible(name):
            continue
        try:
            pk = set(
                inspector.get_pk_constraint(name, schema=schema_name)
                .get("constrained_columns") or []
            )
        except Exception:
            pk = set()
        columns = [
            ColumnInfo(
                name=col["name"],
                type=str(col["type"]),
                nullable=bool(col.get("nullable", True)),
                primary_key=col["name"] in pk,
                python_type=_python_type(col["type"]),
            )
            for col in inspector.get_columns(name, schema=schema_name)
        ]
        try:
            fks = inspector.get_foreign_keys(name, schema=schema_name)
        except Exception:
            fks = []
        foreign_keys = [
            {
                "columns": fk["constrained_columns"],
                "references_table": fk["referred_table"],
                "references_columns": fk["referred_columns"],
            }
            for fk in fks
            if fk.get("referred_table")
        ]
        tables[name] = TableInfo(name, kind, columns, foreign_keys)
    return tables


def resolve_table(name: str) -> TableInfo:
    tables = get_schema()
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Provide a table name.")
    by_lower = {t.lower(): t for t in tables}
    real = by_lower.get(name.strip().lower())
    if real:
        return tables[real]
    hint = difflib.get_close_matches(name, list(tables), n=3)
    raise ValueError(
        f"Unknown table '{name}'. "
        + (f"Did you mean: {', '.join(hint)}? " if hint else "")
        + "Use list_tables or search_schema."
    )


def relationships() -> list[dict[str, Any]]:
    edges = []
    for table in get_schema().values():
        for fk in table.foreign_keys:
            edges.append({
                "from_table": table.name,
                "from_columns": fk["columns"],
                "to_table": fk["references_table"],
                "to_columns": fk["references_columns"],
            })
    return edges


def referenced_by(table_name: str) -> list[dict[str, Any]]:
    return [
        e for e in relationships()
        if e["to_table"].lower() == table_name.lower()
    ]


def sa_table(info: TableInfo) -> TableClause:
    """Lightweight SQLAlchemy table, so identifiers are quoted safely."""
    return sa_table_(
        info.name,
        *[sa_column(c.name) for c in info.columns],
        schema=config.get_settings().db_schema,
    )


def row_count(info: TableInfo) -> int | None:
    try:
        with limited_connection() as conn:
            if conn.dialect.name == "bigquery":
                # Free metadata; counting a view or lake table would bill a scan.
                from mcp_bd_service.db import bigquery

                return bigquery.metadata_row_count(conn, info.name)
            return conn.execute(
                select(func.count()).select_from(sa_table(info))
            ).scalar_one()
    except Exception:
        return None


config.on_reset(get_schema.cache_clear)
