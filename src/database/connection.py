
import sqlite3
from pathlib import Path

DB_PATH = (
    Path(__file__).resolve().parents[2]
    / "database"
    / "HV_database.db"
)


def get_connection():
    """Abre una conexión SQLite de solo lectura."""
    if not DB_PATH.is_file():
        raise FileNotFoundError(f"No se encontró la base de datos: {DB_PATH}")

    uri = DB_PATH.as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn
