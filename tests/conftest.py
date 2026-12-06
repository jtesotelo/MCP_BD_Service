import json
from pathlib import Path

import pytest

from mcp_bd_service import config
from mcp_bd_service.sample_data import SAMPLE_CATALOG, create

PROJECT_DIR = Path(__file__).resolve().parents[1]
EXAMPLE_CATALOG = Path(str(SAMPLE_CATALOG))


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="session")
def sample_db(tmp_path_factory) -> Path:
    """Synthetic database, created fresh for the test session."""
    return create(tmp_path_factory.mktemp("db") / "sample.db")


def env_for(db: Path) -> dict[str, str]:
    return {
        "DATABASE_URL": f"sqlite:///{db}",
        "CATALOG_PATH": str(EXAMPLE_CATALOG),
        "MASKED_COLUMNS": "email",
        "ALLOWED_TABLES": "",
        "DENIED_TABLES": "",
        "DB_SCHEMA": "",
        "MAX_ROWS": "200",
        "QUERY_TIMEOUT_SECONDS": "10",
        "FASTMCP_LOG_LEVEL": "WARNING",
        "MCP_TRANSPORT": "stdio",
        "MCP_AUTH_TOKENS": "",
    }


@pytest.fixture
def configured(sample_db, monkeypatch):
    for key, value in env_for(sample_db).items():
        monkeypatch.setenv(key, value)
    config.reset()
    yield sample_db
    config.reset()


class ToolCallError(Exception):
    pass


def parse_result(result):
    """Turn a CallToolResult into a Python object, raising on tool errors."""
    text = "\n".join(
        item.text for item in result.content if getattr(item, "type", "") == "text"
    )
    if result.isError:
        raise ToolCallError(text)
    data = result.structuredContent
    if isinstance(data, dict) and set(data) == {"result"}:
        data = data["result"]
    return data if data is not None else json.loads(text)
