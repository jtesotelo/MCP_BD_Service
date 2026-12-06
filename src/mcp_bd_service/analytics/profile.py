"""Column statistics that help an LLM understand the data before querying."""

from __future__ import annotations

import decimal
from typing import Any

from sqlalchemy import distinct, func, select

from mcp_bd_service.db.engine import limited_connection
from mcp_bd_service.db.executor import is_masked, jsonable
from mcp_bd_service.db.introspect import resolve_table, sa_table

_NUMERIC = (int, float, decimal.Decimal)


def profile_column(table: str, column: str, top: int = 10) -> dict[str, Any]:
    info = resolve_table(table)
    col_info = info.column(column)
    col = sa_table(info).c[col_info.name]
    numeric = (
        col_info.python_type is not None
        and issubclass(col_info.python_type, _NUMERIC)
        and col_info.python_type is not bool
    )
    masked = is_masked(col_info.name, info.name)
    top = max(1, min(int(top), 50))

    fields = [
        func.count().label("total_rows"),
        func.count(col).label("non_null"),
        func.count(distinct(col)).label("distinct_values"),
    ]
    if not masked:
        fields += [func.min(col).label("min"), func.max(col).label("max")]
        if numeric:
            fields.append(func.avg(col).label("avg"))

    with limited_connection() as conn:
        stats = dict(conn.execute(select(*fields)).mappings().one())
        top_values = []
        if not masked:
            counted = func.count().label("count")
            top_values = [
                {"value": jsonable(row.value), "count": row.count}
                for row in conn.execute(
                    select(col.label("value"), counted)
                    .group_by(col)
                    .order_by(counted.desc())
                    .limit(top)
                )
            ]

    result: dict[str, Any] = {
        "table": info.name,
        "column": col_info.name,
        "type": col_info.type,
        **{k: jsonable(v) for k, v in stats.items()},
        "null_values": stats["total_rows"] - stats["non_null"],
    }
    if "avg" in result and isinstance(result["avg"], float):
        result["avg"] = round(result["avg"], 4)
    if masked:
        result["note"] = "Column is masked: values are not shown."
    else:
        result["top_values"] = top_values
    return result
