# Contributing

Thanks for helping! Bug reports, docs fixes and pull requests are welcome.

## Set up

```bash
git clone https://github.com/jtesotelo/MCP_BD_Service.git
cd MCP_BD_Service
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

The tests create their own synthetic SQLite database; no external services are needed. To try the server by hand:

```bash
mcp-bd-service sample-db
npx @modelcontextprotocol/inspector mcp-bd-service
```

## Pull requests

- Branch from `main` and keep each PR focused on one change.
- Add or update tests: every tool is tested through a real MCP client in `tests/test_tools.py`, and the query guard in `tests/test_query_guard.py`.
- Changes to the query guard, the read-only connection or HTTP auth need a test that shows the attack is blocked.
- Keep the server **generic**: no code, names or data specific to one database.
- Never commit real databases, `.env` files or credentials.
- Update the README or `docs/` when behavior or configuration changes, and add a line to `CHANGELOG.md` under *Unreleased*.

CI runs `pytest` on Python 3.10–3.13 and checks that versions match.

## Adding a database dialect

Most dialects work out of the box through SQLAlchemy. For a new one, check in `src/mcp_bd_service/db/engine.py`:

1. the sqlglot dialect name in `SQLGLOT_DIALECTS`;
2. how to make the session read-only and apply a statement timeout;
3. its system schemas in `db/query_guard.py`.

## Releasing (maintainers)

Bump `__version__` in `src/mcp_bd_service/__init__.py` and both versions in `server.json`, move *Unreleased* entries in `CHANGELOG.md` under the new version, merge to `main`, then push a tag `vX.Y.Z`.

## Security issues

Do not open public issues for vulnerabilities; see [SECURITY.md](SECURITY.md).
