"""CLI: mcp-bd-service catalog init [--force]

Writes a catalog skeleton (tables and columns of DATABASE_URL) to
CATALOG_PATH so you can add descriptions and synonyms.
"""

import argparse

from mcp_bd_service import config
from mcp_bd_service.catalog.catalog import write_skeleton
from mcp_bd_service.db.introspect import get_schema


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="mcp-bd-service catalog")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Generate a catalog skeleton from the database.")
    init.add_argument("--force", action="store_true",
                      help="Overwrite, keeping existing descriptions.")
    args = parser.parse_args(argv)

    if args.command == "init":
        path = config.get_settings().catalog_path
        write_skeleton(path, get_schema(), force=args.force)
        print(f"Catalog written to {path}")


if __name__ == "__main__":
    main()
