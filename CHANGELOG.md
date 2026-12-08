# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0]

### Added

- Google BigQuery support (`bigquery://PROJECT/DATASET`, extra `[bigquery]`), including tables of a Google Cloud data lake (external and BigLake tables).
- `MAX_BYTES_BILLED` (default 1 GB): every BigQuery query carries a bytes-billed cap and a job timeout, so a single query cannot run up costs.
- Free exploration on BigQuery: `sample_rows` uses the table preview API and `list_tables` reads row counts from metadata instead of scanning.
- The Docker image includes the BigQuery driver.

### Changed

- Queries may only reference the configured schema: the BigQuery dataset/project, or `DB_SCHEMA` on other databases. Previously a table in another schema with the same name as a visible table could be queried.
- Validating a query no longer opens a database connection.
- Nested values (BigQuery `STRUCT` / `ARRAY`, JSON) are converted to JSON recursively.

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

[Unreleased]: https://github.com/jtesotelo/MCP_BD_Service/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/jtesotelo/MCP_BD_Service/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/jtesotelo/MCP_BD_Service/releases/tag/v0.1.0
