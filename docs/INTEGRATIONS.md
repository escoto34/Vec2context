# Integración local / Local integration

## Español

Los adaptadores son opcionales. Instala el paquete, sustituye `/absolute/path/.venv/bin` por la ruta absoluta de los ejecutables y cambia el valor de `VEC_PROJECT` por la ruta absoluta del proyecto. Usa el mismo identificador en los dos clientes y sus hooks para compartir el proyecto bajo el mismo usuario. Si hay espacios en la ruta, entrecomilla el ejecutable dentro de los comandos de shell de los hooks. Combina los ejemplos con tu configuración sin sobrescribir entradas ajenas. No uses la configuración de un proyecto no revisado.

| Cliente | MCP por STDIO | Hooks |
|---|---|---|
| Google Antigravity | [configuración](../examples/antigravity.mcp_config.json) en `~/.gemini/config/mcp_config.json` | [eventos](../examples/antigravity.hooks.json) en `.agents/hooks.json` ([guía](ANTIGRAVITY.md)) |
| Codex CLI | [configuración](../examples/codex.config.toml) en `.codex/config.toml` | [eventos](../examples/codex.hooks.json) en `.codex/hooks.json` |
| Claude Code | [configuración](../examples/claude.mcp.json) en `.mcp.json` | [eventos](../examples/claude.hooks.json) en `.claude/settings.local.json` |

Si el evento no incluye un `cwd` absoluto dentro del proyecto configurado, el hook se omite. Con identificadores relativos se exige que coincida con el directorio de ejecución. Revisa los comandos y la confianza del proyecto en el cliente antes de aceptar la conexión. Reinicia y comprueba `/mcp` y `/hooks`. Para desactivar, retira únicamente esas entradas y reinicia. Evita añadir el mismo evento en varios niveles. Un registro global con ámbito fijo podría compartir datos entre repositorios. No es necesario instalar un plugin.

**Privacidad.** Al habilitar un hook, el cliente le entrega el evento por stdin. El adaptador procesa como máximo 64 KiB, ignora transcripciones, resúmenes y resultados de herramientas y jamás abre archivos de sesión. Codex puede introducir la salida en contexto de desarrollador y Claude en un recordatorio de sistema. Por eso el adaptador sólo añade identificadores y niveles validados. El contenido recuperado por MCP y el propio prompt pueden llegar al proveedor del cliente. Autoriza su uso sólo con clientes y proyectos adecuados. Mantén las instrucciones imprescindibles en archivos de instrucciones revisados. El cliente decide cuándo compactar y qué enviar.

| Evento | Comportamiento |
|---|---|
| SessionStart | Consulta local de arranque con presupuesto de 500 tokens estimados. El agente puede pedir detalles por ID. |
| UserPromptSubmit | Sólo `[recall] migración de pagos` consulta por tema. Sólo `[checkpoint] Falta validar el rollback en staging` solicita guardar el texto que sigue como L1, sujeto a los filtros del almacén. El marcador debe iniciar el prompt. |
| PostToolUse | Tras guardar o actualizar con el MCP llamado `vec2context`, consulta conflictos y puede mostrar un aviso. |
| PreCompact | En Codex recuerda que los checkpoints requieren escritura explícita. En Claude sugiere conservar IDs y decisiones pendientes en el resumen. Guarda antes el estado útil con `[checkpoint]` o `memory_store`. |
| PostCompact | Codex muestra un aviso de recuperación. Claude admite el evento pero descarta mensajes de sistema aquí, por lo que el ejemplo usa SessionStart tras la compactación. |
| Stop | Consulta candidatos de consolidación sin fusionar automáticamente. |

Si los hooks no están disponibles, usa `context_retrieve`, `memory_get` y `memory_evidence` desde MCP o CLI. Verifica el resultado de las escrituras en la CLI si el cliente oculta avisos o agota el tiempo.

## English

Merge the templates above into the project files, use absolute executable paths and set `VEC_PROJECT` to the absolute project root across both clients and hooks. Review and trust only known commands. Restart and inspect `/mcp` and `/hooks`. Remove the added entries to disable. Keep mandatory instructions in reviewed client files.

SessionStart returns validated IDs and tiers only. Use `[recall] topic` for targeted lookup and `[checkpoint] task state` for an explicit L1 write of 12–1000 characters. Use MCP for content and evidence. PostToolUse checks conflicts after writes. Stop suggests consolidation review. Save checkpoints before compaction. Codex displays compaction notices and Claude receives a summary hint before compaction. Neither adapter reads transcripts or persists arbitrary prompts. Client providers may receive prompts and retrieved MCP data, so enable this integration only when authorized.

## Verificación / Verification

Run `.venv/bin/python examples/check_clients.py` from a synced checkout with both client binaries in PATH. It uses temporary configuration and no paid inference. Run `.venv/bin/pytest tests/test_hooks.py` for synthetic events. Claude Code reported Connected, Codex app-server recognized the hook configuration and discovered all 19 tools. No end-to-end inference or native compaction session was executed.

Referencias consultadas para Codex CLI 0.177.4 (`hooks` estable y activo aquí) y Claude Code 2.1.346. [Eventos de Codex y plugins](https://developers.openai.com/codex/hooks), [MCP de Codex](https://developers.openai.com/codex/mcp), [eventos de Claude](https://code.claude.com/docs/en/hooks), [MCP de Claude](https://code.claude.com/docs/en/mcp). Se validaron ambos ejemplos de hooks contra los esquemas de [Codex](https://developers.openai.com/codex/config-schema.json) y [Claude en SchemaStore](https://json.schemastore.org/claude-code-settings.json).

Durante el desarrollo se registraron globalmente en Codex dos servidores de documentación. Se verificaron mediante JSON-RPC público (`initialize`, `tools/list`, `tools/call`). [OpenAI Developer Docs](https://developers.openai.com/resources/docs-mcp) permitió consultar hooks, configuración y MCP con `search_openai_docs` y `fetch_openai_doc`. [Context7](https://github.com/upstash/context7) ofreció OAuth, que no se completó. La consulta pública con `resolve-library-id` y `query-docs` para `/modelcontextprotocol/python-sdk` devolvió ejemplos de salida estructurada por STDIO. Las APIs dependen de la versión del SDK fijada en el paquete. Estos servicios son opcionales y externos. No les envíes memorias ni secretos.

```sh
codex mcp add openaiDeveloperDocs --url https://developers.openai.com/mcp
codex mcp add context7 --url https://mcp.context7.com/mcp
# Para retirarlos / To remove
codex mcp remove context7
codex mcp remove openaiDeveloperDocs
```
