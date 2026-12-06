# MCP_BD_Service

MVP local para consultar una base de datos SQLite de operación y mantenimiento usando **Ollama + FastMCP**. El modelo recibe herramientas MCP y decide cuándo invocarlas; no consulta SQLite directamente.

## Arquitectura

```text
Pregunta del usuario
        ↓
src/llm_client.py (Ollama)
        ↓ MCP stdio
src/mcp_server.py (FastMCP)
        ↓
src/database/repository.py
        ↓
src/database/connection.py
        ↓
database/HV_database.db (SQLite)
```

## Estructura

```text
MCP_BD_Service/
├── database/HV_database.db
├── src/
│   ├── mcp_server.py
│   ├── llm_client.py
│   └── database/
│       ├── connection.py
│       └── repository.py
└── tests/test_mcp_client.py
```

## Requisitos

- Python 3.11 (entorno actual reportado).
- Ollama instalado y ejecutándose localmente.
- Un modelo compatible con tool calling descargado.
- Dependencias Python del proyecto (`mcp[cli]`, `ollama` y las que use el repositorio).

## Configuración y ejecución

1. Activa el entorno Python del proyecto, por ejemplo:

   ```bash
   conda activate mcp_bd
   ```

2. Verifica el nombre exacto del modelo:

   ```bash
   ollama list
   ```

3. Copia `.env.example` a `.env` y ajusta `OLLAMA_MODEL` con ese nombre:

   ```bash
   cp .env.example .env
   ```

   Coloca tu base SQLite en `database/HV_database.db` (no se versiona).

4. Desde la raíz del repositorio ejecuta:

   ```bash
   python -m src.llm_client
   ```

El cliente inicia `src.mcp_server` como subproceso MCP usando stdio y descubre las herramientas disponibles automáticamente.

La sesión es conversacional: conserva el historial, así que puedes hacer preguntas de seguimiento ("¿y en esa planta?", "ordénalo por duración"). Comandos: `/reset` borra el historial y `/salir` (o Ctrl+C) termina. El tamaño del historial, la ventana de contexto y el recorte de resultados grandes se ajustan en `.env` (ver `.env.example`).

Para probar las herramientas sin LLM:

```bash
python tests/test_mcp_client.py
```

## Herramientas MCP

- `get_plants`
- `get_components`
- `get_unavailability`
- `get_unavailability_summary`
- `get_unavailability_causes`
- `get_unavailability_duration`
- `get_schema`
- `run_readonly_sql`

La lista efectiva se obtiene del servidor al iniciar el cliente; este listado refleja las herramientas registradas durante el desarrollo y debe actualizarse si cambian.

## Esquema conocido

- `component`: componentes, planta, tipo, ubicación funcional y tag.
- `event`: relación entre indisponibilidad y componente.
- `eventcause`: catálogo de causas.
- `originsource`: catálogo de origen.
- `timezone`: país y UTC.
- `unavailability`: tiempos, descripción, causa, fuente y zona horaria.

Relaciones conocidas:
- `event.id_unavailability = unavailability.id_unavailability`
- `event.id_component = component.id_component`

Consulta `get_schema` para confirmar las tablas y columnas reales antes de construir SQL nuevo.

## Ejemplos de preguntas

- ¿Cuántos componentes hay por planta?
- ¿Cuáles son los tipos de componentes más frecuentes?
- Usa `get_schema` para mostrar las tablas y columnas.
- Usa `run_readonly_sql` para calcular el número de componentes por tipo.

Para comprobar SQL genérico, verifica en consola que se invoque `run_readonly_sql`. Que el modelo escriba SQL en la respuesta no demuestra que la consulta se haya ejecutado.

## Seguridad y limitaciones

- El MVP está pensado para uso individual local, no para acceso multiusuario.
- No expongas el servidor ni la base de datos a una red sin diseñar autenticación, autorización y controles adicionales.
- Confirma en el código actual los límites de filas y tiempo de `execute_readonly_query`.
- Contrasta las cifras críticas con consultas conocidas.
- No subas la base de datos ni secretos a un repositorio público.
- Los controles de solo lectura no sustituyen la revisión de seguridad necesaria antes de producción.

## Próximos pasos

1. Registrar dependencias y versiones en `requirements.txt` o `pyproject.toml`.
2. Completar pruebas automatizadas del repositorio y las herramientas MCP.
3. Documentar errores esperados y validación de resultados.
4. Centralizar la configuración del modelo y rutas.
5. Diseñar autenticación, observabilidad, backups y despliegue antes de abrirlo a otros usuarios.

## Estado

MVP funcional local: cliente Ollama, servidor FastMCP, herramientas especializadas y SQL genérico de lectura. La cobertura completa de pruebas y la preparación para producción aún deben verificarse.
