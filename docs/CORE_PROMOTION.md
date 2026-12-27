# Decisiones de promoción Core vs Lab

Basadas en [AUDIT_LAB_FINAL.md](audits/AUDIT_LAB_FINAL.md), [AUDIT_GENERALIZATION.md](audits/AUDIT_GENERALIZATION.md), [AUDIT_COVERAGE.md](audits/AUDIT_COVERAGE.md), [AUDIT_MANIFEST.md](audits/AUDIT_MANIFEST.md), [AUDIT_USAGE.md](audits/AUDIT_USAGE.md) y [REVIEW_IMPLEMENTATION_MATRIX.md](REVIEW_IMPLEMENTATION_MATRIX.md).

## 1. Promovido / consolidado en Core (activo por defecto)

| Componente | Justificación |
|---|---|
| Preservación completa de reglas L0 (`api.py`) | Elimina el corte silencioso a 240 caracteres sin degradar `benchmarks/run.py` ni `progressive_eval`. |
| Indicador estructurado `priority_complete` y `telemetry_available` (`api.py`, `compaction.py`, `profiles.py`) | Elimina contratos frágiles por redacción en español y evita restauraciones incompletas. |
| Recuperación transaccional del journal (`journal.py`) | 23/23 posiciones de interrupción y conflicto externo superadas en `benchmarks.journal`. |
| Caché de registros acotada (`VEC_RECORD_CACHE=1`) | Reduce aperturas calientes de 11,66→0,79 ms (100 notas) y 54,73→2,26 ms (500 notas) preservando validación de seguridad. |
| Excepciones por ámbito semántico (`scope.py`, `Draft.scope` opcional) | Retrocompatible (omitido en Markdown cuando es `None`), separa ámbito semántico de aislamiento de `Vault`, elimina falsas contradicciones. |
| Consolidación semántica read-only y cola de revisión (`consolidation.py`, `vec2context review-queue`) | Determinista, sin LLM obligatorio, protección estricta anti-autoverificación, no infla los catálogos MCP. |
| Registro tipado de configuración (`settings.py`) y `vec2context doctor` | Centraliza 27 variables `VEC_*` con redacción de rutas privadas y validación sin abrir la bóveda. |
| Recuperación híbrida modo F (`retrieval.py`) | En `benchmarks/run.py`: recall 0,917, MRR 0,917, abstención 0,8 con 70,9 tokens (frente a 117,2 en B/D/E y 1580 en A). |

## 2. Permanece en Core como opción explícita / automática según condiciones

| Componente | Condición / motivo |
|---|---|
| `VEC_EVIDENCE_POLICY=strict` | Exige anclas locales mantenidas por el operador; útil en entornos regulados, pero requiere evaluar falsos rechazos en proyectos reales. |
| `VEC_FS_EVENTS=1` | Gran mejora en Linux (1,03–1,55 ms en sesión caliente), pero depende del extra opcional `events` (`inotify_simple`). |
| `VEC_TRACK_USAGE=sidecar` | Gran ahorro en notas con historiales largos (36,89→6,84 ms, 5,59 MiB→525 B), pero encarece el escaneo con muchos archivos pequeños (1,21→2,50 ms). |
| `valid_from` / `valid_until` | Opt-in por nota; no penaliza bóvedas sin fechas y ya está integrado en índice, lecturas, relaciones y checkpoints. |

## 3. Permanece en Lab (sin evidencia suficiente aún para promoción)

| Componente | Motivo para mantener en Lab |
|---|---|
| `VEC_INDEX_MANIFEST=1` | Mejora en frío sin caché (213,9→197,1 ms en 2000 notas), pero añade bytes en SQLite y no fue el más rápido junto con eventos. |
| Recuperación progresiva y cobertura de evidencia (`progressive.py`) | Prometedora en `coding_lab` y pilotos Ollama, pero falta validación en repositorios externos multi-sesión. |
| Formatos TOON y declarativo (`representation.py`) | Ganancias específicas por familia en tareas sintéticas; sin evidencia de superioridad universal frente a JSON. |
| Selectores aprendidos (`success_orchestrator.py`: árbol, GBDT, LinUCB, Pareto) | `_build_tree` ya está corregido, pero faltan trazas reales con recompensas fuera de muestra. |
| `VEC_RELATION_DEPTH=1..3` | Útil para dependencias explícitas, pero requiere evaluar ruido/presupuesto en grafos reales densos. |
| `VEC_VECTOR_BACKEND=hnsw\|hnsw-int8` | Útil a gran escala; para bóvedas pequeñas la búsqueda exacta mantiene recall perfecto sin coste extra. |
| `count_history` / calibración estadística de tokens | `count_history` admite 33/36 historiales conocidos, pero la tasa ajustada aumentó el MAE en los 3 modelos Ollama (`AUDIT_GENERALIZATION.md`). |

## 4. Descartado para el host (conservado como control de laboratorio)

| Componente | Evidencia |
|---|---|
| Parada léxica temprana (`coverage_eval --lexical`) | En 48 inferencias con Gemma bajó aciertos de 8/12 a 6/12 y excepciones de 2/4 a 0/4 ([AUDIT_COVERAGE.md](audits/AUDIT_COVERAGE.md)). No se expone en el host. |

## Reevaluación posterior a 8922197

La [revisión de las 36 propuestas](audits/AUDIT_RECHECK_36.md) ratifica el uso
opcional de eventos, contadores auxiliares y vigencia. Se añade el indicador
de presupuesto por petición en perfiles estándar y avanzado. No cambia
ningún valor predeterminado. Se mantienen en Lab el manifiesto, la caché
grande, ANN, la segmentación de identificadores, MMR y las políticas de
cobertura. Las mejoras dependen del corpus o de la frecuencia de cambios.
