# Auditoría final de Lab

Ejecución consolidada de `benchmarks.lab_recheck` tras completar o resolver explícitamente las propuestas de [REVIEW_SYNTHESIS.md](../REVIEW_SYNTHESIS.md) y registrar las 102 entradas en [REVIEW_IMPLEMENTATION_MATRIX.md](../REVIEW_IMPLEMENTATION_MATRIX.md).

Datos brutos reproducibles: [benchmarks/audit-lab-final.json](../../benchmarks/audit-lab-final.json).

## Entorno de medición

- Hardware: Intel Core i7-10850H (12 hilos), 30 GiB RAM, NVIDIA Quadro T1000 (4 GiB VRAM).
- Software: Linux, Python 3.12.13, SQLite 3.53.1, `.venv` con `--extra dense`.
- Aislamiento: `VEC_HOME` temporal privado por suite; variables `VEC_*` heredadas limpiadas.

## Resultados por suite

| Suite | Estado | Métricas clave observadas |
|---|---|---|
| `journal` | **measured** | 8/8 `before`, 8/8 `after`, 7/7 `external` (0 fallos en 23 posiciones) |
| `usage` | **measured** | Historial 250 revisiones repetido: Markdown 36,89 ms (5,59 MiB); escaneo 500 notas: 1,21 ms sin auxiliares vs 2,50 ms con 500 auxiliares |
| `record_cache` | **measured** | 100 notas: fría 11,66 ms → caliente 0,79 ms; 500 notas: fría 54,73 ms → caliente 2,26 ms |
| `manifest` | **blocked** | Requiere extra `events` (`inotify_simple`); medido previamente en [AUDIT_MANIFEST.md](AUDIT_MANIFEST.md) |
| `validity` | **blocked** | Requiere extra `events` (`inotify_simple`); medido previamente en [AUDIT_GENERALIZATION.md](AUDIT_GENERALIZATION.md#intervalos-de-vigencia). Se corrigió `lab_recheck.py` para reportarlo como `blocked` en vez de `failed`. |
| `run` | **measured** | Hash 24 docs / 29 consultas, pico 49,9 MiB. A: recall 0,417 (1580 tok); B/D/E: recall 0,917, MRR 0,917, abst. 0,8 (117,2 tok); C: recall 0,833, abst. 1,0 (59,6 tok); F: recall 0,917, MRR 0,917, abst. 0,8 (70,9 tok). Sin regresiones. |
| `progressive_eval` | **measured** | `core_single`: 87/100 ambos hechos, recall 0,93, precisión 0,87, L0 1,0, abst. 0,7, p50 44,86 ms, p95 47,98 ms |
| `coverage_eval` | **measured** | `coding_lab` baseline: 88/100 completos, recall 0,94, precisión 0,855, L0 1,0, 1,15 rondas, p50 1,79 ms, p95 46,35 ms |
| `adaptive_context` | **measured** | 100 fixtures sintéticos en 4 presupuestos; `room=0` retorna `none` en 100/100 en 0,002 ms |
| `context_budget` | **measured** | `legacy` 400 fichas / 121,5 ms; `normal` 400 fichas / 124,7 ms; `deduplicated` 4 fichas; `near_full` 24 fichas; `full` 0 fichas / 4,6 ms |
| `telemetry` | **measured** | `read` p50 0,017 ms; `publish` p50 4,88 ms; `stopped_full` p50 0,080 ms; `managed_budget_zero` p50 0,109 ms |
| `model_profiles` | **measured** | Completada sin fallos |
| `representation_eval` | **measured** | 10 casos; JSON `rank`/`dependency`: 854,6 bytes medios, 285,1 tokens proxy, retención de procedencia 1,0 |
| `policy_lab` / `policy_transfer` | **measured** | Completadas sin fallos |
| `advanced` / `compaction` | **pending** | Bloque ANN opcional (requiere `catboost==1.2.8` en entorno dedicado) |
| `e5` / `ollama` | **pending** | E5 requiere ruta local verificada; los pilotos generativos con Ollama (`coverage_eval`, `token_calibration`, `generalization`) conservan sus resultados históricos documentados en `AUDIT_COVERAGE.md` y `AUDIT_GENERALIZATION.md` |

## Cambios funcionales verificados en esta ronda

- **Excepciones por ámbito (`vec2context/scope.py`)**: 22/22 pruebas en `tests/test_scope_exceptions.py` (regla general + excepción, prod vs dev, frontend vs backend, versiones, `valid_from`/`valid_until` combinados, rechazo de claves de aislamiento, grant/update/export/import).
- **Consolidación semántica (`vec2context/consolidation.py`, `vec2context review-queue`)**: 5/5 pruebas en `tests/test_consolidation.py` (anti-autoverificación de inferencias repetidas, colapso de fuentes con hash compartido, separación de memorias de fallo, excepciones compatibles).
- **Registro tipado `VEC_*` (`vec2context/settings.py`)**: 2/2 pruebas en `tests/test_settings.py` + integración en `vec2context doctor` (9/9 en `tests/test_doctor.py`).

## Límites y pasos pendientes fuera de este entorno

1. Validación en proyectos externos reales multi-sesión y con múltiples desarrolladores.
2. Tokenizadores y telemetría real de clientes (Codex, Claude Code, Antigravity) para cerrar el grupo E.
3. Reejecución de `--suite ann` en un entorno aislado con CatBoost 1.2.8 y `--suite storage` con `--extra events`.
