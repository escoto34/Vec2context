# Auditoría Experimental: Orquestación Adaptativa, Representaciones y Antigravity

Este informe documenta la evaluación científica, el desarrollo experimental y la integración nativa con Google Antigravity realizados sobre Vec2context en CachyOS (`Linux 7.3.7-2-cachyos`, Intel Core i7-10850H 6C/12T, 30 GiB RAM, NVIDIA Quadro T1000 Mobile 4 GiB VRAM, Ollama local y Bubblewrap `0.13.1`).

Las cifras estructuradas y verificables se encuentran en [benchmarks/audit-adaptive.json](../../benchmarks/audit-adaptive.json).

---

## 1. Separación cronológica obligatoria

| Hito | Revisión Git | Qué incluye | Qué NO debe atribuírsele |
|---|---|---|---|
| **Línea base histórica (0.3.0)** | `a869644af65b8f92560c85a5d27ea0702054c03d852c574db6b7d35652c9bd6f` | [AUDIT_PRODUCTION.md](AUDIT_PRODUCTION.md) y [benchmarks/audit-0.3.json](../../benchmarks/audit-0.3.json): pilotos nativos de 192 tokens (`4/10` MiniCPM, `5/10` Qwen, `7/10` Gemma con historial completo; `2/10`, `2/10`, `5/10` con Core sin herramientas) y lectura LongMemEval/programming.tsv. | No mide el Adaptive Context Orchestrator (`orchestrator.py`), que aún no existía. |
| **Adaptive Context Orchestrator inicial** | `9fb722759b389b412cbc8aa66dd1d7cb91c5221208b901e358c0dd220a17f3b8` | [vec2context/orchestrator.py](../../vec2context/orchestrator.py), [ADAPTIVE_CONTEXT.md](../ADAPTIVE_CONTEXT.md) y el barrido determinista [benchmarks/adaptive_context.py](../../benchmarks/adaptive_context.py). | Hasta esta auditoría no existían mediciones generativas ni de presión/truncamiento del orquestador. |
| **Esta auditoría (Adaptive Lab + Antigravity)** | `HEAD` posterior a `9fb7227` | Evaluación generativa del orquestador existente, módulos Lab ([representation.py](../../vec2context/representation.py), [progressive.py](../../vec2context/progressive.py), [success_orchestrator.py](../../vec2context/success_orchestrator.py)) e integración nativa con Antigravity ([ANTIGRAVITY.md](../ANTIGRAVITY.md)). | Los resultados de esta auditoría corresponden a fixtures sintéticos controlados con `num_ctx=4096` y `think=False`, no a sesiones abiertas de repositorios reales. |

---

## 2. Evaluación del Adaptive Context Orchestrator actual (`9fb7227`)

### 2.1 Línea base en `small_front` (`gemma4:e4b`, `max_tokens=512`, `num_ctx=4096`)

Comparación pareada sobre las 10 familias de `coding_lab` (variante `-00`, evidencia al frente, evaluación aislada en Bubblewrap):

| Brazo | Estrategia real | Resueltas | Grupos | Entrada / Salida | Tokens / resuelta | Recall / Ambos | Victorias / Derrotas vs `native` |
|---|---|---:|---:|---|---:|---|---|
| `empty` | `empty` | 0/10 | 0.267 | 908 / 1,972 | — | — | 0 / 9 |
| `native` | `full_history` | **9/10** | **0.900** | 4,282 / 1,681 | **662.6** | — | — |
| `hybrid_host` | `hybrid_raw` | 5/10 | 0.667 | 2,078 / 1,842 | 784.0 | 0.75 / 0.70 | 0 / 4 |
| `core_host` | `preventive` | 5/10 | 0.633 | 3,244 / 2,092 | 1,067.2 | 0.85 / 0.80 | 0 / 4 |
| `selective_host` | `selective` | 6/10 | 0.733 | 4,151 / 2,296 | 1,074.5 | 0.95 / 0.90 | 0 / 3 |
| `auto_host` | `full_history` | **9/10** | **0.900** | 4,282 / 1,687 | **663.2** | **1.00 / 1.00** | **0 / 0 (paridad)** |
| `lab_host` | `preventive` | 2/10 | 0.400 | 3,168 / 1,834 | 2,501.0 | 0.70 / 0.40 | 0 / 7 |
| `core_tools` | `preventive` | 6/10 | 0.633 | 4,674 / 2,271 | 1,157.5 | 0.85 / 0.80 | 0 / 3 (0 llamadas) |
| `lab_tools` | `preventive` | 3/10 | 0.433 | 4,598 / 2,198 | 2,265.3 | 0.70 / 0.40 | 0 / 6 (0 llamadas) |

**Hallazgos diagnósticos:**
1. **`auto_host` igualó a `native` (`9/10`) en `small_front`** porque la historia cabía holgadamente en `4096` y seleccionó `full_history` en los 10 casos.
2. **Regresión severa de `lab_host` (`2/10`) y `lab_tools` (`3/10`)**: con `VEC_RELATION_DEPTH=2`, las claves adicionales `via`/`hop` sumadas a `detail="evidence"` y `review_rows()` desbordaron el presupuesto `200` del perfil `compact`, degradando la segunda regla crítica a un handle sin cuerpo en 6/10 casos (`both_facts=0.40`).
3. **Nulo uso de herramientas en brazos `*_tools`**: Gemma 4 E4B realizó `0` llamadas a herramientas pese a tener el catálogo de 4 herramientas MCP, pagando ~1,430 tokens extra de entrada por las definiciones.
4. **Brecha entre recuperación y resolución**: en `selective_host`, casos como `release-00` y `cache-00` tenían `both_facts=True` (ambos cuerpos completos presentes en el JSON devuelto), pero Gemma falló su implementación bajo el envoltorio JSON con metadatos administrativos mientras que sí los resolvió bajo texto natural (`native`).

### 2.2 Efecto del límite de generación (`192` vs `512` vs `1024` tokens, `gemma4:e4b`)

| Límite `max_tokens` | `native` | `auto_host` | `selective_host` | `progressive_host (JSON)` | `progressive_host (TOON)` |
|---:|---|---|---|---|---|
| **192** | 7/10 (3 trunc, 3 sintax) | 6/10 (4 trunc, 4 sintax) | 4/10 (5 trunc, 5 sintax) | 3/10 (4 trunc, 4 sintax) | 6/10 (3 trunc, 3 sintax) |
| **512** | **9/10** (0 trunc, 0 sintax) | **9/10** (0 trunc, 0 sintax) | 6/10 (0 trunc, 0 sintax) | 5/10 (1 trunc, 1 sintax) | **7/10** (0 trunc, 0 sintax) |
| **1024** | **9/10** (0 trunc, 0 sintax) | **9/10** (0 trunc, 0 sintax) | — | 5/10 (0 trunc, 0 sintax) | **7/10** (0 trunc, 0 sintax) |

Pasar de `192` a `512` tokens eliminó los truncamientos y errores sintácticos de Gemma observados en la auditoría 0.3 (`192` había subestimado a Gemma en 2–3 tareas por brazo). Subir de `512` a `1024` no produjo mejoras adicionales.

### 2.3 Evaluación bajo presión de ventana, posición, truncamiento y contradicción (`max_tokens=512`, `num_ctx=4096`)

Se construyeron 5 regímenes experimentales en [benchmarks/adaptive_eval.py](../../benchmarks/adaptive_eval.py):
- `small_front`: 11 notas, evidencia en posiciones iniciales (`~410-430` tokens).
- `medium_middle`: 30 notas, evidencia al centro (`~950` tokens reales).
- `near_limit`: 94 notas, evidencia al centro (`~3,060-3,230` tokens reales, cercano a `num_ctx=4096`).
- `over_window`: 142 notas (`~4,800+` tokens totales `> 4096`), evidencia temprana para medir truncamiento izquierdo del historial completo.
- `contradiction`: 22 notas con una versión anterior marcada `status="superseded"` (excluida del índice activo de Vec2context, pero presente en el historial cronológico crudo).

#### Gemma 4 E4B (`Q4_K_M`, 40 casos por brazo, `max_tokens=512`)

| Régimen | `empty` | `native` (in tok) | `selective_host` (in tok) | `auto_host` (in tok) | `progressive_host (TOON)` (in tok) |
|---|---:|---:|---:|---:|---:|
| `small_front` | 0/10 | **9/10** (4,282) | 6/10 (4,151) | **9/10** (4,282) | 7/10 (2,080) |
| `near_limit` | 0/10 | 6/10 (32,271) | **7/10** (3,562) | **7/10** (3,562) | **7/10** (**2,055**, **−93.6%**) |
| `over_window` | 0/10 | 0/10 (20,510) | **7/10** (3,563) | **7/10** (3,563) | **7/10** (**2,055**, **−90.0%**) |
| `contradiction` | 0/10 | **8/10** (7,459) | 4/10 (3,558) | 6/10 (3,558) | 7/10 (**2,055**, −72.4%) |
| **Total 40 casos** | **0/40** | **23/40 (57.5%)** · 64,522 in | **24/40 (60.0%)** · 14,834 in | **29/40 (72.5%)** · 14,965 in | **28/40 (70.0%)** · **8,245 in** |

En `over_window`, el truncamiento de ventana dejó a `native` en **0/10**, mientras `selective_host`, `auto_host` y `progressive_host (TOON)` resolvieron **7/10** (`+7` victorias pareadas, `0` derrotas). En `near_limit`, los tres brazos selectivos/adaptativos también superaron a `native` (**7/10 vs 6/10**, `3` victorias / `2` derrotas) con **89.0–93.6 % menos tokens de entrada**. En `contradiction`, `native` (`8/10`) superó a `selective_host` (`4/10`) y `auto_host` (`6/10`) en JSON, pero `progressive_host (TOON)` recuperó hasta **7/10** con 72.4 % menos entrada.

#### Qwen2.5 Supercoder 3B Instruct (`Q5_K_M`, 50 casos por brazo, `max_tokens=512`)

| Régimen | `empty` | `native` | `hybrid_host` | `core_host` | `selective_host` | `auto_host` | `prog (JSON)` | `prog (declarative)` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `small_front` | 0/10 | **5/10** | 2/10 | 2/10 | 2/10 | **5/10** | 1/10 | **5/10** (1,892 in) |
| `medium_middle` | 0/10 | 2/10 | 1/10 | 1/10 | 2/10 | 2/10 | 2/10 | **4/10** (1,872 in) |
| `near_limit` | 0/10 | 3/10 | 2/10 | 3/10 | 2/10 | 2/10 | 2/10 | **4/10** (1,872 in) |
| `over_window` | 0/10 | 0/10 | 2/10 | 3/10 | 2/10 | 2/10 | 3/10 | **4/10** (1,872 in) |
| `contradiction` | 0/10 | 1/10 | 2/10 | **4/10** | 2/10 | 2/10 | 3/10 | **4/10** (1,872 in) |
| **Total 50 casos** | **0/50** | **11/50 (22%)** | **9/50 (18%)** | **13/50 (26%)** | **10/50 (20%)** | **13/50 (26%)** | **11/50 (22%)** | **21/50 (42%)** |

Consumo total de entrada en los 50 casos de Qwen: `native` **72,336** tokens (`6,775` tok/resuelta en los casos con éxito) frente a `progressive_host (declarative)` **9,380** tokens (**−87.0 % entrada**, **539 tok/resuelta**), casi duplicando el número de tareas resueltas (**21 vs 11**).

#### MiniCPM5-2B (`Q4_K_M`, 50 casos por brazo, `max_tokens=512`)

| Régimen | `empty` | `native` | `hybrid_host` | `core_host` | `selective_host` | `auto_host` | `prog (JSON)` | `prog (declarative)` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `small_front` | 0/10 | 4/10 | 2/10 | 1/10 | 1/10 | 4/10 | 1/10 | **6/10** (2,046 in) |
| `medium_middle` | 0/10 | **5/10** | 0/10 | 2/10 | 2/10 | 1/10 | **5/10** | **5/10** (2,010 in) |
| `near_limit` | 0/10 | 3/10 | 1/10 | 2/10 | 2/10 | 2/10 | 4/10 | **5/10** (2,010 in) |
| `over_window` | 0/10 | 0/10 (`HTTPError`) | 1/10 | 2/10 | 2/10 | 1/10 | 3/10 | **5/10** (2,010 in) |
| `contradiction` | 0/10 | 1/10 | 1/10 | 2/10 | 3/10 | 1/10 | 3/10 | **5/10** (2,010 in) |
| **Total 50 casos** | **0/50** | **13/50 (26%)** | **5/50 (10%)** | **9/50 (18%)** | **10/50 (20%)** | **9/50 (18%)** | **16/50 (32%)** | **26/50 (52%)** |

En `over_window`, Ollama devolvió `HTTPError` en las 10 solicitudes `native` de MiniCPM por exceder la ventana configurada; `progressive_host (declarative)` resolvió **5/10** de forma estable en los cuatro regímenes con distractores o contradicciones, y **6/10** en `small_front`, alcanzando **26/50 (52 %)** frente a **13/50 (26 %)** de `native` y **9/50 (18 %)** de `auto_host` en JSON.

---

## 3. Optimización de la representación del contexto (`vec2context.representation`)

Se evaluaron 7 formatos preservando en todos el aviso de datos no confiables (`Untrusted...`), la fuente (`source`), el estado de revisión (`review`), la validación y el nivel/versión (`provenance_retention = 1.0` en todos). En `small_front` (`progressive_host`, `both_facts=1.0`, `max_tokens=512`):

| Formato | Gemma 4 E4B (resueltas / in / tot-por-ok) | Qwen2.5 3B (resueltas / in / tot-por-ok) | MiniCPM5-2B (resueltas / in / tot-por-ok) |
|---|---|---|---|
| `json` | 5/10 · 3,798 · 1,182.0 | 2/10 · 3,676 · 2,268.0 | 1/10 · 3,590 · 4,498.0 |
| `compact_markdown` | **7/10** · 2,090 · 559.4 | 3/10 · 1,964 · 814.7 | 4/10 · 2,094 · 688.8 |
| `natural_text` | **7/10** · 2,258 · 571.1 | 3/10 · 2,108 · 841.3 | 5/10 · 2,262 · 608.6 |
| `kv` | **7/10** · 2,354 · 635.6 (1 trunc) | 3/10 · 2,200 · 880.7 | 2/10 · 2,354 · 1,583.0 |
| `toon` | **7/10** (`0.767` chk) · 2,080 · **525.0** | 3/10 · 1,946 · 806.3 | 2/10 · 2,076 · 1,438.5 |
| `declarative` | 6/10 · **1,994** · 634.5 | **5/10** · **1,892** · **473.8** | **6/10** · **2,046** · **464.2** |
| `code_specialized` | 6/10 · 2,124 · 653.3 | 4/10 · 1,986 · 611.8 | 3/10 · 2,116 · 951.0 |

**Conclusión:** JSON serializado penaliza severamente a los modelos pequeños (especialmente MiniCPM: `1/10` en JSON vs `6/10` en `declarative`, y Qwen: `2/10` vs `5/10`), consumiendo ~45 % más tokens reales de entrada por claves repetidas y llaves. Las restricciones declarativas (`CONSTRAINT [title] [tags]: texto`) maximizan la precisión en modelos pequeños (`≤ 3B`), mientras `toon` y `compact_markdown` resultaron óptimos en Gemma 4 E4B.

---

## 4. Recuperación progresiva (`vec2context.progressive`)

Evaluación determinista sobre los 100 casos de `coding_lab` + 20 inyecciones de reglas críticas L0 + 10 consultas negativas sin respuesta (`benchmarks/progressive_eval.py`):

| Método | Recall | Ambos hechos | Precisión | Retención L0 | Abstención negativa | Rondas medias | Tokens estimados | p50 / p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `core_single` | 0.930 | 0.870 | 0.870 | 1.00 | 0.70 | 1.00 | 211.1 | 55.7 / 62.1 |
| `lab_single` | 0.930 | 0.870 | **0.890** | 1.00 | 0.70 | 1.00 | 218.6 | 54.4 / 62.1 |
| `progressive` | **0.940** | **0.880** | 0.855 | **1.00** | **0.80** | 1.15 | 217.1 | 57.3 / 63.9 |

En el subconjunto `small_front` con límite `budget=480`: `progressive_retrieve` alcanzó **`both_facts = 1.0` (10/10)** frente a `0.80` en `core_host` y `0.90` en `selective_host`, resolviendo `retention-00` en 2 rondas mediante reformulación con `VEC_INTENT_FOCUS=1` y conservando el 100 % de las reglas L0 fijadas.

---

## 5. Adaptive Success Orchestrator (`vec2context.success_orchestrator`)

Evaluación estricta **Leave-One-Out fuera de muestra** (separando por `family` no vista y por `regime` no visto) sobre **760 ensayos reales** acumulados (`160` Gemma, `300` Qwen, `300` MiniCPM) mediante `evaluate_lofo_selectors`:

| Modelo (casos / ensayos) | Partición | `rules` | `logistic` | `tree` | `gbdt` | `bandit` (LinUCB) | `pareto` | Oráculo superior |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Gemma 4 E4B** (40 / 160) | Por familia | **30/40 (0.75)** · 570.4 tok/ok | 28/40 (0.70) · 618.7 | 28/40 (0.70) · 620.0 | 28/40 (0.70) · 607.9 | 28/40 (0.70) · 618.7 | 28/40 (0.70) · 607.9 | 35/40 (0.88) · 569.3 |
| **Gemma 4 E4B** (40 / 160) | Por régimen | **30/40 (0.75)** · 570.4 tok/ok | **30/40** (fb=1.00) | 27/40 (0.68) · 606.9 | 28/40 (0.70) · 535.8 | **30/40 (0.75)** · **520.0** | 28/40 (0.70) · 535.8 | 35/40 (0.88) · 569.3 |
| **Qwen 2.5 3B** (50 / 300) | Por familia | **21/50 (0.42)** · 644.7 tok/ok | 19/50 (0.38) · 635.6 | 17/50 (0.34) · 750.9 | 17/50 (0.34) · 919.6 | 19/50 (0.38) · 635.6 | 17/50 (0.34) · 919.6 | 27/50 (0.54) · 538.4 |
| **Qwen 2.5 3B** (50 / 300) | Por régimen | **21/50 (0.42)** · 644.7 tok/ok | **21/50** (fb=0.80) | 20/50 (0.40) · 665.8 | **21/50 (0.42)** · 554.6 | **21/50 (0.42)** · **545.4** | **21/50 (0.42)** · 554.6 | 27/50 (0.54) · 538.4 |
| **MiniCPM5-2B** (50 / 300) | Por familia | 24/50 (0.48) · 596.1 tok/ok | **26/50 (0.52)** · **476.0** | 22/50 (0.44) · 694.5 | **26/50 (0.52)** · 542.7 | **26/50 (0.52)** · **476.0** | **26/50 (0.52)** · 542.7 | 30/50 (0.60) · 372.5 |
| **MiniCPM5-2B** (50 / 300) | Por régimen | 24/50 (0.48) · 596.1 tok/ok | 24/50 (fb=0.80) | **30/50 (0.60)** · 486.9 | 29/50 (0.58) · 503.5 | 26/50 (0.52) · 536.0 | 29/50 (0.58) · 503.5 | 30/50 (0.60) · 372.5 |

**Análisis:**
- **Ningún selector aprendido superó de manera universal a `rules` en todos los modelos y particiones**: con 40–50 casos, `tree` y `gbdt` sobreajustaron al evaluar por familia en Qwen y Gemma, pero `bandit` (LinUCB) y `logistic` mostraron la mejor robustez, superando a `rules` en MiniCPM (**26/50 vs 24/50**, −20 % tokens/resuelta) y empatando con `rules` por régimen en Gemma y Qwen con menor consumo (`520.0` vs `570.4` en Gemma; `545.4` vs `644.7` en Qwen).
- El mecanismo de incertidumbre de `logistic` detectó el cambio de distribución al retener regímenes completos (`fallback_rate = 0.80–1.00`), recurriendo automáticamente a `rules` sin degradar la tasa de éxito.

---

## 6. Hipótesis científicas: veredicto

1. **«¿Puede un modelo pequeño con Vec2context competir contra uno considerablemente mayor con acceso comparable?»**
   - **Confirmada bajo presión de ventana (`over_window`):** `MiniCPM5-2B` y `Qwen2.5 3B` con `progressive_host (declarative)` resolvieron **5/10** y **4/10** respectivamente, superando a `Gemma 4 E4B` con historial completo (**0/10** por truncamiento).
   - **Parcialmente confirmada frente a pares cercanos:** en `small_front`, `MiniCPM5-2B + progressive_host (declarative)` (**6/10**) superó a `Qwen 3B native` (**5/10**) y `MiniCPM native` (**4/10**).
   - **Rechazada en capacidad absoluta sin desbordamiento:** con `small_front`, `contradiction` y `near_limit`, `Gemma 4 E4B` (`9/10`, `8/10`, `7/10`) sigue por encima de `MiniCPM5-2B` (`6/10`, `5/10`, `5/10`) y `Qwen 3B` (`5/10`, `4/10`, `4/10`).
2. **«¿Puede un selector adaptativo aproximarse a la mejor estrategia por tarea gastando menos recursos que aplicar siempre la estrategia más costosa?»**
   - **Confirmada:** frente a aplicar siempre `native` (historial completo), `rules` y `bandit` obtuvieron más tareas resueltas totales en los tres modelos (**30/40 vs 23/40** en Gemma, **21/50 vs 11/50** en Qwen, **24–26/50 vs 13/50** en MiniCPM) reduciendo el coste por tarea resuelta entre **79 % y 90 %**. Sin embargo, todavía existe una brecha frente al oráculo superior (`35/40`, `27/50`, `30/50`) debida a fallos de razonamiento no predecibles desde características de superficie.

---

## 7. Integración nativa con Google Antigravity

Se verificó la documentación oficial local de Antigravity (App 2.0, IDE y CLI) y se implementó soporte nativo sin alterar `codex` ni `claude`:
- **Adaptador `antigravity`** en [vec2context/hooks.py](../../vec2context/hooks.py): `SessionStart`, `PreInvocation` (`[checkpoint]`, `[recall]`, preventiva con guarda `invocationNum <= 1`), `PostToolUse` (devuelve `{}` para no sobrescribir resultados vía `overwriteResult`) y `Stop` (verifica `continuationActive` y `terminationReason`).
- **Aislamiento de subagentes:** soporte opt-in `VEC_SUBAGENT_ISOLATE=1` por `conversationId` y guía para `VEC_MCP_READ_ONLY=1` en [ANTIGRAVITY.md](../ANTIGRAVITY.md).
- **Limitaciones documentadas:** Antigravity no expone `PreCompact`/`PostCompact` ni telemetría de tokens tipo `statusLine` por `hooks.json`; el fallback usa checkpoints explícitos, `SessionStart` y presupuesto conservador por llamada (o `ContextSession` en el SDK de Python).
- **Plantillas y skill:** [examples/antigravity.mcp_config.json](../../examples/antigravity.mcp_config.json), [examples/antigravity.hooks.json](../../examples/antigravity.hooks.json), [examples/antigravity-plugin](../../examples/antigravity-plugin/plugin.json) y [skills/vec-antigravity/SKILL.md](../../skills/vec-antigravity/SKILL.md).
- **Pruebas:** `tests/test_antigravity.py` + `tests/test_hooks.py` (`10 passed`), prueba real STDIO MCP con perfil `standard` (12 herramientas) y `examples/check_clients.py` verde contra `claude` y `codex`.

---

## 8. Revisión de literatura científica y comparación

| Sistema / Trabajo | Idea principal | Relación con Vec2context y límites |
|---|---|---|
| **MemGPT / Letta** (`arXiv:2310.08560`) | Jerarquía tipo SO entre ventana activa y almacenamiento paginado. | Vec2context separa niveles `L0–L4`, paginación Unicode en `memory_get` y `BudgetManager` en proceso STDIO sin requerir agente residente. |
| **Mem0** (`arXiv:2504.19413`) | Extracción continua y actualización de hechos por entidad. | Vec2context exige procedencia explícita, evita captura automática y mantiene historial versionado en Markdown. |
| **HippoRAG / GraphRAG / A-MEM** | Grafos + PPR / comunidades Leiden / notas enlazadas evolutivas. | Vec2context usa enlaces explícitos acotados (`relations.py`); en `lab_host` (`depth=2`) el envoltorio desbordó presupuestos `200`, por lo que las relaciones deben expandirse sin desplazar raíces ni cuerpos. |
| **LongMemEval / Lost in the Middle** (`arXiv:2307.03172`) | Degradación en el centro de historiales largos. | Replicado en `medium_middle` y `near_limit`: `native` cayó en Qwen de `5/10` a `2/10`–`3/10` y en Gemma de `9/10` a `6/10`. |
| **Self-RAG / Adaptive-RAG / FLARE / Stop-RAG / MBA-RAG** | Ruteo por complejidad, recuperación activa y parada en MDP/bandits. | Inspiran [progressive.py](../../vec2context/progressive.py) (detección de brechas, parada temprana, prevención de ciclos, abstención) y [success_orchestrator.py](../../vec2context/success_orchestrator.py) (`bandit` LinUCB, `gbdt`, `pareto`) sin modelo generativo auxiliar obligatorio. |
| **LLMLingua / LongLLMLingua / RECOMP** | Compresión de prompts y reordenamiento dependiente de consulta. | En lugar de podar tokens con un segundo LLM, [representation.py](../../vec2context/representation.py) reduce ~45 % de tokens reales cambiando de JSON a `declarative` / `toon` sin perder procedencia. |

---

## 9. Decisiones Core vs Lab, limitaciones y pendientes

| Componente | Clasificación | Criterio |
|---|---|---|
| `vec2context-hook antigravity` + plantillas + `ANTIGRAVITY.md` | **Core (integración cliente)** | Sin regresiones en `codex`/`claude`, pruebas unitarias y STDIO MCP reales verdes. |
| `orchestrator.py` (`auto` / `selective`) | **Lab (candidato a Core bajo telemetría fiable)** | Gana `+7/10` en `over_window` y `+1/10` con −89 % tokens en `near_limit` en Gemma, pero en JSON pierde frente a `native` cuando la historia cabe (`contradiction`, `small_front`). |
| `representation.py` (`declarative`, `toon`, `compact_markdown`) | **Candidato prioritario a Core (opt-in en host)** | Mejora de +10 a +50 puntos porcentuales sobre JSON en modelos pequeños/medianos con −45 % tokens de entrada. |
| `progressive.py` | **Lab** | Alcanza `1.0` de cobertura en `small_front` y `0.88` en 100 casos; necesita validación en corpus multihop externos reales. |
| `success_orchestrator.py` (`rules`, `bandit`, `pareto`, `gbdt`, `logistic`, `tree`) | **Lab** | `rules` y `bandit` son estables; `tree`/`gbdt` requieren más familias independientes antes de activarse por defecto. |
| `VEC_RELATION_DEPTH=2` (`lab_host` / `lab_tools`) | **Mantener en Lab (no promover)** | Regresión confirmada (`2/10` en Gemma) por desbordamiento del presupuesto `compact`. |

### Limitaciones metodológicas
1. Los 5 regímenes provienen de 10 familias sintéticas paramétricas de Python en una sola semilla (`2026`, `num_ctx=4096`, `think=False`); aunque las variantes y posiciones de evidencia se rotaron entre regímenes, no sustituyen repositorios multi-archivo reales independientes.
2. No se midió consumo energético ni curva continua de temperatura/VRAM por ensayo, ni se ejecutaron `E5` ni `LongMemEval` generativo completo (sin descargar pesos externos adicionales).
3. El uso de herramientas en vivo con Ollama (`core_tools`, `lab_tools`) mostró 0 llamadas en Gemma 4 E4B sobre las instrucciones del piloto; evaluar agentes multi-turno reales en proyectos de código completos queda abierto.
