"""Conversational console client: Ollama + the generic MCP server.

Mantiene el historial entre preguntas para permitir conversaciones de
seguimiento ("¿y en 2025?", "ordénalo por duración", ...).

Comandos: /reset borra el historial, /salir (o Ctrl+C) termina.
"""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from dotenv import load_dotenv
from ollama import chat
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


PROJECT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_DIR / ".env")

MODEL = os.getenv("OLLAMA_MODEL", "gemma4:e2b")
# Ventana de contexto del modelo (Ollama usa un valor pequeño por defecto).
NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
# Número de preguntas anteriores que se conservan en el historial.
MAX_HISTORY_TURNS = int(os.getenv("MAX_HISTORY_TURNS", "6"))
# Tamaño máximo de cada resultado de herramienta enviado al modelo.
MAX_TOOL_CHARS = int(os.getenv("MAX_TOOL_CHARS", "6000"))
# Llamadas a herramientas permitidas por pregunta.
MAX_TOOL_ROUNDS = 8

EXIT_COMMANDS = {"/salir", "salir", "/exit", "exit", "/quit", "quit"}

SYSTEM_PROMPT = """
You are a data analysis assistant connected to a SQL database through MCP
tools. You do not know the database content in advance: discover it.
Always answer in the same language the user writes in, clearly and briefly.
Workflow: list_tables or search_schema -> describe_table -> run_query.
Use profile_column to learn the real values of a column before filtering.
For counts, sums, averages or rankings, use run_query with COUNT, SUM, AVG
or GROUP BY; never count the items of a list by hand.
Only use table and column names returned by the tools.
Never invent data. If a tool fails, read the error, fix the query and retry.
If a result says it is truncated, it is not the complete set.
Do not claim you queried data unless you actually called a tool.
This is an ongoing conversation: use earlier questions as context for
follow-up questions.
"""


def to_ollama_tools(mcp_tools):
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema,
            },
        }
        for tool in mcp_tools
    ]


def normalize_arguments(arguments):
    arguments = arguments or {}
    if hasattr(arguments, "model_dump"):
        return arguments.model_dump()
    if not isinstance(arguments, dict):
        return dict(arguments)
    return arguments


def limit_result(result_data: dict, limit: int = MAX_TOOL_CHARS) -> str:
    """Serializa el resultado y, si es muy grande, conserva solo los primeros
    registros indicando explícitamente cuántos se omitieron."""
    text = json.dumps(result_data, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text

    items = result_data.get("content", [])
    kept, size = [], 0
    for item in items:
        size += len(item)
        if size > limit:
            break
        kept.append(item)

    return json.dumps({
        "isError": result_data.get("isError", False),
        "truncated": True,
        "total_records": len(items),
        "records_shown": len(kept),
        "note": (
            f"RESULTADO INCOMPLETO: se muestran {len(kept)} de {len(items)} "
            "registros. No cuentes esta lista; para totales o rankings usa "
            "run_readonly_sql con COUNT/GROUP BY."
        ),
        "content": kept,
    }, ensure_ascii=False, default=str)


def trim_history(messages):
    """Conserva el prompt de sistema y las últimas MAX_HISTORY_TURNS preguntas.

    Se recorta por preguntas completas para no dejar resultados de
    herramientas sin su llamada correspondiente.
    """
    user_indexes = [
        i for i, msg in enumerate(messages)
        if isinstance(msg, dict) and msg.get("role") == "user"
    ]
    if len(user_indexes) <= MAX_HISTORY_TURNS:
        return messages
    cut = user_indexes[-MAX_HISTORY_TURNS]
    return messages[:1] + messages[cut:]


async def call_tool(session, available_names, name, arguments):
    if name not in available_names:
        return {"isError": True, "content": ["Herramienta no disponible."]}
    try:
        result = await session.call_tool(name, arguments=arguments)
        return {
            "isError": result.isError,
            "content": [
                item.text if hasattr(item, "text") else str(item)
                for item in result.content
            ],
        }
    except Exception as exc:
        return {"isError": True, "content": [str(exc)]}


async def answer(session, tools, available_names, messages):
    """Resuelve una pregunta (con posibles llamadas a herramientas)."""
    for _ in range(MAX_TOOL_ROUNDS):
        response = await asyncio.to_thread(
            chat,
            model=MODEL,
            messages=messages,
            tools=tools,
            options={"num_ctx": NUM_CTX},
        )
        assistant_message = response.message
        messages.append(assistant_message)

        if not assistant_message.tool_calls:
            return assistant_message.content

        for call in assistant_message.tool_calls:
            name = call.function.name
            arguments = normalize_arguments(call.function.arguments)
            print(f"  → Consultando herramienta MCP: {name} {arguments}")

            result_data = await call_tool(
                session, available_names, name, arguments
            )
            messages.append({
                "role": "tool",
                "tool_name": name,
                "content": limit_result(result_data),
            })

    return (
        "Se alcanzó el límite de llamadas a herramientas. "
        "Intenta formular una pregunta más específica."
    )


@asynccontextmanager
async def open_transport():
    """Remote server if MCP_SERVER_URL is set; otherwise start it locally (stdio)."""
    url = os.getenv("MCP_SERVER_URL")
    if url:
        token = os.getenv("MCP_CLIENT_TOKEN")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        print(f"Connecting to remote MCP server: {url}")
        async with httpx.AsyncClient(
            headers=headers, timeout=httpx.Timeout(30, read=300)
        ) as http:
            async with streamable_http_client(url, http_client=http) as (read, write, _):
                yield read, write
        return

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.server"],
        cwd=str(PROJECT_DIR),
        # Local subprocess always speaks stdio; hide INFO logs from the chat.
        env={**os.environ, "MCP_TRANSPORT": "stdio", "FASTMCP_LOG_LEVEL": "WARNING"},
    )
    async with stdio_client(server_params) as (read, write):
        yield read, write


async def main():
    async with open_transport() as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            mcp_tools = (await session.list_tools()).tools
            available_names = {tool.name for tool in mcp_tools}
            tools = to_ollama_tools(mcp_tools)

            print(f"\nModelo: {MODEL}")
            print("Herramientas MCP disponibles:")
            for name in sorted(available_names):
                print(f"- {name}")
            print("\nEscribe tu pregunta. /reset borra el historial, /salir termina.")

            messages = [{"role": "system", "content": SYSTEM_PROMPT}]

            while True:
                try:
                    question = (await asyncio.to_thread(input, "\nTú: ")).strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    break

                if not question:
                    continue
                if question.lower() in EXIT_COMMANDS:
                    break
                if question.lower() == "/reset":
                    messages = messages[:1]
                    print("Historial borrado.")
                    continue

                messages.append({"role": "user", "content": question})
                try:
                    reply = await answer(
                        session, tools, available_names, messages
                    )
                except Exception as exc:
                    reply = f"Error al consultar el modelo: {exc}"
                print(f"\nAsistente:\n{reply}")
                messages = trim_history(messages)

            print("Hasta luego.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
