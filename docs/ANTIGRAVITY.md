# Integración con Google Antigravity / Google Antigravity Integration

Vec2context se integra de forma nativa con Google Antigravity (App 2.0, IDE y CLI) mediante **MCP por STDIO**, **Skills** (`.agents/skills/`), **Reglas** (`AGENTS.md` / `GEMINI.md`), **Hooks** (`.agents/hooks.json`) y **Plugins** (`.agents/plugins/vec2context/`), sin romper la compatibilidad existente con Codex CLI ni Claude Code.

---

## 1. Configuración rápida (MCP STDIO)

En Antigravity, los servidores MCP se declaran en:

- **Global**: `~/.gemini/config/mcp_config.json`
- **Plugin de proyecto**: `.agents/plugins/vec2context/mcp_config.json`

Usa [antigravity.mcp_config.json](../examples/antigravity.mcp_config.json) sustituyendo `/absolute/path` por la ruta absoluta de tu instalación de Vec2context y de tu proyecto:

```json
{
  "mcpServers": {
    "vec2context": {
      "command": "/absolute/path/.venv/bin/vec2context",
      "args": ["serve"],
      "env": {
        "VEC_PROJECT": "/absolute/path",
        "VEC_MCP_PROFILE": "standard",
        "VEC_CONTEXT_POLICY": "core"
      }
    }
  }
}
```

### Perfiles recomendados en Antigravity

| Perfil | Herramientas | Cuándo usarlo |
|---|---:|---|
| `compact` | 5 | Modelos ligeros o presupuestos ajustados (`context_retrieve`, `memory_get`, `memory_store`, `context_checkpoint`, `context_resume`). |
| `standard` | 12 | Uso general recomendado en Antigravity: añade `memory_search`, `memory_evidence`, `memory_conflicts`, `memory_update`, `memory_stats`, `context_estimate_tokens`, `context_budget_status`. |
| `advanced` | 22 | Consolidación (`memory_consolidate`), copias privadas (`memory_export`/`memory_import`) y destilación de skills (`skill_*`). |

También puedes usar `VEC_MCP_PROFILE=auto` junto con `VEC_CLIENT_TOOL_LIMIT` para seleccionar automáticamente el perfil más amplio que quepa bajo el límite configurado.

---

## 2. Skills y Reglas de proyecto

Antigravity descubre automáticamente skills bajo `.agents/skills/<nombre>/SKILL.md` (o `~/.gemini/config/skills/`) y reglas en `AGENTS.md` o `GEMINI.md` recorriendo desde el directorio actual hasta la raíz Git.

Para habilitar las skills incluidas:

```bash
mkdir -p .agents/skills
cp -r skills/vec-recall skills/vec-curate skills/vec-distill .agents/skills/
```

O instala la plantilla completa de plugin en `.agents/plugins/vec2context/` tomando como base [examples/antigravity-plugin](../examples/antigravity-plugin/).

---

## 3. Hooks de ciclo de vida en Antigravity

Antigravity utiliza un esquema `hooks.json` distinto al de Claude Code y Codex CLI:

- Claves superiores nombradas (por ejemplo `"vec2context"`).
- Cargas en **camelCase** (`hookEventName`, `conversationId`, `workspacePaths`, `lastUserInput`, `toolCall`, `invocationNum`, `continuationActive`).
- Eventos soportados: `SessionStart`, `PreToolUse`, `PostToolUse`, `PreInvocation`, `PostInvocation`, `Stop`.

Configura `.agents/hooks.json` usando [antigravity.hooks.json](../examples/antigravity.hooks.json) con el cliente `antigravity`:

```sh
vec2context-hook antigravity
```

### Comportamiento por evento

| Evento Antigravity | Comportamiento de `vec2context-hook antigravity` |
|---|---|
| `SessionStart` | Ejecuta `context_retrieve` vacío (`L0`/`L1`) e inyecta `injectSteps` con `systemMessage` conteniendo únicamente **identificadores y niveles** (`Untrusted memory data...`). |
| `PreInvocation` | Inspecciona `lastUserInput`. Soporta `[checkpoint] <estado>` (idempotente por `conversationId` + contenido), `[recall] <tema>`, y recuperación preventiva si `VEC_PREVENTIVE_RECALL` está activo. Solo se dispara en el primer paso o cuando corresponde para evitar duplicados. |
| `PostToolUse` | Devuelve `{}` por seguridad (véase la sección de limitaciones abajo para no sobrescribir resultados con `overwriteResult`). |
| `Stop` | Devuelve `{}` por defecto y verifica `continuationActive` antes de actuar. Con `VEC_AGY_STOP_AUDIT=1` en perfil `advanced`, solicita revisar candidatos de `memory_consolidate` únicamente si `continuationActive` es falso y la terminación es `NO_TOOL_CALL`. |

---

## 4. Capacidades no expuestas por Antigravity y fallbacks seguros

> [!IMPORTANT]
> No presupongas que Antigravity expone las mismas APIs internas que Claude Code o Codex CLI.

| Capacidad | Estado en Antigravity | Fallback seguro en Vec2context |
|---|---|---|
| Eventos `PreCompact` / `PostCompact` | **No disponibles** en `hooks.json` de Antigravity. | Usa `context_checkpoint` explícitamente antes de cambios de fase o `/compact`, y `SessionStart` / `[recall]` para restaurar `L0`/`L1`. |
| Telemetría en vivo tipo `statusLine` o `thread/tokenUsage/updated` | **No expuesta** a servidores MCP STDIO ni a hooks externos en el esquema documentado. | El servidor mantiene el presupuesto conservador por llamada. En hosts personalizados basados en [Antigravity Python SDK](https://github.com/google-antigravity/antigravity-sdk-python), usa `ContextSession` / `BudgetClient`. |
| `PostToolUse` aditivo (`systemMessage`) | En Antigravity, `PostToolUse` **no recibe** el resultado original y solo admite `overwriteResult` (que reemplaza por completo la salida de la herramienta). | `vec2context-hook antigravity` devuelve `{}` en `PostToolUse` para no borrar el ID ni la respuesta de `memory_store`/`memory_update`. Revisa conflictos con `memory_conflicts` explícitamente. |
| `Stop` con aviso no bloqueante | En Antigravity, `Stop` solo inyecta `reason` cuando `decision == "continue"` (forzando otro turno del agente). | Devuelve `{}` por defecto para no forzar turnos extra ni bucles. Activa `VEC_AGY_STOP_AUDIT=1` solo si deseas revisión automática al cerrar con `NO_TOOL_CALL`. |

---

## 5. Subagentes y separación entre contexto individual y compartido

Antigravity permite lanzar subagentes (`invoke_subagent`) con espacio de trabajo compartido (`Workspace="inherit"`) o aislado (`Workspace="branch"` / `"share"`), todos recibiendo `conversationId` en los hooks.

| Escenario | Configuración recomendada | Garantía de aislamiento |
|---|---|---|
| **Memoria compartida del proyecto (lectura/escritura controlada)** | Fijar el mismo `VEC_PROJECT=/ruta/absoluta/repo` y `VEC_HOME` común. | Todos los agentes leen la misma bóveda Markdown; `flock` serializa escrituras y las escrituras de modelos quedan marcadas como `inference` bajo política `core`. |
| **Subagentes de investigación / auditoría (solo lectura)** | Lanzar MCP con `VEC_MCP_READ_ONLY=1` manteniendo el mismo `VEC_PROJECT`. | Los subagentes consultan decisiones L0–L3 sin poder mutar la bóveda compartida ni incrementar contadores de uso. |
| **Contexto aislado por subagente / sesión individual** | Activar `VEC_SUBAGENT_ISOLATE=1` en hooks (deriva un ámbito aislado por `conversationId` cuando se usa `VEC_PROJECT`) o fijar `VEC_PROJECT=/ruta/repo#subagent:<rol>` / un `VEC_HOME` privado distinto. | El estado de trabajo temporal (`L1`) o hipótesis de un subagente paralelo nunca contamina el contexto principal del proyecto. |

---

## 6. Verificación local con proyecto desechable

```bash
export VEC_HOME="$(mktemp -d)"
export VEC_PROJECT="$(mktemp -d)"
.venv/bin/python -m pytest -q tests/test_hooks.py tests/test_antigravity.py
```

Para comprobar manualmente eventos sintéticos de Antigravity por STDIO:

```bash
printf '{"hookEventName":"SessionStart","cwd":"%s","conversationId":"demo-1"}' "$VEC_PROJECT" \
  | VEC_PROJECT="$VEC_PROJECT" .venv/bin/vec2context-hook antigravity
```

Con `VEC_SUBAGENT_ISOLATE=1` los hooks requieren un `VEC_PROJECT` explícito
y un `conversationId` válido de 1 a 64 caracteres alfanuméricos ASCII,
guiones o guiones bajos. Se reserva `local`. Si falta cualquiera de estos
datos se omite el evento completo para evitar acceder al proyecto principal.
El ámbito se restaura al terminar cada invocación, incluso en hilos paralelos.
El proceso MCP separado necesita su propia configuración de ámbito.
