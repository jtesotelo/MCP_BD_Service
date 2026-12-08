# Generic read-only MCP server over Streamable HTTP.
#
#   docker build -t mcp-bd-service .
#   docker run -p 8000:8000 -e MCP_AUTH_TOKENS=<token> mcp-bd-service
#
# By default it serves a synthetic demo database. Point it at your own with
#   -e DATABASE_URL=postgresql+psycopg://readonly:pass@host:5432/db

FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip wheel --no-cache-dir --wheel-dir /wheels ".[postgres,mysql,bigquery]"

FROM python:3.12-slim
LABEL org.opencontainers.image.title="mcp-bd-service" \
      org.opencontainers.image.description="Read-only MCP server to explore and query SQL databases" \
      org.opencontainers.image.source="https://github.com/jtesotelo/MCP_BD_Service" \
      org.opencontainers.image.licenses="MIT" \
      io.modelcontextprotocol.server.name="io.github.jtesotelo/mcp-bd-service"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels "mcp-bd-service[postgres,mysql,bigquery]" \
    && rm -rf /wheels \
    && useradd --create-home --uid 10001 app

USER app
WORKDIR /home/app
RUN mcp-bd-service sample-db /home/app/data/sample.db

# PORT is honored when the platform sets it (Cloud Run, Render, Koyeb...).
ENV DATABASE_URL=sqlite:////home/app/data/sample.db \
    CATALOG_PATH=/home/app/data/sample.catalog.yaml \
    MASKED_COLUMNS=email \
    MCP_TRANSPORT=http \
    MCP_HOST=0.0.0.0 \
    MCP_TRUST_PROXY=true

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + (os.environ.get('MCP_PORT') or os.environ.get('PORT') or '8000') + '/health', timeout=3)"

CMD ["mcp-bd-service"]
