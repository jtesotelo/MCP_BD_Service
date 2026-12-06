# MCP_BD_Service

A **generic, read-only MCP server for SQL databases**. It knows nothing about your data in advance: it discovers tables, columns and relationships at runtime, so any MCP-capable LLM client (Claude, GitHub Copilot, Cursor, local models via Ollama...) can explore the database and answer questions about it.

Works with any database SQLAlchemy supports: SQLite, PostgreSQL, MySQL/MariaDB, SQL Server, and others.

## Architecture

```text
 MCP clients: Claude Desktop · VS Code Copilot · Cursor · src/llm_client.py (Ollama)
                         │  MCP (stdio)
 ┌───────────────────────▼────────────────────────────────────┐
 │ src/server.py (FastMCP)                                     │
 │ tools: list_tables · describe_table · get_relationships     │
 │        search_schema · sample_rows · profile_column         │
 │        run_query          resource: schema://overview       │
 └──────┬──────────────────┬──────────────────┬───────────────┘
 ┌──────▼───────┐  ┌───────▼────────┐  ┌──────▼──────────────┐
 │ db/introspect│  │ db/query_guard │  │ catalog (YAML)      │
 │ tables, FKs, │  │ sqlglot: one   │  │ descriptions,       │
 │ types        │  │ SELECT only,   │  │ synonyms            │
 │              │  │ table rules    │  │                     │
 └──────┬───────┘  └───────┬────────┘  └─────────────────────┘
        └──────────┬───────┘
            ┌──────▼──────────────┐
            │ db/engine.py        │  read-only connection,
            │ db/executor.py      │  timeouts, row limit, masking
            └──────┬──────────────┘
          SQLite · PostgreSQL · MySQL · SQL Server · ...
```

The LLM follows a progressive workflow instead of receiving the whole schema at once: `list_tables` / `search_schema` → `describe_table` / `profile_column` → `run_query`.

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env              # set DATABASE_URL
python scripts/create_database.py # optional: synthetic demo database
python -m src.server              # MCP server over stdio
```

Point it at another database with `DATABASE_URL` in `.env` or `--db-url`:

```bash
python -m src.server --db-url "postgresql+psycopg://readonly:pass@localhost/mydb"
```

Install the driver for your database (e.g. `psycopg`, `pymysql`, `pyodbc`). For SQLite use an absolute path when the server is launched by an external client: `sqlite:////absolute/path/data.db`.

## Use it from an MCP client

Example for Claude Desktop (`claude_desktop_config.json`); VS Code and Cursor use the same `command` / `args` / `env` fields:

```json
{
  "mcpServers": {
    "database": {
      "command": "/path/to/python",
      "args": ["-m", "src.server"],
      "cwd": "/path/to/MCP_BD_Service",
      "env": { "DATABASE_URL": "sqlite:////path/to/data.db" }
    }
  }
}
```

### Local console client (Ollama)

```bash
python -m src.llm_client
```

A conversational chat that keeps history (`/reset` clears it, `/salir` exits). Configure `OLLAMA_MODEL` in `.env`. Check that `→ Consultando herramienta MCP: run_query` appears in the console: a model writing SQL in its answer does not mean it ran it.

Inspect the tools visually: `npx @modelcontextprotocol/inspector python -m src.server`

## Tools

| Tool | Purpose |
|---|---|
| `list_tables` | Tables and views with row counts and descriptions |
| `describe_table` | Columns, keys, foreign keys, referencing tables, sample rows |
| `get_relationships` | All foreign keys (how to join tables) |
| `search_schema` | Find tables/columns by keyword (accent-insensitive, fuzzy, uses catalog synonyms) |
| `sample_rows` | First rows of a table |
| `profile_column` | Nulls, distinct values, min/max/avg and most frequent values |
| `run_query` | One read-only SQL query, with row and time limits |

## Semantic catalog (optional, recommended)

Descriptions and synonyms help LLMs — especially small local models — map business language to tables ("pedidos" → `orders`).

```bash
python -m src.catalog init   # writes a skeleton to CATALOG_PATH (metadata/catalog.yaml)
```

Fill in the descriptions and synonyms. See `metadata/catalog.example.yaml`. Your own `metadata/catalog.yaml` is git-ignored.

## Security

Several independent layers:

1. **Read-only connection**: SQLite opened with `mode=ro` + `query_only`; PostgreSQL/MySQL sessions set to read-only.
2. **Query validation** with `sqlglot`: exactly one `SELECT`/`WITH` statement; no DML/DDL, `PRAGMA`, `ATTACH`, `SELECT INTO`, locking clauses, dangerous functions (`load_extension`, `pg_read_file`, `pg_sleep`...) or system tables; only visible tables.
3. **Limits**: `MAX_ROWS`, `QUERY_TIMEOUT_SECONDS`.
4. **Access control**: `ALLOWED_TABLES`, `DENIED_TABLES`, `MASKED_COLUMNS`.

In production, also connect with a database user that only has `SELECT` grants. Do not expose the server to a network without authentication.

## Configuration

All settings are environment variables; see [.env.example](.env.example).

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The suite builds a synthetic database and covers the query guard, every tool through an MCP client, masking, limits, timeouts and the stdio server.

## Project structure

```text
src/
├── config.py            # settings from environment / .env
├── server.py            # MCP tools, resource and prompt
├── llm_client.py        # conversational Ollama client
├── db/                  # engine, introspection, query guard, executor
├── catalog/             # semantic catalog + `python -m src.catalog init`
└── analytics/profile.py # column statistics
scripts/create_database.py  # synthetic demo database
metadata/catalog.example.yaml
tests/
```

## Roadmap

- HTTP transport (Streamable HTTP) with authentication for remote clients (ChatGPT, claude.ai)
- Packaging (`pyproject.toml`, PyPI, MCP Registry)
- Docker image and free-tier demo deployment
- CI with GitHub Actions

## License

MIT
