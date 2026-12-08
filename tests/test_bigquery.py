"""BigQuery support, tested without network access or Google credentials."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy_bigquery")
from google.cloud.bigquery.table import Row  # noqa: E402

from mcp_bd_service import config  # noqa: E402
from mcp_bd_service.db import bigquery, executor  # noqa: E402
from mcp_bd_service.db.engine import (  # noqa: E402
    QueryTimeout,
    QueryTooExpensive,
    _limit_error,
    get_engine,
    query_scope,
)
from mcp_bd_service.db.introspect import TableInfo  # noqa: E402
from mcp_bd_service.db.query_guard import QueryRejected, validate_query  # noqa: E402

VISIBLE = {"orders", "customers"}


@pytest.fixture
def bq_env(monkeypatch):
    def set_env(url="bigquery://my-proj/shop", **extra):
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.setenv("DB_SCHEMA", "")
        monkeypatch.setenv("ALLOWED_TABLES", "")
        monkeypatch.setenv("DENIED_TABLES", "")
        for key, value in extra.items():
            monkeypatch.setenv(key, value)
        config.reset()
    yield set_env
    config.reset()


def check(sql):
    return validate_query(sql, dialect="bigquery", visible_tables=VISIBLE,
                          schema="shop", catalog="my-proj")


# --- Query guard with BigQuery names ---------------------------------------------

@pytest.mark.parametrize("sql", [
    "SELECT * FROM orders",
    "SELECT * FROM shop.orders",
    "SELECT * FROM `shop`.orders",
    "SELECT * FROM `my-proj.shop.orders`",
    "SELECT status, COUNT(*) FROM `my-proj`.shop.orders GROUP BY status",
    "SELECT o.id FROM orders o JOIN shop.customers c ON c.id = o.customer_id",
])
def test_accepts_tables_of_the_configured_dataset(sql):
    check(sql)


@pytest.mark.parametrize("sql, message", [
    ("SELECT * FROM other.orders", "Only tables in 'my-proj.shop'"),
    ("SELECT * FROM `bigquery-public-data.usa_names.usa_1910_2013`", "Only tables"),
    ("SELECT * FROM `other-proj.shop.orders`", "Only tables"),
    ("SELECT * FROM shop.INFORMATION_SCHEMA.TABLES", "System tables"),
    ("SELECT * FROM `shop.INFORMATION_SCHEMA.COLUMNS`", "System tables"),
    ("SELECT * FROM `region-us`.INFORMATION_SCHEMA.JOBS", "System tables"),
    ("DELETE FROM orders WHERE TRUE", "read queries"),
    ("SELECT * FROM shop.secrets", "Unknown table"),
])
def test_rejects_other_datasets_and_system_tables(sql, message):
    with pytest.raises(QueryRejected, match=message):
        check(sql)


# --- Configuration and engine ----------------------------------------------------------

def test_scope_comes_from_the_url(bq_env):
    bq_env()
    assert query_scope() == ("my-proj", "shop")
    bq_env(DB_SCHEMA="analytics")
    assert query_scope() == ("my-proj", "analytics")


def test_scope_for_other_databases_is_db_schema(bq_env):
    bq_env(url="postgresql+psycopg://u:p@localhost/db", DB_SCHEMA="public")
    assert query_scope() == (None, "public")


def test_url_without_dataset_is_rejected(bq_env):
    bq_env(url="bigquery://my-proj")
    with pytest.raises(ValueError, match="bigquery://PROJECT/DATASET"):
        get_engine()


def test_job_config_caps_bytes_and_time(bq_env):
    bq_env(MAX_BYTES_BILLED="123456", QUERY_TIMEOUT_SECONDS="7")
    job = bigquery.job_config(config.get_settings())
    assert job.maximum_bytes_billed == 123456
    assert int(job.job_timeout_ms) == 7000


def test_default_cost_cap_is_one_gigabyte(bq_env):
    bq_env()
    assert config.get_settings().max_bytes_billed == 1_000_000_000


@pytest.mark.parametrize("error, expected", [
    ("400 Query exceeded limit for bytes billed: 1000000. 20971520 or higher required.",
     QueryTooExpensive),
    ("bytesBilledLimitExceeded", QueryTooExpensive),
    ("Job execution was cancelled: Job timed out after 7 sec", QueryTimeout),
    ("Syntax error: Unexpected keyword", type(None)),
])
def test_bigquery_errors_become_clear_messages(bq_env, error, expected):
    bq_env()
    assert isinstance(_limit_error(Exception(error), 7), expected)


def test_rejected_before_reaching_bigquery(bq_env, monkeypatch):
    """The guard runs first, so no Google client or credentials are needed."""
    bq_env()
    monkeypatch.setattr(executor, "get_schema", lambda: {"orders": None})
    with pytest.raises(QueryRejected, match="Only tables in 'my-proj.shop'"):
        executor.run_query("SELECT * FROM other.orders")


# --- Free previews and metadata row counts ---------------------------------------

class FakeRows(list):
    schema = [SimpleNamespace(name="id"), SimpleNamespace(name="email"),
              SimpleNamespace(name="tags")]


class FakeClient:
    def __init__(self, table_type="TABLE", num_rows=1500):
        self.table = SimpleNamespace(table_type=table_type, num_rows=num_rows)
        self.requested = []

    def get_table(self, table_id, timeout=None):
        self.requested.append(table_id)
        return self.table

    def list_rows(self, table, max_results, timeout=None):
        fields = {"id": 0, "email": 1, "tags": 2}
        rows = [Row((i, f"user{i}@example.com", ["a", "b"]), fields) for i in range(10)]
        return FakeRows(rows[:max_results])


def fake_conn(client):
    return SimpleNamespace(
        dialect=SimpleNamespace(name="bigquery", project_id="my-proj", dataset_id="shop"),
        connection=SimpleNamespace(driver_connection=SimpleNamespace(_client=client)),
    )


def test_row_count_uses_table_metadata(bq_env):
    bq_env()
    client = FakeClient(num_rows=1500)
    assert bigquery.metadata_row_count(fake_conn(client), "orders") == 1500
    assert client.requested == ["my-proj.shop.orders"]


@pytest.mark.parametrize("table_type", ["VIEW", "EXTERNAL", "MATERIALIZED_VIEW"])
def test_views_and_lake_tables_are_not_counted(bq_env, table_type):
    bq_env()
    conn = fake_conn(FakeClient(table_type=table_type))
    assert bigquery.metadata_row_count(conn, "orders") is None
    assert bigquery.preview_rows(conn, "orders", 3) is None


def test_sample_rows_use_free_preview_with_masking(bq_env, monkeypatch):
    bq_env(MASKED_COLUMNS="email")
    conn = fake_conn(FakeClient())

    @contextmanager
    def fake_limited_connection():
        yield conn

    monkeypatch.setattr(executor, "limited_connection", fake_limited_connection)
    rows = executor.sample_rows(TableInfo("customers", "table"), 3)
    assert rows == [{"id": i, "email": "***", "tags": ["a", "b"]} for i in range(3)]


def test_every_query_carries_the_limits(bq_env, monkeypatch):
    """Through the real sqlalchemy-bigquery driver, with a mocked Google client."""
    from unittest import mock

    from sqlalchemy import create_engine

    from mcp_bd_service.db import engine as engine_module

    bq_env(MAX_BYTES_BILLED="5000", QUERY_TIMEOUT_SECONDS="3")
    client = mock.MagicMock(project="my-proj")
    client.query_and_wait.side_effect = RuntimeError("stop after the call")
    engine = create_engine("bigquery://my-proj/shop?user_supplied_client=True",
                           connect_args={"client": client})
    monkeypatch.setattr(engine_module, "get_engine", lambda: engine)

    with pytest.raises(Exception, match="stop after the call"):
        with engine_module.limited_connection() as conn:
            conn.exec_driver_sql("SELECT COUNT(*) FROM orders")

    job = client.query_and_wait.call_args.kwargs["job_config"]
    assert job.maximum_bytes_billed == 5000
    assert int(job.job_timeout_ms) == 3000
