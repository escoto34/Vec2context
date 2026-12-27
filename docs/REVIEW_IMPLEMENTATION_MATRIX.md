# Matriz de implementación de las 102 propuestas

Seguimiento individualizado de las 102 entradas recopiladas en [REVIEW_SYNTHESIS.md](REVIEW_SYNTHESIS.md) (base común `362fb98`), contrastadas contra el código, pruebas, benchmarks y commits actuales.

Estados utilizados:
- **Implementada**: activa en Core o como capacidad estable verificada con pruebas.
- **Parcialmente implementada**: base funcional integrada; falta alcance adicional documentado.
- **Experimental en Lab**: implementada detrás de una variable `VEC_*` o módulo opt-in; sujeta a [LAB_RECHECK.md](LAB_RECHECK.md).
- **Duplicada / cubierta**: resuelta por otra propuesta/implementación equivalente ya vinculada.
- **Aplazada**: pospuesta justificadamente hasta evidencia o cuello medido.
- **Descartada**: rechazada experimentalmente o conservada solo como control de laboratorio.
- **Bloqueada externamente**: depende de telemetría/clientes reales o pesos/repositorios externos no disponibles en este entorno.

[Reevaluación de las 36 propuestas abiertas en 8922197](audits/AUDIT_RECHECK_36.md). La clasificación distingue cada propuesta completa de sus componentes ya utilizables.

## Resumen por estado

| Estado | Cantidad |
|---|---:|
| Implementada | 31 |
| Parcialmente implementada | 19 |
| Experimental en Lab | 15 |
| Duplicada / cubierta | 21 |
| Aplazada | 10 |
| Descartada | 1 |
| Bloqueada externamente | 5 |
| **Total** | **102** |

## Inventario completo

| # | Informe | ID | Grupo | Estado | Evidencia (archivos / tests / commits) |
|---:|---|---|---|---|---|
| 1 | deepseek | ARCH-001 | B | Implementada | `api.py`, `profiles.py` (`priority_complete`, `telemetry_available`); `02f3dd4`, `e51d989` |
| 2 | deepseek | PERF-001 | F | Implementada | Contadores opcionales en Core. Control con 250 versiones y escaneo de 500 notas. |
| 3 | deepseek | PERF-002 | F | Experimental en Lab | `VEC_INDEX_MANIFEST=1` en `store.py`; `AUDIT_MANIFEST.md`; `e8a49b3`, `f6e40b8` |
| 4 | deepseek | CTX-001 | E | Bloqueada externamente | 93 inferencias Ollama en `benchmarks/audit-token-calibration.json`; falta tokenizador/telemetría real de clientes; `bc2f69b` |
| 5 | deepseek | CTX-002 | A | Implementada | `api.py` (L0 completo sin corte 240), `representation.py`; `96bd558` |
| 6 | deepseek | RET-001 | G | Experimental en Lab | `progressive.py`, `AUDIT_COVERAGE.md`; `dd83dc3`, `0229e99` |
| 7 | deepseek | RET-002 | G | Parcialmente implementada | Ventanas de código y VEC_CODE_TERMS en Lab. AST/LSP pendiente. |
| 8 | deepseek | MEM-001 | H | Implementada | Marcas locales por ID y borrado recuperable. tests/test_tombstones.py y tests/test_journal.py. |
| 9 | deepseek | SEC-001 | H | Implementada | `journal.py` replay validado y sin ejecución arbitraria; 23/23 posiciones; `4e235f3`, `f867c72` |
| 10 | deepseek | ORCH-001 | D | Parcialmente implementada | `success_orchestrator.py` (corrección de `_build_tree`); `c53eee4`; consolidación final en `AUDIT_LAB_FINAL.md` |
| 11 | deepseek | UX-001 | I | Implementada | `doctor.py`, `settings.py`, `vec2context doctor`; `087afaa` |
| 12 | deepseek | EVAL-001 | J | Parcialmente implementada | `benchmarks/lab_recheck.py`, `coverage_eval.py`, `generalization.py`; faltan repos reales multi-sesión |
| 13 | deepseek | EVAL-002 | J | Aplazada | Hipótesis 10×100×10×8 depende de cómputo/repos externos |
| 14 | deepseek | EXP-001 | K | Parcialmente implementada | Intervalos opcionales validados con 5000 notas. Falta consulta bitemporal arbitraria. |
| 15 | deepseek | EXP-002 | G | Aplazada | Compilador determinista completo pendiente de aislar factores G |
| 16 | deepseek | ARCH-002 | D | Duplicada / cubierta | Cubierta por `deepseek ORCH-001` y `muse ORCH-001` |
| 17 | gemini | CTX-001 | A | Implementada | select_success acepta context_format sin inferirlo por familia. tests/test_orchestrator.py. |
| 18 | gemini | PERF-001 | F | Duplicada / cubierta | Cubierta por `deepseek PERF-001` (`VEC_TRACK_USAGE=sidecar`) |
| 19 | gemini | RET-001 | A | Implementada | `api.py:625` conserva `d.content` completo en L0; `tests/test_orchestrator.py`; `96bd558` |
| 20 | gemini | PERF-002 | A | Implementada | Escape TOON y contabilidad incremental UTF-8 en `progressive.py` y `representation.py`; `AUDIT_GENERALIZATION.md` |
| 21 | gemini | PERF-003 | D | Parcialmente implementada | Árbol corregido en c53eee4. Se retiró el exportador sin consumidores. Persistencia aplazada. |
| 22 | gemini | RET-002 | G | Parcialmente implementada | Abstención progresiva disponible. Falta calibración semántica con E5. |
| 23 | gemini | EVAL-001 | J | Parcialmente implementada | Benchmarks JSON estructurados; faltan trazas sanitizadas multiarchivo externas |
| 24 | gemini | ARCH-001 | I | Implementada | `vec2context/settings.py` (registro tipado dinámico de 27 variables `VEC_*` integrado en `doctor.py`); `tests/test_settings.py` |
| 25 | gemini | RET-003 | G | Experimental en Lab | `relations.py`, `VEC_RELATION_DEPTH=0..3` |
| 26 | gemini | SEC-001 | H | Parcialmente implementada | Anclas de archivo, commit y valor. Falta revisión contextual de rangos de líneas. |
| 27 | gemini | CTX-002 | E | Experimental en Lab | `doctor.py` expone `catalog_bytes`; `benchmarks/token_calibration.py`; `087afaa`, `bc2f69b` |
| 28 | gemini | PERF-004 | L | Experimental en Lab | `experimental_vectors.py` (`VEC_VECTOR_BACKEND=hnsw\|hnsw-int8`) |
| 29 | gemini | MEM-001 | K | Implementada | `valid_from`, `valid_until`, `status="superseded"` en `store.py`, `api.py`; `fe3be94`, `c8d4e78` |
| 30 | gemini | ARCH-002 | F | Aplazada | Separar ONNX de `LOCK_EX` y `LOCK_SH` requiere perfilado multi-proceso con E5 |
| 31 | gemini | EXP-001 | G | Aplazada | Compilación consciente de restricciones tras aislar factores de cobertura |
| 32 | gemini | EXP-002 | G | Aplazada | EVR y puente LSP/RepoMap externo |
| 33 | hy4 | CTX-001 | C | Implementada | `budget_client.py`, `api.py` (`context_budget_sync` con revisión); `6b199ea` |
| 34 | hy4 | SEC-001 | H | Implementada | `store.screen()` y políticas `evidence_policy.py` separadas de búsqueda |
| 35 | hy4 | CTX-002 | G | Experimental en Lab | `AUDIT_COVERAGE.md` (cobertura de evidencia y parada) |
| 36 | hy4 | CTX-003 | L | Aplazada | Prefetch/working-set predictivo aplazado |
| 37 | hy4 | SEC-002 | H | Implementada | TTL de anclas, revalidación y `VEC_EVIDENCE_POLICY=strict`; `d07d62a` |
| 38 | hy4 | PERF-001 | F | Experimental en Lab | `VEC_INDEX_MANIFEST=1` (`store.py`); `e8a49b3` |
| 39 | hy4 | PERF-002 | F | Aplazada | Almacenamiento append-only separado de revisiones |
| 40 | hy4 | ARCH-001 | B | Parcialmente implementada | `orchestrator.py` + `host_context.py` + `preventive.py` |
| 41 | hy4 | ARCH-002 | B | Implementada | Núcleo puro (`scope.py`, `consolidation.py`, `settings.py`, `doctor.py`) + adaptadores CLI/MCP delgados |
| 42 | hy4 | RET-001 | G | Experimental en Lab | `AUDIT_COVERAGE.md`; `dd83dc3` |
| 43 | hy4 | RET-002 | G | Parcialmente implementada | Ventanas y segmentación opcional de identificadores. Falta validación con repositorios independientes. |
| 44 | hy4 | RET-003 | L | Aplazada | Reranking local adicional sin cuello demostrado |
| 45 | hy4 | RET-004 | G | Experimental en Lab | VEC_CODE_TERMS=1 y benchmarks/code_identifiers.py. Aumenta el coste medio en F. |
| 46 | hy4 | MEM-001 | K | Implementada | `vec2context/scope.py`, `store.py`, `conflicts.py`, `api.py`; `tests/test_scope_exceptions.py` |
| 47 | hy4 | MEM-002 | K | Implementada | `vec2context/consolidation.py` + `vec2context review-queue`; `tests/test_consolidation.py` |
| 48 | hy4 | MEM-003 | K | Implementada | Clasificación `is_failure_memory` y separación en `consolidation.py`; `tests/test_consolidation.py` |
| 49 | hy4 | EVAL-001 | E | Bloqueada externamente | Requiere API/cliente real que reporte tokens facturados |
| 50 | hy4 | EVAL-002 | J | Bloqueada externamente | Requiere repositorios y sesiones reales multi-sesión |
| 51 | hy4 | UX-001 | I | Duplicada / cubierta | Cubierta por `deepseek UX-001` y `mimo UX-001` (`doctor.py`) |
| 52 | mimo | ARCH-001 | B | Implementada | `priority_complete` en `compaction.py`, `api.py`, `profiles.py`; `96bd558` |
| 53 | mimo | ARCH-002 | D | Implementada | Retirado save_model_state. El entrenamiento sigue en memoria, sin persistencia compartida. |
| 54 | mimo | ARCH-003 | C | Parcialmente implementada | `TimeoutError("Memoria ocupada")` en `store.py`; lectores paralelos `LOCK_SH` aplazados |
| 55 | mimo | ARCH-004 | F | Duplicada / cubierta | Cubierta por `deepseek PERF-002` (`VEC_INDEX_MANIFEST=1`) |
| 56 | mimo | PERF-001 | D | Implementada | Suma de cuadrados precalculada por nodo en `success_orchestrator.py`; `c53eee4` |
| 57 | mimo | PERF-002 | J | Implementada | benchmarks/gate.py en validation.yml sobre hash y recuperación progresiva. |
| 58 | mimo | RET-001 | E | Experimental en Lab | `count_history` opcional en `orchestrator.py` y `host_context.py`; `bc2f69b` |
| 59 | mimo | RET-002 | J | Parcialmente implementada | `benchmarks/generalization_report.py` (Wilson/percentiles); faltan particiones externas |
| 60 | mimo | CTX-001 | B | Implementada | include_remaining en context_retrieve y context_resume. 14 comparaciones en benchmarks/remaining.py. |
| 61 | mimo | CTX-002 | C | Bloqueada externamente | Requiere validación end-to-end interactiva de compactación en clientes reales |
| 62 | mimo | EVAL-001 | J | Parcialmente implementada | `benchmarks/coverage_eval.py`, `benchmarks/adaptive_eval.py` |
| 63 | mimo | EVAL-002 | J | Parcialmente implementada | Umbrales de regresión en CI. La promoción sigue requiriendo datos independientes. |
| 64 | mimo | SEC-001 | H | Implementada | tests/test_fuzz_parsers.py con semillas fijas y mutaciones del diario, además de benchmarks/journal.py. |
| 65 | mimo | UX-001 | I | Implementada | `vec2context doctor` (`doctor.py`); `087afaa` |
| 66 | mimo | SIM-001 | L | Aplazada | Poda diferida hasta finalizar `LAB_RECHECK.md` (regla de `AGENTS.md`) |
| 67 | mimo | MEM-001 | K | Implementada | `build_review_queue` en `consolidation.py` + `vec2context review-queue` |
| 68 | mimo | EXP-001 | J | Parcialmente implementada | `AUDIT_COVERAGE.md` mide evidencia efectivamente entregada |
| 69 | mimo | EXP-002 | L | Duplicada / cubierta | `skill_discover` / `skill_generate` ya exigen ≥2 fuentes verificadas (`d07d62a`) |
| 70 | mimo | EXP-003 | H | Implementada | Anclas locales `evidence_policy.py` con detección de cambios y caducidad |
| 71 | muse | PERF-001 | E | Duplicada / cubierta | Cubierta por `mimo RET-001` (`count_history`) |
| 72 | muse | ARCH-001 | B | Parcialmente implementada | Lógica extraída en `scope.py`, `consolidation.py`, `settings.py`, `doctor.py`, `journal.py` |
| 73 | muse | ORCH-001 | D | Duplicada / cubierta | Cubierta por `deepseek ORCH-001` y `mimo SIM-001` |
| 74 | muse | EVAL-001 | J | Bloqueada externamente | Requiere repositorios held-out multi-sesión reales |
| 75 | muse | RET-001 | G | Experimental en Lab | `AUDIT_COVERAGE.md` |
| 76 | muse | CTX-001 | G | Experimental en Lab | `preventive.py` + `doctor.py` |
| 77 | muse | SEC-001 | H | Implementada | L0 preservado + procedencia + anti-autoverificación en `consolidation.py` y `evidence_policy.py` |
| 78 | muse | REP-001 | A | Parcialmente implementada | El host puede elegir context_format. Calibración por sonda pendiente. |
| 79 | muse | MEM-001 | K | Duplicada / cubierta | Cubierta por `gemini MEM-001` (`valid_from`, `valid_until`, `superseded`) |
| 80 | muse | RET-003 | G | Duplicada / cubierta | Cubierta por `hy4 RET-004` y `gemini EXP-002` |
| 81 | muse | UX-001 | I | Duplicada / cubierta | Cubierta por `mimo UX-001` (`doctor.py`) |
| 82 | muse | PERF-002 | F | Duplicada / cubierta | Cubierta por `deepseek PERF-002` (`VEC_INDEX_MANIFEST=1`) |
| 83 | muse | RET-002 | G | Parcialmente implementada | Ventanas y posición de fragmentos corregidas. Falta agregar por cobertura entre ventanas. |
| 84 | muse | MEM-002 | K | Implementada | `Vault` aísla por `(uid, project)`; `scope.py` prohíbe claves de aislamiento |
| 85 | muse | PERF-003 | F | Aplazada | Snapshots WAL de solo lectura para servidor persistente |
| 86 | muse | EXP-001 | L | Duplicada / cubierta | Cubierta por `hy4 CTX-003` |
| 87 | copilot | ARCH-001 | B | Duplicada / cubierta | Cubierta por `hy4 ARCH-001` |
| 88 | copilot | RET-001 | G | Duplicada / cubierta | Cubierta por `hy4 RET-001` (`AUDIT_COVERAGE.md`) |
| 89 | copilot | MEM-001 | K | Duplicada / cubierta | Cubierta por `hy4 MEM-001` y `gemini MEM-001` |
| 90 | copilot | CTX-001 | A | Duplicada / cubierta | Cubierta por `deepseek CTX-002` |
| 91 | copilot | SEC-001 | H | Experimental en Lab | `evidence_policy.py` (`Review.state`) |
| 92 | copilot | PERF-001 | F | Experimental en Lab | `VEC_INDEX_MANIFEST=1` y contabilidad UTF-8 incremental en `progressive.py` |
| 93 | copilot | PERF-002 | F | Parcialmente implementada | Eventos y caché de registros. Una caché persistente de consultas requeriría invalidación adicional. |
| 94 | copilot | RET-002 | G | Experimental en Lab | Abstención por contradicción y `VEC_EVIDENCE_POLICY=strict` |
| 95 | copilot | SEC-002 | H | Implementada | Avisos `"Datos sin autoridad"`, `screen()`, canales separados host/modelo |
| 96 | copilot | ARCH-002 | B | Duplicada / cubierta | Cubierta por `hy4 ARCH-002` |
| 97 | copilot | MEM-002 | K | Implementada | `status="obsolete"|"superseded"`, reactivación explícita (`fe3be94`) y `valid_until` (`c8d4e78`) |
| 98 | copilot | CTX-002 | G | Duplicada / cubierta | Cubierta por `hy4 CTX-002` |
| 99 | copilot | EVAL-001 | J | Duplicada / cubierta | Cubierta por `hy4 EVAL-002` |
| 100 | copilot | EXP-001 | L | Duplicada / cubierta | Cubierta por `hy4 CTX-003` |
| 101 | copilot | EXP-002 | G | Descartada | Parada léxica temprana descartada para el host (bajó excepciones de 2/4 a 0/4 en `AUDIT_COVERAGE.md`); conservada como control de Lab |
| 102 | copilot | EXP-003 | G | Duplicada / cubierta | Cubierta por `deepseek EXP-002` |
