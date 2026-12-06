
import time
import sqlite3
from datetime import date
from src.database.connection import get_connection

MAX_RESULTS = 500


def query_db(sql: str, params: tuple = (), limit: int = MAX_RESULTS):
    if not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"El límite debe estar entre 1 y {MAX_RESULTS}.")

    with get_connection() as conn:
        conn.set_progress_handler(lambda: 1, 1_000_000)
        cursor = conn.execute(sql, params)
        return [dict(row) for row in cursor.fetchmany(limit)]


def validate_dates(start_date: str, end_date: str):
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except (TypeError, ValueError):
        raise ValueError("Usa fechas válidas en formato YYYY-MM-DD.")

    if start.isoformat() != start_date or end.isoformat() != end_date:
        raise ValueError("El formato debe ser YYYY-MM-DD.")

    if start > end:
        raise ValueError("La fecha inicial no puede superar la final.")

    if (end - start).days > 366:
        raise ValueError("El periodo máximo permitido es de 366 días.")

    return start_date, end_date


def list_plants():
    return query_db("""
        SELECT DISTINCT country, plant
        FROM component
        ORDER BY country, plant
    """)


def search_components(plant: str, component_type: str = ""):
    return query_db("""
        SELECT id_component, country, plant, name, type,
               functionalLocation, tag
        FROM component
        WHERE plant LIKE ?
          AND (? = '' OR type LIKE ?)
        ORDER BY name
    """, (f"%{plant}%", component_type, f"%{component_type}%"))


def search_unavailability(plant: str, start_date: str, end_date: str):
    start_date, end_date = validate_dates(start_date, end_date)

    return query_db("""
        SELECT c.plant, c.name AS component, c.type,
               u.startTimeLocal, u.endTimeLocal,
               ec.name AS cause, ec.type AS cause_type,
               u.eventDescriptionAndNotes, u.lpKpi
        FROM unavailability u
        JOIN event e
          ON e.id_unavailability = u.id_unavailability
        JOIN component c
          ON c.id_component = e.id_component
        LEFT JOIN eventcause ec
          ON ec.id_eventCause = u.id_eventCause
        WHERE c.plant LIKE ?
          AND u.startTimeLocal >= ?
          AND u.startTimeLocal < date(?, '+1 day')
        ORDER BY u.startTimeLocal DESC
    """, (f"%{plant}%", start_date, end_date))

def summarize_unavailability(
    plant: str,
    start_date: str,
    end_date: str
):
    start_date, end_date = validate_dates(start_date, end_date)

    return query_db("""
        SELECT
            c.plant,
            COUNT(DISTINCT u.id_unavailability) AS total_events,
            COUNT(DISTINCT c.id_component) AS affected_components
        FROM unavailability u
        JOIN event e
            ON e.id_unavailability = u.id_unavailability
        JOIN component c
            ON c.id_component = e.id_component
        WHERE c.plant LIKE ?
          AND u.startTimeLocal >= ?
          AND u.startTimeLocal < date(?, '+1 day')
        GROUP BY c.plant
        ORDER BY total_events DESC
    """, (f"%{plant}%", start_date, end_date))

def summarize_unavailability_causes(
    plant: str,
    start_date: str,
    end_date: str
):
    start_date, end_date = validate_dates(start_date, end_date)

    return query_db("""
        SELECT
            c.plant,
            COALESCE(ec.name, 'Sin causa registrada') AS cause,
            COUNT(DISTINCT u.id_unavailability) AS total_events,
            COUNT(DISTINCT c.id_component) AS affected_components
        FROM unavailability u
        JOIN event e
            ON e.id_unavailability = u.id_unavailability
        JOIN component c
            ON c.id_component = e.id_component
        LEFT JOIN eventcause ec
            ON ec.id_eventCause = u.id_eventCause
        WHERE c.plant LIKE ?
          AND u.startTimeLocal >= ?
          AND u.startTimeLocal < date(?, '+1 day')
        GROUP BY c.plant, ec.name
        ORDER BY total_events DESC
    """, (f"%{plant}%", start_date, end_date))

def summarize_unavailability_duration(
    plant: str,
    start_date: str,
    end_date: str
):
    start_date, end_date = validate_dates(start_date, end_date)

    return query_db("""
        SELECT
            c.plant,
            COUNT(DISTINCT u.id_unavailability) AS total_events,

            COUNT(DISTINCT CASE
                WHEN u.endTimeLocal IS NOT NULL
                THEN u.id_unavailability
            END) AS closed_events,

            COUNT(DISTINCT CASE
                WHEN u.endTimeLocal IS NULL
                THEN u.id_unavailability
            END) AS open_events,

            COUNT(DISTINCT CASE
                WHEN u.endTimeLocal < u.startTimeLocal
                THEN u.id_unavailability
            END) AS invalid_duration_events,

            ROUND(AVG(
                CASE
                    WHEN u.endTimeLocal >= u.startTimeLocal
                    THEN (
                        julianday(u.endTimeLocal)
                        - julianday(u.startTimeLocal)
                    ) * 24
                END
            ), 2) AS avg_valid_duration_hours,

            ROUND(SUM(
                CASE
                    WHEN u.endTimeLocal >= u.startTimeLocal
                    THEN (
                        julianday(u.endTimeLocal)
                        - julianday(u.startTimeLocal)
                    ) * 24
                    ELSE 0
                END
            ), 2) AS total_valid_duration_hours

        FROM unavailability u
        JOIN event e
            ON e.id_unavailability = u.id_unavailability
        JOIN component c
            ON c.id_component = e.id_component
        WHERE c.plant LIKE ?
          AND u.startTimeLocal >= ?
          AND u.startTimeLocal < date(?, '+1 day')
        GROUP BY c.plant
    """, (f"%{plant}%", start_date, end_date))

#-------------To others functions-------------

MAX_SQL_ROWS = 200
SQL_TIMEOUT_SECONDS = 5

def get_database_schema():
    """Devuelve tablas y columnas disponibles para consultas."""
    conn = get_connection()
    try:
        tables = conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()

        schema = {}

        for row in tables:
            table = row["name"]

            # El nombre procede del catálogo SQLite, no del usuario.
            columns = conn.execute(
                f'PRAGMA table_info("{table}")'
            ).fetchall()

            schema[table] = [
                {
                    "name": col["name"],
                    "type": col["type"],
                    "primary_key": bool(col["pk"]),
                }
                for col in columns
            ]

        return schema
    finally:
        conn.close()


def execute_readonly_query(sql: str):
    """Ejecuta una única consulta SQL de lectura con límites."""
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("Debes proporcionar una consulta SQL.")

    sql = sql.strip()

    # Aceptar SELECT o WITH ... SELECT.
    first_word = sql.split(None, 1)[0].upper()
    if first_word not in {"SELECT", "WITH"}:
        raise ValueError("Solo se permiten consultas SELECT.")

    # Se permite un punto y coma únicamente al final.
    normalized = sql.rstrip()
    if ";" in normalized.rstrip(";"):
        raise ValueError("Solo se permite una sentencia SQL.")

    sql = normalized.rstrip(";").strip()
    if not sql:
        raise ValueError("Consulta SQL vacía.")

    conn = get_connection()
    deadline = time.monotonic() + SQL_TIMEOUT_SECONDS

    def authorize(action, arg1, arg2, database, trigger):
        # Solo permitir operaciones de lectura y funciones de consulta.
        allowed = {
            sqlite3.SQLITE_SELECT,
            sqlite3.SQLITE_READ,
            sqlite3.SQLITE_FUNCTION,
            getattr(sqlite3, "SQLITE_RECURSIVE", -1),
        }

        if action not in allowed:
            return sqlite3.SQLITE_DENY

        # No permitir acceso directo a tablas internas SQLite.
        if action == sqlite3.SQLITE_READ and arg1:
            if arg1.lower().startswith("sqlite_"):
                return sqlite3.SQLITE_DENY

        # Bloquear funciones peligrosas si el motor las ofrece.
        if action == sqlite3.SQLITE_FUNCTION:
            function_name = (arg2 or "").lower()
            if function_name in {"load_extension"}:
                return sqlite3.SQLITE_DENY

        return sqlite3.SQLITE_OK

    try:
        conn.execute("PRAGMA query_only = ON")
        conn.set_authorizer(authorize)

        # Interrumpir consultas que excedan el tiempo permitido.
        conn.set_progress_handler(
            lambda: 1 if time.monotonic() > deadline else 0,
            1000,
        )

        cursor = conn.execute(sql)
        if cursor.description is None:
            raise ValueError("La consulta no devuelve una tabla de resultados.")

        columns = [item[0] for item in cursor.description]
        rows = cursor.fetchmany(MAX_SQL_ROWS + 1)
        truncated = len(rows) > MAX_SQL_ROWS
        rows = rows[:MAX_SQL_ROWS]

        return {
            "columns": columns,
            "rows": [dict(row) for row in rows],
            "row_count": len(rows),
            "truncated": truncated,
            "max_rows": MAX_SQL_ROWS,
        }

    except sqlite3.Error as exc:
        raise ValueError(f"Consulta rechazada o fallida: {exc}") from exc
    finally:
        conn.close()


