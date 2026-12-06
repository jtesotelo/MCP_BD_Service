"""Prueba manual de las herramientas MCP contra la base de datos local.

No contiene datos reales: la planta se obtiene de get_plants en tiempo
de ejecución. Puedes fijar otra con la variable de entorno TEST_PLANT
y el periodo con TEST_START_DATE / TEST_END_DATE.

Uso: python tests/test_mcp_client.py
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_DIR = Path(__file__).resolve().parents[1]
START_DATE = os.getenv("TEST_START_DATE", "2026-01-01")
END_DATE = os.getenv("TEST_END_DATE", "2026-10-01")


def print_result(result):
    if result.isError:
        print("ERROR:", end=" ")
    for item in result.content:
        if getattr(item, "type", None) == "text":
            print(item.text)


async def call(session, name, arguments=None):
    print(f"\nPRUEBA: {name} {arguments or ''}")
    result = await session.call_tool(name, arguments or {})
    print_result(result)
    return result


async def main():
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.mcp_server"],
        cwd=str(PROJECT_DIR),
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("\nHERRAMIENTAS DISPONIBLES:")
            for tool in tools.tools:
                print(f"- {tool.name}: {tool.description}")

            plants = await call(session, "get_plants")
            plant = os.getenv("TEST_PLANT")
            if not plant:
                first = next(
                    item.text for item in plants.content
                    if getattr(item, "type", None) == "text"
                )
                plant = json.loads(first)["plant"]

            period = {
                "plant": plant,
                "start_date": START_DATE,
                "end_date": END_DATE,
            }

            await call(session, "get_components", {"plant": plant})
            await call(session, "get_unavailability", period)
            await call(session, "get_unavailability_summary", period)
            await call(session, "get_unavailability_causes", period)
            await call(session, "get_unavailability_duration", period)
            await call(session, "get_schema")
            await call(session, "run_readonly_sql", {
                "sql": """
                    SELECT plant, COUNT(*) AS total_componentes
                    FROM component
                    GROUP BY plant
                    ORDER BY total_componentes DESC
                    LIMIT 10
                """
            })

            # La herramienta SQL debe rechazar varias sentencias.
            result = await call(session, "run_readonly_sql", {
                "sql": "SELECT 1; SELECT 2"
            })
            assert result.isError, "run_readonly_sql aceptó varias sentencias"
            print("\nOK: sentencias múltiples rechazadas correctamente.")


if __name__ == "__main__":
    asyncio.run(main())
