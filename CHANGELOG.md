# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0]

First public release.

### Added

- Generic read-only MCP server for any SQLAlchemy database (SQLite, PostgreSQL, MySQL/MariaDB, SQL Server).
- Tools: `list_tables`, `describe_table`, `get_relationships`, `search_schema`, `sample_rows`, `profile_column`, `run_query`; resource `schema://overview`; prompt `explore_database`.
- Query guard with sqlglot, read-only connections, row and time limits, table allow/deny lists and column masking.
- Optional YAML semantic catalog with descriptions and synonyms; `catalog init`.
- stdio and Streamable HTTP transports; bearer tokens, rate limiting, CORS and DNS-rebinding protection.
- `mcp-bd-service` CLI with `sample-db` and an Ollama-based `chat` client.
- PyPI package, MCP Registry metadata, multi-arch Docker image on GHCR and a Render blueprint.

[Unreleased]: https://github.com/jtesotelo/MCP_BD_Service/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/jtesotelo/MCP_BD_Service/releases/tag/v0.1.0
