# Deployment

The Docker image runs the server over **Streamable HTTP** on `0.0.0.0`, refuses to start without `MCP_AUTH_TOKENS`, and serves a **synthetic demo database** unless you set `DATABASE_URL`.

> Free tiers change. Check each provider's current limits before relying on them.

## 1. Run the image locally

```bash
export MCP_AUTH_TOKENS=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
docker compose up --build
curl http://localhost:8000/health          # {"status":"ok"}
```

Or with plain Docker:

```bash
docker build -t mcp-bd-service .
docker run --rm -p 8000:8000 -e MCP_AUTH_TOKENS="$MCP_AUTH_TOKENS" mcp-bd-service
```

Chat with it from the console client:

```bash
MCP_SERVER_URL=http://localhost:8000/mcp MCP_CLIENT_TOKEN="$MCP_AUTH_TOKENS" mcp-bd-service chat
```

## 2. Prebuilt image (GitHub Container Registry)

[.github/workflows/docker.yml](../.github/workflows/docker.yml) publishes a multi-arch image (amd64/arm64) to `ghcr.io/jtesotelo/mcp-bd-service`:

| Trigger | Tags |
|---|---|
| push to `main` | `edge` |
| tag `v0.1.0` | `0.1.0`, `0.1`, `latest` |

New GHCR packages are **private**. After the first push, open the package on GitHub (Packages → mcp-bd-service → Package settings) and set visibility to **Public** so anyone can pull it.

## 3. Free demo on Render

[render.yaml](../render.yaml) is a Blueprint for a free web service:

1. Sign in at [render.com](https://render.com) with GitHub.
2. **New → Blueprint**, select this repository, and apply.
3. Render builds the Dockerfile, sets `PORT` and generates `MCP_AUTH_TOKENS`. Copy the token from the service's **Environment** tab.
4. Your endpoint is `https://<service-name>.onrender.com/mcp`.
5. Optional hardening: add `MCP_ALLOWED_HOSTS=<service-name>.onrender.com`.

Free services sleep after a period of inactivity; the first request afterwards takes longer while the container starts.

## 4. Other free-tier options

**Google Cloud Run** (generous free tier; requires a billing account):

```bash
gcloud run deploy mcp-bd-service --source . --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars MCP_AUTH_TOKENS=<token>
```

`--allow-unauthenticated` lets HTTP requests reach the container; the bearer token still protects every MCP call. For production, store the token in Secret Manager (`--set-secrets MCP_AUTH_TOKENS=mcp-token:latest`).

**Hugging Face Spaces** (Docker Space): create a Space with the Docker SDK, push this repository to it, set `app_port: 7860` in the Space's README metadata, and add the secrets `MCP_AUTH_TOKENS` and `MCP_PORT=7860` in the Space settings.

## 5. Use your own database

Any SQLAlchemy URL works; the image includes PostgreSQL and MySQL drivers. Free managed PostgreSQL: [Neon](https://neon.tech) or [Supabase](https://supabase.com).

Always connect with a **read-only role**:

```sql
CREATE ROLE mcp_readonly LOGIN PASSWORD 'change-me';
GRANT CONNECT ON DATABASE mydb TO mcp_readonly;
GRANT USAGE ON SCHEMA public TO mcp_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO mcp_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO mcp_readonly;
```

Then set (as a secret on your platform):

```text
DATABASE_URL=postgresql+psycopg://mcp_readonly:change-me@host/mydb?sslmode=require
```

Add `MASKED_COLUMNS` / `DENIED_TABLES` for personal data, and mount or bake in a catalog (`CATALOG_PATH`) for better answers.

### Google BigQuery

The image includes the BigQuery driver. Create a service account with the **BigQuery Data Viewer** and **BigQuery Job User** roles (add **Storage Object Viewer** for external/BigLake tables), download its JSON key and provide it as a **secret file**, never inside the image:

```bash
docker run --rm -p 8000:8000 \
  -e MCP_AUTH_TOKENS="$MCP_AUTH_TOKENS" \
  -e DATABASE_URL=bigquery://my-project/my_dataset \
  -e GOOGLE_APPLICATION_CREDENTIALS=/secrets/key.json \
  -e MAX_BYTES_BILLED=1000000000 \
  -v /path/to/key.json:/secrets/key.json:ro \
  ghcr.io/jtesotelo/mcp-bd-service
```

On Render, add the key as a *Secret File* and point `GOOGLE_APPLICATION_CREDENTIALS` to it. On Cloud Run, attach the service account to the service instead of using a key file.

## Production checklist

- [ ] HTTPS only (all platforms above terminate TLS for you)
- [ ] `MCP_AUTH_TOKENS`: random, at least 32 characters, one per client; rotate by adding the new one, then removing the old
- [ ] Database user with `SELECT`-only grants; never the owner account (BigQuery: Data Viewer + Job User roles only)
- [ ] BigQuery: `MAX_BYTES_BILLED` sized to your budget, and a budget alert in Google Cloud
- [ ] `MASKED_COLUMNS` / `DENIED_TABLES` for personal or sensitive data
- [ ] `MCP_ALLOWED_HOSTS` set to your public hostname
- [ ] Never deploy a real database file inside the image
- [ ] The rate limit is per instance; with several instances, add a limit at your gateway
