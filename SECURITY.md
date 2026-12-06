# Security policy

## Supported versions

Only the latest release receives security fixes.

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's
[private vulnerability reporting](https://github.com/jtesotelo/MCP_BD_Service/security/advisories/new)
(Security → Report a vulnerability). Include:

- the version (`mcp-bd-service --version`) and database dialect,
- a minimal query or request that reproduces the problem,
- what you expected and what happened.

You should get an answer within 7 days. Once a fix is released, the advisory is published with credit, unless you prefer otherwise.

## What counts as a vulnerability

The server promises **read-only** access within the configured limits. Examples of in-scope issues:

- a query that modifies data, schema or settings, or reads files from the host;
- reading a table excluded by `ALLOWED_TABLES` / `DENIED_TABLES`, or the unmasked value of a `MASKED_COLUMNS` column;
- bypassing bearer-token authentication, the rate limit or the Host-header check;
- escaping `MAX_ROWS` or `QUERY_TIMEOUT_SECONDS` in a way that degrades the service.

Out of scope: deployments that ignore the documented safeguards (no token with `MCP_ALLOW_NO_AUTH=true`, a database user with write grants, HTTP without TLS), and the content an LLM chooses to show its user.

## Defense in depth

Query validation is one layer, not the only one. In production always connect with a database role that has `SELECT`-only grants; see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#production-checklist).
