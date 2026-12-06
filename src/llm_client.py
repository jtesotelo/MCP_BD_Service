
import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from ollama import chat
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


PROJECT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_DIR / ".env")
MODEL = os.getenv("OLLAMA_MODEL", "gemma4:e2b")  # Configurable en .env o variable de entorno

SYSTEM_PROMPT = """
Eres un asistente de análisis de datos de operación y mantenimiento solar.
Responde siempre en español y de forma clara.
Utiliza las herramientas MCP para consultar datos reales.
Si necesitas conocer las tablas o columnas, consulta primero get_schema.
Para consultas que no cubran las herramientas especializadas, utiliza
run_readonly_sql.
Prioriza las herramientas especializadas cuando sean suficientes.
Nunca inventes resultados ni datos.
Si una consulta falla, explica brevemente el error.
No afirmes haber consultado datos si no ejecutaste una herramienta.
"""


async def main():
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.mcp_server"],
        cwd=str(PROJECT_DIR),
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Obtener automáticamente todas las herramientas MCP
            mcp_tools = await session.list_tools()
            available_names = {tool.name for tool in mcp_tools.tools}

            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description or "",
                        "parameters": tool.inputSchema,
                    },
                }
                for tool in mcp_tools.tools
            ]

            print("\nHerramientas MCP disponibles:")
            for name in sorted(available_names):
                print(f"- {name}")

            question = input(
                "\nPregunta sobre la base de datos: "
            ).strip()

            if not question:
                print("No ingresaste una pregunta.")
                return

            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": question},
            ]

            # Permitir varias llamadas consecutivas a herramientas
            for _ in range(8):
                response = chat(
                    model=MODEL,
                    messages=messages,
                    tools=tools,
                )

                assistant_message = response.message
                messages.append(assistant_message)

                if not assistant_message.tool_calls:
                    print("\nRespuesta:\n")
                    print(assistant_message.content)
                    return

                for call in assistant_message.tool_calls:
                    name = call.function.name
                    arguments = call.function.arguments or {}

                    if hasattr(arguments, "model_dump"):
                        arguments = arguments.model_dump()
                    elif not isinstance(arguments, dict):
                        arguments = dict(arguments)

                    print(f"\nConsultando herramienta MCP: {name}")

                    if name not in available_names:
                        result_data = {
                            "isError": True,
                            "content": ["Herramienta no disponible."],
                        }
                    else:
                        try:
                            tool_result = await session.call_tool(
                                name,
                                arguments=arguments,
                            )

                            result_data = {
                                "isError": tool_result.isError,
                                "content": [
                                    item.text
                                    if hasattr(item, "text")
                                    else str(item)
                                    for item in tool_result.content
                                ],
                            }

                        except Exception as exc:
                            result_data = {
                                "isError": True,
                                "content": [str(exc)],
                            }

                    messages.append({
                        "role": "tool",
                        "tool_name": name,
                        "content": json.dumps(
                            result_data,
                            ensure_ascii=False,
                            default=str,
                        ),
                    })

            print(
                "Se alcanzó el límite de llamadas a herramientas. "
                "Intenta formular una pregunta más específica."
            )


if __name__ == "__main__":
    asyncio.run(main())
