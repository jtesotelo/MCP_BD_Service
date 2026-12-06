"""Create a small synthetic SQLite database for demos and tests.

All data is randomly generated (fixed seed): no real people or companies.

Usage: mcp-bd-service sample-db [path]   (default: ./database/sample.db)

It also writes an example semantic catalog next to the database.
"""

from __future__ import annotations

import argparse
import random
import shutil
import sqlite3
import sys
from datetime import date, timedelta
from importlib.resources import files
from pathlib import Path

DEFAULT_PATH = Path("database") / "sample.db"
SAMPLE_CATALOG = files("mcp_bd_service") / "sample_catalog.yaml"

FIRST = ["Ana", "Luis", "Marta", "Carlos", "Sofía", "Diego", "Lucía", "Pablo",
         "Elena", "Jorge", "Valeria", "Andrés", "Camila", "Mateo", "Paula"]
LAST = ["García", "López", "Martínez", "Rodríguez", "Pérez", "Gómez",
        "Díaz", "Torres", "Ramírez", "Flores"]
COUNTRIES = ["Colombia", "México", "España", "Chile", "Perú", "Argentina"]
CATEGORIES = {
    "Electrónica": ["Auriculares", "Teclado", "Ratón", "Monitor", "Cargador"],
    "Hogar": ["Lámpara", "Cafetera", "Tostadora", "Ventilador"],
    "Deportes": ["Balón", "Esterilla", "Mancuernas", "Bicicleta estática"],
    "Libros": ["Novela", "Cómic", "Guía de viaje", "Libro de cocina"],
}
STATUSES = ["pending", "shipped", "delivered", "cancelled"]

SCHEMA = """
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    full_name   TEXT NOT NULL,
    email       TEXT NOT NULL,
    country     TEXT NOT NULL,
    created_at  DATE NOT NULL
);
CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    category   TEXT NOT NULL,
    price      REAL NOT NULL
);
CREATE TABLE orders (
    order_id    INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    order_date  DATE NOT NULL,
    status      TEXT NOT NULL
);
CREATE TABLE order_items (
    order_id   INTEGER NOT NULL REFERENCES orders(order_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity   INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    PRIMARY KEY (order_id, product_id)
);
CREATE VIEW order_totals AS
    SELECT o.order_id, o.customer_id, o.order_date, o.status,
           ROUND(SUM(i.quantity * i.unit_price), 2) AS total
    FROM orders o JOIN order_items i ON i.order_id = o.order_id
    GROUP BY o.order_id;
"""


def create(path: Path = DEFAULT_PATH, seed: int = 42) -> Path:
    rng = random.Random(seed)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)

    customers = []
    for cid in range(1, 121):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        email = f"{first}.{last}{cid}@example.com".lower()
        created = date(2023, 1, 1) + timedelta(days=rng.randint(0, 700))
        customers.append((cid, f"{first} {last}", email,
                          rng.choice(COUNTRIES), created.isoformat()))
    conn.executemany("INSERT INTO customers VALUES (?,?,?,?,?)", customers)

    products, pid = [], 0
    for category, names in CATEGORIES.items():
        for name in names:
            for variant in ("Básico", "Pro"):
                pid += 1
                price = round(rng.uniform(5, 300) * (1.8 if variant == "Pro" else 1), 2)
                products.append((pid, f"{name} {variant}", category, price))
    conn.executemany("INSERT INTO products VALUES (?,?,?,?)", products)

    orders, items = [], []
    for oid in range(1, 801):
        customer = rng.choice(customers)
        order_date = date(2024, 1, 1) + timedelta(days=rng.randint(0, 700))
        orders.append((oid, customer[0], order_date.isoformat(),
                       rng.choices(STATUSES, weights=[1, 2, 6, 1])[0]))
        for product in rng.sample(products, rng.randint(1, 4)):
            items.append((oid, product[0], rng.randint(1, 5), product[3]))
    conn.executemany("INSERT INTO orders VALUES (?,?,?,?)", orders)
    conn.executemany("INSERT INTO order_items VALUES (?,?,?,?)", items)

    conn.commit()
    conn.close()
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="mcp-bd-service sample-db",
        description="Create a synthetic demo SQLite database and example catalog.",
    )
    parser.add_argument("path", nargs="?", default=str(DEFAULT_PATH))
    args = parser.parse_args(argv)

    db = create(Path(args.path)).resolve()
    catalog = db.with_suffix(".catalog.yaml")
    with SAMPLE_CATALOG.open("rb") as src, catalog.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    print(f"Sample database: {db}")
    print(f"Example catalog: {catalog}")
    print("Try it:")
    print(f'  DATABASE_URL="sqlite:///{db}" CATALOG_PATH="{catalog}" mcp-bd-service')


if __name__ == "__main__":
    main(sys.argv[1:])
