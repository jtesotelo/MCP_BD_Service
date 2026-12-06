import pytest

from mcp_bd_service.db.query_guard import QueryRejected, validate_query

VISIBLE = {"customers", "orders", "products", "order_items"}


def check(sql, dialect="sqlite", **kwargs):
    return validate_query(sql, dialect=dialect, visible_tables=VISIBLE, **kwargs)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM customers",
    "select count(*) from orders;",
    "SELECT * FROM Customers",
    "WITH t AS (SELECT * FROM orders) SELECT * FROM t",
    "SELECT 1 UNION SELECT 2",
    "-- comment\nSELECT name FROM products",
    "SELECT value FROM json_each('[1, 2]')",
    "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 5) "
    "SELECT * FROM c",
    "SELECT o.order_id FROM orders o JOIN customers c ON c.customer_id = o.customer_id",
])
def test_accepts_read_queries(sql):
    check(sql)


@pytest.mark.parametrize("sql, message", [
    ("", "Provide"),
    ("INSERT INTO customers VALUES (1)", "read queries"),
    ("UPDATE customers SET email = 'x'", "read queries"),
    ("DELETE FROM orders", "read queries"),
    ("DROP TABLE orders", "read queries"),
    ("CREATE TABLE x (a int)", "read queries"),
    ("REPLACE INTO orders VALUES (1)", "read queries"),
    ("ATTACH DATABASE 'other.db' AS other", "read queries"),
    ("PRAGMA query_only = OFF", "read queries"),
    ("VACUUM", "read queries"),
    ("SELECT 1; SELECT 2", "one SQL statement"),
    ("SELECT * FROM orders; DROP TABLE orders", "one SQL statement"),
    ("SELECT * INTO copy FROM customers", "not allowed"),
    ("SELECT load_extension('evil')", "Function not allowed"),
    ("SELECT * FROM sqlite_master", "System tables"),
    ("SELECT * FROM invoices", "Unknown table"),
])
def test_rejects_unsafe_or_invalid(sql, message):
    with pytest.raises(QueryRejected, match=message):
        check(sql)


@pytest.mark.parametrize("sql, message", [
    ("SELECT pg_sleep(10)", "Function not allowed"),
    ("SELECT * FROM pg_catalog.pg_tables", "System tables"),
    ("SELECT * FROM information_schema.tables", "System tables"),
    ("SELECT * FROM orders FOR UPDATE", "Locking"),
    ("SELECT pg_read_file('/etc/passwd')", "Function not allowed"),
])
def test_rejects_postgres_specific(sql, message):
    with pytest.raises(QueryRejected, match=message):
        check(sql, dialect="postgres")


def test_denied_and_allowed_tables():
    with pytest.raises(QueryRejected, match="not allowed"):
        check("SELECT * FROM customers", denied_tables={"customers"})
    with pytest.raises(QueryRejected, match="not allowed"):
        check("SELECT * FROM customers", allowed_tables={"orders"})
    check("SELECT * FROM orders", allowed_tables={"orders"})
