"""Optional semantic layer: human descriptions and synonyms for the schema.

The catalog is a YAML file (CATALOG_PATH, default metadata/catalog.yaml):

    database: Short description of what the database contains.
    tables:
      orders:
        description: One row per customer order.
        synonyms: [pedidos, ventas]
        columns:
          status: "Order status: pending, shipped, cancelled."

Generate a skeleton with:  mcp-bd-service catalog init
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from mcp_bd_service import config


@lru_cache
def load_catalog() -> dict[str, Any]:
    path = config.get_settings().catalog_path
    if not path.is_file():
        return {"database": "", "tables": {}}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    tables = {
        str(name).lower(): (doc or {})
        for name, doc in (data.get("tables") or {}).items()
    }
    return {"database": data.get("database") or "", "tables": tables}


def database_description() -> str:
    return str(load_catalog()["database"] or "")


def table_doc(table: str) -> dict[str, Any]:
    doc = load_catalog()["tables"].get(table.lower(), {})
    columns = {
        str(k).lower(): str(v or "") for k, v in (doc.get("columns") or {}).items()
    }
    return {
        "description": str(doc.get("description") or ""),
        "synonyms": [str(s) for s in (doc.get("synonyms") or [])],
        "columns": columns,
    }


def column_description(table: str, column: str) -> str:
    return table_doc(table)["columns"].get(column.lower(), "")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text).lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", normalize(text)) if w]


def _matches(token: str, text: str) -> bool:
    """Accent-insensitive match that tolerates simple plurals/inflections."""
    if not text:
        return False
    if token in normalize(text):
        return True
    words = [w for w in _words(text) if len(w) >= 4]
    if any(w in token for w in words):
        return True
    # Fuzzy match catches cognates across languages (categoria ~ category).
    return len(token) >= 5 and any(
        difflib.SequenceMatcher(None, token, w).ratio() >= 0.8 for w in words
    )


def search(keyword: str, schema: dict) -> dict[str, list[dict[str, Any]]]:
    tokens = [w for w in _words(keyword) if len(w) >= 3] or _words(keyword)
    if not tokens:
        raise ValueError("Provide a keyword to search.")

    tables, columns = [], []
    for name, info in schema.items():
        doc = table_doc(name)
        fields = {
            "name": name,
            "description": doc["description"],
            "synonyms": " ".join(doc["synonyms"]),
        }
        hits = sorted({f for f, text in fields.items()
                       for t in tokens if _matches(t, text)})
        if hits:
            tables.append({
                "table": name,
                "matched_on": hits,
                "description": doc["description"],
            })
        for col in info.columns:
            desc = doc["columns"].get(col.name.lower(), "")
            col_hits = sorted({f for f, text in
                               {"name": col.name, "description": desc}.items()
                               for t in tokens if _matches(t, text)})
            if col_hits:
                columns.append({
                    "table": name,
                    "column": col.name,
                    "type": col.type,
                    "matched_on": col_hits,
                    "description": desc,
                })
    return {"tables": tables, "columns": columns}


def build_skeleton(schema: dict) -> dict[str, Any]:
    existing = load_catalog()
    out: dict[str, Any] = {
        "database": existing["database"] or "TODO: describe what this database contains.",
        "tables": {},
    }
    for name, info in schema.items():
        doc = table_doc(name)
        out["tables"][name] = {
            "description": doc["description"],
            "synonyms": doc["synonyms"],
            "columns": {
                c.name: doc["columns"].get(c.name.lower(), "") for c in info.columns
            },
        }
    return out


def write_skeleton(path: Path, schema: dict, force: bool = False) -> Path:
    if path.exists() and not force:
        raise FileExistsError(f"{path} already exists. Use --force to merge and overwrite.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(build_skeleton(schema), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return path


config.on_reset(load_catalog.cache_clear)
