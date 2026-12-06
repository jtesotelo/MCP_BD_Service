import os

from mcp.server.fastmcp import FastMCP
from src.database.repository import (
    list_plants,
    search_components,
    search_unavailability,
    summarize_unavailability,
    summarize_unavailability_causes,
    summarize_unavailability_duration,
    get_database_schema,
    execute_readonly_query,
)

mcp = FastMCP(
    "MCP_BD_Service",
    log_level=os.getenv("FASTMCP_LOG_LEVEL", "INFO"),
)

@mcp.tool()
def get_plants():
    """Lista las plantas disponibles."""
    return list_plants()

@mcp.tool()
def get_components(plant: str, component_type: str = ""):
    """Busca componentes de una planta y tipo opcional."""
    if not plant.strip():
        raise ValueError("Debes indicar una planta.")
    return search_components(plant.strip(), component_type.strip())

@mcp.tool()
def get_unavailability(
    plant: str, start_date: str, end_date: str
):
    """Consulta indisponibilidades por planta y fechas YYYY-MM-DD."""
    if not plant.strip():
        raise ValueError("Debes indicar una planta.")
    return search_unavailability(plant.strip(), start_date, end_date)

@mcp.tool()
def get_unavailability_summary(
    plant: str,
    start_date: str,
    end_date: str
):
    """Resume las indisponibilidades por planta y periodo."""
    if not plant.strip():
        raise ValueError("Debes indicar una planta.")

    return summarize_unavailability(
        plant.strip(), start_date, end_date
    )

@mcp.tool()
def get_unavailability_causes(
    plant: str,
    start_date: str,
    end_date: str
):
    """Resume las principales causas de indisponibilidad."""
    if not plant.strip():
        raise ValueError("Debes indicar una planta.")

    return summarize_unavailability_causes(
        plant.strip(), start_date, end_date
    )
    
@mcp.tool()
def get_unavailability_duration(
    plant: str,
    start_date: str,
    end_date: str
):
    """Calcula la duración de indisponibilidades cerradas y abiertas."""
    if not plant.strip():
        raise ValueError("Debes indicar una planta.")

    return summarize_unavailability_duration(
        plant.strip(), start_date, end_date
    )

@mcp.tool()
def get_schema() -> dict:
    """Obtiene las tablas, columnas y tipos de datos de la base."""
    return get_database_schema()


@mcp.tool()
def run_readonly_sql(sql: str) -> dict:
    """Ejecuta una consulta SQL de lectura, con límites de tiempo y filas."""
    return execute_readonly_query(sql)

if __name__ == "__main__":
    mcp.run()

