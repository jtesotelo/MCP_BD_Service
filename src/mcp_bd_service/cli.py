"""Command line entry point: `mcp-bd-service`.

    mcp-bd-service [--db-url URL] [--transport stdio|http] ...   run the MCP server
    mcp-bd-service catalog init [--force]                         catalog skeleton
    mcp-bd-service sample-db [path]                               demo database
    mcp-bd-service chat                                           Ollama console chat
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else list(argv)
    command = argv[0] if argv else ""

    if command == "catalog":
        from mcp_bd_service.catalog.__main__ import main as catalog_main
        catalog_main(argv[1:])
    elif command == "sample-db":
        from mcp_bd_service.sample_data import main as sample_main
        sample_main(argv[1:])
    elif command == "chat":
        try:
            from mcp_bd_service.llm_client import run
        except ImportError as exc:
            raise SystemExit(
                f"The chat client needs extra packages ({exc.name}). "
                "Install them with: pip install 'mcp-bd-service[chat]'"
            ) from None
        run()
    else:
        from mcp_bd_service.server import main as server_main
        server_main(argv)


if __name__ == "__main__":
    main()
