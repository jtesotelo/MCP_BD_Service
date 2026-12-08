"""Validate that a SQL string is a single, read-only query over visible tables.

This is one layer of defense. The connection itself is also read-only
(SQLite mode=ro / query_only, PostgreSQL and MySQL read-only sessions);
in production, use a database user with SELECT-only grants as well.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

logging.getLogger("sqlglot").setLevel(logging.ERROR)


class QueryRejected(ValueError):
    pass


_FORBIDDEN_NODES = tuple(
    getattr(exp, name)
    for name in (
        "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter",
        "TruncateTable", "Command", "Into", "Pragma", "Attach", "Detach",
        "Set", "Use", "Transaction", "Commit", "Rollback", "Copy",
        "LoadData", "Grant", "Revoke", "Analyze",
    )
    if hasattr(exp, name)
)

_FORBIDDEN_FUNCTIONS = {
    "load_extension", "readfile", "writefile", "edit", "fts3_tokenizer",
    "sleep", "pg_sleep", "benchmark",
    "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_stat_file",
    "lo_import", "lo_export", "dblink", "dblink_exec",
    "pg_terminate_backend", "pg_cancel_backend", "set_config",
    "xp_cmdshell", "openrowset", "opendatasource",
    "load_file",
}

_SYSTEM_SCHEMAS = {
    "information_schema", "pg_catalog", "mysql", "sys", "performance_schema",
}


def _function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return node.sql_name().lower()


def validate_query(
    sql: str,
    *,
    dialect: str | None,
    visible_tables: Iterable[str],
    allowed_tables: Iterable[str] = (),
    denied_tables: Iterable[str] = (),
    schema: str | None = None,
    catalog: str | None = None,
) -> exp.Expression:
    """Return the parsed query, or raise QueryRejected with a helpful message.

    ``schema`` / ``catalog``, when given, are the only schema (BigQuery
    dataset) and catalog (BigQuery project) that tables may be qualified with.
    """
    if not isinstance(sql, str) or not sql.strip():
        raise QueryRejected("Provide a SQL query.")

    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except ParseError as exc:
        raise QueryRejected(f"Could not parse the SQL: {exc}") from exc

    if len(statements) != 1:
        raise QueryRejected("Only one SQL statement is allowed.")

    statement = statements[0]
    if not isinstance(statement, exp.Query):
        raise QueryRejected("Only read queries (SELECT / WITH ... SELECT) are allowed.")

    for node in statement.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise QueryRejected(
                f"Operation not allowed in a read-only query: {type(node).__name__}."
            )
        if isinstance(node, exp.Func) and _function_name(node) in _FORBIDDEN_FUNCTIONS:
            raise QueryRejected(f"Function not allowed: {_function_name(node)}.")

    if statement.args.get("locks"):
        raise QueryRejected("Locking clauses (FOR UPDATE / FOR SHARE) are not allowed.")

    visible = {t.lower() for t in visible_tables}
    allowed = {t.lower() for t in allowed_tables}
    denied = {t.lower() for t in denied_tables}
    cte_names = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}
    only_schema = (schema or "").lower()
    only_catalog = (catalog or "").lower()

    for table in statement.find_all(exp.Table):
        name = str(table.name or "").lower()
        if not name:
            continue  # table-valued function, e.g. json_each(...)
        table_schema = str(table.db or "").lower()
        table_catalog = str(table.catalog or "").lower()
        if name in cte_names and not table_schema:
            continue
        if (
            table_schema in _SYSTEM_SCHEMAS
            or name.split(".")[0] in _SYSTEM_SCHEMAS  # BigQuery INFORMATION_SCHEMA.X
            or (name not in visible and name.startswith(("sqlite_", "pg_")))
        ):
            raise QueryRejected(f"System tables are not accessible: {table.sql()}.")
        if (only_schema and table_schema and table_schema != only_schema) or (
            only_catalog and table_catalog and table_catalog != only_catalog
        ):
            where = ".".join(p for p in (catalog, schema) if p)
            raise QueryRejected(
                f"Only tables in '{where}' are accessible, not {table.sql()}."
            )
        if name in denied or (allowed and name not in allowed):
            raise QueryRejected(f"Access to table '{table.name}' is not allowed.")
        if name not in visible:
            raise QueryRejected(
                f"Unknown table '{table.name}'. Use list_tables or search_schema "
                "to find the right table name."
            )

    return statement
