# Optimización conservadora de Vec2context 0.2.0

Este documento registra la **fase 1 histórica**. Véase [la fase 2](PERFORMANCE_RECORD_CACHE.md) para la caché de registros añadida posteriormente.

Base: `47d1d66d52cd2fbc1120982112e5513874e78b07552f5f52b66675fb4ec2988e` (`main`).

## Cambios

- `store.py`: se conserva la validación y la reconciliación completa al abrir la bóveda bajo `flock`. Al cerrar, sólo se reconcilian los identificadores afectados por `save`/`remove`. Una lectura pura ya no hace un segundo recorrido. Las ediciones externas se detectan en la siguiente apertura y las transacciones interrumpidas se reparan desde Markdown. La segunda reconciliación pasa de O(N) registros a O(K) registros afectados (más búsquedas del índice y ordenación de K claves). No se introduce una caché de datos privados ni se altera el formato persistente.
- `api.py`: se normaliza y tokeniza la nota entrante una sola vez. Si coincide exactamente el contenido, o no puede aplicar Jaccard (hasta 12 términos únicos o título igual), se evita tokenizar la nota anterior. El denominador de Jaccard se obtiene de los tamaños de los conjuntos y la intersección, sin construir la unión. Se conserva la comparación estricta >0,94, la prioridad de contradicciones y el cálculo de valor. La búsqueda de duplicados sigue siendo lineal en el número de notas, no logarítmica.
- `retrieval.py`: una expresión regular precompilada por consulta busca la primera coincidencia de cualquier término; se conserva el desplazamiento original. El presupuesto JSON lleva una cuenta incremental exacta de bytes UTF-8 (incluidos corchetes y separadores) y deja de serializar toda la lista por candidato. Para K tarjetas de tamaño similar, esa parte pasa de O(K²) a O(K). Se elimina la unión temporal de conjuntos para la deduplicación F y se generan ventanas de embeddings en lotes de ocho con un iterador, sin materializar todas las ventanas. Aún se retienen los documentos pendientes y una ventana larga puede ocupar memoria en el tokenizador.
- Sin cambios de pesos, umbrales, vectores, RRF, esquema MCP, dependencias, autoridad de Markdown, política de permisos ni formato del índice.

## Resultados locales (medidos, no proyecciones)

AMD EPYC 9V74, Python 3.13.5, SQLite 3.46.1, Pydantic 2.13.5. Mediana de cinco mediciones después de un calentamiento, excepto búsqueda BM25 (15 mediciones). Mismo corpus sintético para las dos versiones. Los archivos originales de `api.py`, `store.py` y `retrieval.py` se reconstruyeron desde GitHub y se verificaron contra sus hashes Git SHA-256.

| Caso | Base ms | Optimización ms | Aceleración | Reducción de latencia |
|---|---:|---:|---:|---:|
| Duplicados, 1.000 notas, entrante de 5 términos | 34.100 | 1.463 | 23.31× | 95.71% |
| Duplicados, 1.000 notas, entrante de 50 términos | 79.368 | 31.193 | 2.54× | 60.70% |
| Apertura/lectura, 500 notas | 65.604 | 55.621 | 1.18× | 15.22% |
| Actualizar contador de uso, 500 notas | 68.960 | 53.707 | 1.28× | 22.12% |
| Búsqueda BM25, 200 notas largas, 25 tarjetas | 27.682 | 5.758 | 4.81× | 79.20% |

Los dos casos de duplicados son microbenchmarks de la fase de comparación, no de toda la API de escritura. La apertura incluye lectura y validación de Markdown y SQLite; la búsqueda BM25 no calcula coseno. No extrapolar estos números a E5, al equipo del usuario o a toda la aplicación. No se midió RSS ni latencia p95 en este ensayo.

## Equivalencia y regresión

El script `benchmarks/compare_optimization.py` coteja listas completas (ID, título, resumen, nivel y orden) sobre `programming.tsv` (24 consultas positivas y 5 negativas). Modos B–F, presupuesto predeterminado y nueve presupuestos adicionales, cinco filtros de nivel, límite alternativo 5. Resultado: 6.670 comparaciones, todas iguales. El modo F conserva Recall@10 91,67%, MRR 0,9167, nDCG 0,9167, abstención 80%, extracción 91,67% y media 70,90 tokens estimados. No es una evaluación independiente de calidad generativa.

Pruebas locales con `test_memory.py`, `test_retrieval.py` y las cuatro pruebas nuevas: base 38 aprobadas, optimización 42 aprobadas, dos omitidas (E5) y una excluida (MCP STDIO) en ambas. Las pruebas nuevas cubren equivalencia de duplicados, actualizaciones/bajas y recuperación tras interrupción, Unicode y presupuesto exacto, y generación acotada de lotes.

**Limitación importante:** el entorno no tiene acceso a Internet desde la terminal ni dispone de `sqlite-vec`, `mcp`, `ruff`, E5 o los clientes. Se utilizó un sustituto temporal de `sqlite-vec` que serializa float32 y registra una función de coseno NumPy sobre SQLite real; no se incorpora al parche. La comparación vectorial valida comportamiento con ese sustituto, no rendimiento ni paridad numérica del motor C real. El modo B sí usa FTS5 real. Falta ejecutar la suite completa nativa, `ruff`, `benchmarks/run.py`, E5 y LongMemEval. No publicar a `main` sin esas verificaciones. No se utilizaron datos personales en las pruebas.

## Reproducción nativa

Desde la rama con el parche aplicado:

```sh
uv sync --locked --extra dense
.venv/bin/ruff check .
.venv/bin/pytest -q
git worktree add --detach ../vec2context-base 47d1d66d52cd2fbc1120982112e5513874e78b07552f5f52b66675fb4ec2988e
PYTHONPATH=../vec2context-base .venv/bin/python benchmarks/optimization.py
PYTHONPATH=. .venv/bin/python benchmarks/optimization.py
PYTHONPATH=. .venv/bin/python benchmarks/compare_optimization.py ../vec2context-base
PYTHONPATH=../vec2context-base .venv/bin/python ../vec2context-base/benchmarks/run.py
PYTHONPATH=. .venv/bin/python benchmarks/run.py
```

Para E5, seguir las instrucciones de `BENCHMARKS.md` para descargar los pesos y fijar `VEC_E5_DIR`, luego repetir `benchmarks/run.py` y `benchmarks/workflow.py` en ambas versiones con el mismo corpus; no comparar tiempos de máquinas distintas. La prueba `compare_optimization.py` está destinada al modo hash y desactiva explícitamente E5. Los benchmarks de componentes crean bóvedas temporales.

## Siguientes experimentos (no implementados)

1. Medir 100, 1.000, 10.000 y 100.000 notas con tamaños realistas y separar lectura/validación Markdown, hashing, BM25, coseno, serialización, inferencia y espera por flock. Usar p50/p95/p99, RSS, espacio en disco y precisión; reportar regresiones. El escaneo de archivos sigue siendo O(N) incluso en una consulta vacía.
2. Experimentar con manifiesto persistente por archivo (metadatos + digest y verificación segura; no confiar sólo en mtime/tamaño), de modo que el trabajo de validación se limite a cambios bajo un modelo de confianza explícito. Conservar detección de modificaciones externas, corrupción y aislamiento. Medir también el coste de memoria.
3. Para búsqueda con filtro `level`, comparar consultas SQL especializadas e índice `(level,id,offset)` frente a la condición OR actual. Medir indexación, disco y desempates; no añadir el índice sin evidencia. La búsqueda exacta general sigue siendo O(W·D) para W ventanas de dimensión D.
4. Comparar ANN HNSW o IVF con búsqueda exacta, sólo si el corpus justifica la infraestructura: recall contra vecinos exactos, recall/nDCG de tareas, borrado, reconstrucción, filtros, RAM y latencia. HNSW no garantiza O(log N) en el peor caso. Mantener el backend exacto como referencia y para corpus pequeños. No limitar el vector a candidatos BM25 sin medir la pérdida de recuperación semántica entre idiomas.
5. Evaluar índices de ventanas léxicas (FTS5 por fragmento), y una política de agrupación por nota, para reducir las latencias de notas largas sin perder contexto. Comparar también lotes E5 por longitud y ventanas adaptativas. Verificar las métricas en una partición independiente de LongMemEval, y no ajustar con los casos de prueba finales.
6. Probar una estrategia de duplicados con índice invertido por término o prefiltro de longitud matemáticamente seguro antes de Jaccard. Evitar MinHash/LSH como único criterio porque podría omitir duplicados. Mantener la detección conservadora de contradicciones y pruebas de falsos positivos.
7. Pruebas de calidad a nivel de agente: respuestas con y sin memoria, consumo completo de tokens (incluidas llamadas y notas completas), tareas multisesión, abstención y procedencia. Recuperar 91,67% de notas no demuestra 91,67% de exactitud generativa.

## Estado de publicación

GitHub permitió leer el proyecto, pero rechazó tanto crear un árbol Git como crear una rama, con HTTP 403 `Resource not accessible by integration`. No se creó ningún commit remoto ni se modificó `main`. Se entrega un parche aplicable para revisión y publicación desde un checkout con permisos de escritura.
