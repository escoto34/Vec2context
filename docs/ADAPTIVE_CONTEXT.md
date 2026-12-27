# Adaptive Context Orchestrator (Lab)

The 0.3 native coding pilot solved 16/30 tasks with complete history and
9/30 with selective host-only recovery. Smaller input is not necessarily
better. This opt-in policy therefore chooses information completeness when
affordable, before optimizing away relevant text.

```sh
export VEC_CONTEXT_POLICY=core
export VEC_ADAPTIVE_CONTEXT=auto
```

Modes:

- `off` (default): preserves existing ranking and output behavior.
- `selective`: preserve ranked roots, use explicit graph relations only
  when slots remain, and upgrade reviewed snippets to complete bodies when
  the entire result still fits.
- `auto`: additionally allows a complete snapshot of a small vault for
  nonempty context_retrieve queries when all eligible L0–L3 records and
  their evidence metadata fit. This is a scope-wide disclosure opt-in:
  unrelated active notes can be returned. Do not enable on mixed-sensitive
  vaults. Empty queries still resume critical rules and checkpoints only.
  Explicit graph depth and skill requests retain ranked behavior.

The strict evidence policy is applied before enrichment. Stale handles
never acquire a body. No extra model or dependency is required. Search and
retrieval budgets are still estimated in UTF-8 bytes/3; they do not represent
provider billing or a hard tokenizer guarantee.

## Host integration

A trusted host can call ContextSession.before_prompt(prompt, history=...,
history_complete=True) with explicitly authorized, reviewed history that
includes the current critical project rules and has NOT been injected yet.
The sample must include the upcoming prompt, system context, tool catalog,
and all previously injected material. The host must account for the selected
data in its next measurement. A successful result with strategy=full_history
contains the chronological text in the history field, not items. Insert as
untrusted data only. Raw history is not revalidated against source files;
strict policy disables this route. No history is read from transcripts or
persisted automatically. Without reviewed history the same scoped retrieval
is used; without a measured allowance the host does not inject anything.
The existing separate-process hooks still expose only handles and levels.

## Evaluation

Use a new corpus directory and the explicit adaptive arm alongside existing
controls. The default eight-arm design remains unchanged.

```sh
python -m benchmarks.coding_lab prepare /tmp/vec-adaptive \
  --model local --pilot --repeats 1 \
  --arm empty --arm native --arm host_only --arm adaptive
```

The model config must set context_capacity to the real engine window (for
local_reader=true, num_ctx is set for every arm). The adaptive runner subtracts
a pessimistic byte estimate of the base prompt, output reserve and headroom;
it records context_strategy for each trial. Full-history prompt formatting
is identical to the native control. That parity is a routing check, not
evidence of improved model intelligence. Repeat with large independent
histories, shuffled evidence positions, and multiple pressure levels.
See CODING_LAB.md for safe isolated execution and scoring.

This is a reversible Lab feature, not a claim of non-inferiority on real
agents or a replacement for native context management.

Run the deterministic pressure sweep with `python -m benchmarks.adaptive_context`. It tests the same 100 synthetic fixtures at four remaining-context allowances, checks conservative budget bounds and records full-history/scope/selective choices. CI uploads the results; it does not run any LLM inference. A ranked hit is only evidence availability, not task success.

## Experimental extensions (Lab)

- `VEC_CONTEXT_FORMAT=json|compact_markdown|natural_text|kv|toon|declarative|code_specialized` (`vec2context.representation`): renders retrieved items with untrusted-data framing, dependency ordering, and full provenance/review warnings.
- `VEC_PROGRESSIVE_RETRIEVAL=off|on|auto` (`vec2context.progressive`): multi-round retrieval with identifier extraction, relation expansion, temporal conflict detection, cycle guard, abstention, and pinned-constraint protection.
- `VEC_SUCCESS_SELECTOR=rules|logistic|tree|gbdt|bandit|pareto` (`vec2context.success_orchestrator`): estimates per-strategy success probability, cost, and latency with Pareto filtering and automatic deterministic fallback when data is scarce or uncertainty is high.

Evaluate deterministically with `python benchmarks/representation_eval.py` and `python benchmarks/progressive_eval.py`. See [AUDIT_ADAPTIVE.md](audits/AUDIT_ADAPTIVE.md) for measured results across Gemma 4 E4B, Qwen2.5 Supercoder 3B, and MiniCPM5-2B.

### Host success routing

With adaptive context enabled, pass trusted options to an existing measured
session. An empty dictionary opts into conservative rules with JSON as the
unknown-model default. Omitting the argument preserves ordinary selection.

```python
from vec2context.orchestrator import format_selection

data = session.before_prompt(
    prompt,
    success_options=dict(context_format="toon", model_params_b=8, max_tokens=512),
)
if data and data.get("ok") and not data.get("abstained"):
    untrusted_context = format_selection(data)
```

Only a trusted host supplies these values. `max_tokens` is a feature for
prediction. Reserve output through the session and measure the actual
window, including tools and previous injections, before calling it.
Supply `contradiction_detected=True` inside the options if a conflict is
known. Respect abstention before rendering. Recheck the serialized prompt
with the client's tokenizer. The allowance is a conservative byte proxy.

Rules favor complete reviewed history when explicitly authorized in auto
mode, healthy and small. They inspect an evidence probe first. Pressure,
coverage, complexity, freshness and conflicts can trigger progressive
retrieval reusing that probe. Each expansion ID is attempted once, up to
25 IDs. A dispute requires review, including when a historical body exists.
Use a fitted `AdaptiveSuccessOrchestrator("bandit")` as `selector` inside
the options for offline-trained LinUCB. Without training, rules apply.
No learning log or automatic model detection is enabled.

The host can request a format with `context_format`. The legacy
`model_family` argument remains accepted and has no effect. JSON is the
default. An explicit rendering `style=` takes precedence over
`VEC_CONTEXT_FORMAT`, then the host hint. Automatic format calibration
remains experimental. The compact MCP transport accepts query and budget only for
preflight. The server enforces compact detail and limits. Hosts invoking
the Python API directly may use the richer arguments.

### Entrega de contexto al modelo

Con recuperación preventiva habilitada, `ContextSession.before_prompt` adapta
la consulta al perfil compacto incluso con `VEC_ADAPTIVE_CONTEXT=off`.
El cliente debe usar el mismo perfil que el servidor.

En Lab, usa `format_selection` para preparar el texto del canal de datos.
Devuelve una cadena vacía ante error o abstención. El resultado estructurado
puede conservar registros para revisión humana. Si el host usa su propio
formateador, debe comprobar `ok` y `abstained` antes de enviar cualquier
registro. El historial completo también es información sin autoridad.

Una revisión pendiente durante la búsqueda progresiva detiene la expansión.
Si falla la consulta reformulada, la traza indica `search_failed` y se descarta
el resultado parcial. Esto puede reducir la cobertura ante fallos intermitentes.

### Cobertura y parada después de ampliar evidencia (Lab)

Ambas opciones están desactivadas por defecto y solo se aplican si el host
ejecuta recuperación progresiva. Para probarlas con el selector habitual,
configura el proceso del host con las siguientes variables.

```sh
export VEC_ADAPTIVE_CONTEXT=selective
export VEC_PROGRESSIVE_RETRIEVAL=on
export VEC_PROGRESSIVE_COVERAGE=on
export VEC_PROGRESSIVE_MARGINAL_STOP=on
```

- `VEC_PROGRESSIVE_COVERAGE` reordena candidatos prioritarios nuevos cuando
  hay al menos tres y no caben juntos. Conserva primero L0, los resultados
  prioritarios anteriores y el primer candidato del sondeo inicial. Prefiere
  términos de consulta e identificadores aún no cubiertos por byte serializado.
  Mantiene el orden original en empates y omite la heurística en rutas enlazadas.
  No detecta excepciones semánticas ni certifica que estén todos los hechos.
- `VEC_PROGRESSIVE_MARGINAL_STOP` repite el control de suficiencia si hubo
  expansiones antes de reformular. Si ya no hay carencias, evita esa búsqueda
  y registra `marginal_stop` en la traza. No calcula costes monetarios.

Cambia cualquiera a `off` para revertirla por separado. En Python los argumentos
booleanos `coverage` y `marginal_stop` de `progressive_retrieve` tienen precedencia
sobre el entorno. No hay herramientas MCP nuevas ni llamadas a modelos en el
código de recuperación. Consulta [la evaluación](audits/AUDIT_COVERAGE.md).

### Texto crítico y formatos compactos

El formateador omite selecciones con `priority_complete=false`. En los
formatos de texto, pedir un resumen no acorta un cuerpo L0. Cuando normalizar
espacios cambiaría el cuerpo, o hay barras verticales o inversas, el texto
se representa como una cadena JSON en una sola línea. TOON usa `\u007c`
dentro de esa cadena para distinguir una barra vertical del separador de
columnas. El host debe medir el texto final, incluido el escape, antes de
insertarlo. Un resumen recibido de un servidor antiguo puede estar incompleto.

### Contador local de historial (Lab)

En la ruta estándar de `VEC_ADAPTIVE_CONTEXT=auto`, el host puede pasar
`count_history=contador_local` a `ContextSession.before_prompt` junto con
`history_complete=True`. El contador recibe el texto íntegro de
`format_selection`, incluido el aviso. Debe devolver el incremento de tokens
como entero positivo usando el modelo, plantilla, mensajes y delimitadores
reales del cliente. Usa únicamente una función local de confianza. Si el host
serializa otra representación o carece del tokenizador correcto, omite el
argumento para conservar el presupuesto por bytes.

Se conservan 128 tokens adicionales de margen. Un error del contador, valor
inválido o falta de espacio descarta el historial completo y permite la ruta
selectiva habitual. El host debe incluir todo lo insertado en la próxima
medición. El modo estricto sigue excluyendo historiales sin verificar.
El selector experimental con `success_options` conserva su cálculo por bytes.
Esta opción no está expuesta por MCP ni ejecuta inferencias por sí misma.
[Evaluación y límites](audits/AUDIT_GENERALIZATION.md#calibración-por-modelo-y-conteo-del-historial).
