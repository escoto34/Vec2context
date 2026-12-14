# Fase 3: algoritmos y evaluación experimental

Base remota: `47d1d66d52cd2fbc1120982112e5513874e78b07552f5f52b66675fb4ec2988e`. Este cambio se acumula sobre las fases 1 y 2. No cambia el contrato de la CLI/MCP ni añade dependencias obligatorias. Markdown sigue siendo la autoridad.

## Cambios activos

- `dedup.py`: índice invertido de prefijos de conjuntos de términos. Para Jaccard > 0,94, la intersección debe superar 0,94 veces el tamaño de cada conjunto. Ordenar términos globalmente y conservar un prefijo de longitud `n - floor(0.94*n) + 1` es una cota conservadora: todo par que supere el umbral comparte al menos un término en sus prefijos. Se filtra también por razón de tamaños. Se incluyen candidatos por hash de cuerpo normalizado, título y ámbito de política independientemente del prefijo. Cada candidato se verifica con el comparador exacto y se conserva el orden anterior. Los índices de postings son efímeros; la caché de registros guarda características sólo para notas ya validadas. Se aplica automáticamente únicamente en un proceso caliente con 128 o más notas que caben completamente en la caché y más de 12 términos entrantes. La primera construcción caliente tiene coste adicional. `VEC_DUPLICATE_INDEX=0` desactiva esta ruta; la CLI fría conserva el recorrido anterior. No es una garantía de coste sublineal total: construir postings y abrir el ámbito siguen siendo lineales.
- `retrieval.py`: se agrupan tarjetas candidatas en una consulta SQL; se omite la optimización FTS antigua al borrar IDs inexistentes; el digest representa los límites de campos en JSON, evitando colisiones por concatenación de nuevas líneas. El hash agrega trigramas antes de calcular BLAKE2s y representa términos de un carácter (por ejemplo C y R), antes omitidos. La huella pasa a `hash-v2` / `e5-v3`; se reindexa automáticamente la primera vez. En E5, la huella y la caché del modelo detectan cambios de inodo, tamaño, mtime y ctime. Mean pooling suma sólo tokens válidos, evita una matriz temporal y rechaza vectores no finitos o nulos. El modelo E5 real no pudo probarse aquí.
- `store.py`: apertura no bloqueante y sin seguimiento de enlaces del archivo `lock`; se rechazan archivos no regulares, evitando un bloqueo indefinido por FIFO antes del timeout de flock.

## Experimentos (no predeterminados)

- HNSW real con `catboost.hnsw`: `from vec2context.experimental_vectors import HNSWVectors`; instanciar `Index(db, vectors=HNSWVectors(db, quantized=False))` en una conexión duradera, aislada de escrituras concurrentes. `quantized=True` usa escala INT8 global en los vectores y escala independiente en cada consulta. Se conservan blobs float32 autoritativos y se reordenan exactamente todos los fragmentos de cada ID candidato. Para colecciones pequeñas, transacciones activas o candidatos insuficientes se usa SQLite exacto. El grafo se invalida al escribir y ante cambios de `data_version`. No se persiste ni se habilita en el Vault que abre conexión por operación: reconstruirlo en cada consulta sería contraproducente. CatBoost es opcional; no se altera `uv.lock`. La prueba local usó CatBoost 1.2.8. Se requiere un benchmark representativo con el modelo real, escrituras concurrentes bajo el bloqueo de ámbito y un diseño de ciclo de vida antes de activarlo en MCP.
- Enrutamiento temático: `from vec2context.experimental_routing import search_routed`; `items, route = search_routed(index, query)`. Se busca en etiquetas/entidades y se restringen los IDs al grupo de mayor cobertura si dos términos coinciden. Si faltan señales, hay más de 800 candidatos o no aparecen resultados, se usa búsqueda global. Puede perder evidencias sin etiquetar aun con resultados; no se activa por defecto.
- Fragmentación E5 adaptativa: `VEC_WINDOW_POLICY=markdown` antes de arrancar el cliente. Prefiere límites de párrafos/encabezados entre 192 y 256 tokens, conserva 32 de solapamiento, no deja huecos; las notas cortas siguen completas. Predeterminado `fixed`. Cambiar política cambia huella y reconstruye el índice; no modificar variables ni archivos de modelo mientras funciona el cliente. Se probó la geometría de ventanas con offsets sintéticos, no recuperación semántica real.
- Evaluación generativa: `PYTHONPATH=. .venv/bin/python benchmarks/generative.py prepare /tmp/vec-reader` produce 87 prompts (29 preguntas × 3 métodos: full, hybrid, none) y etiquetas separadas. Ejecutar cada prompt con una sesión independiente y el mismo modelo/versión; guardar JSONL con `id` y `answer`, sin compartir etiquetas con el lector. `PYTHONPATH=. .venv/bin/python benchmarks/generative.py score /tmp/vec-reader/labels.jsonl /tmp/vec-reader/answers.jsonl` calcula exactitud, abstención y tokens de contexto. No se ejecutó un lector LLM real; se validó el evaluador con datos de prueba. Este corpus es de desarrollo, no de generalización.

## Resultados medidos

Python 3.13.5, SQLite 3.46.1, NumPy 2.3.5, CatBoost 1.2.8. Las pruebas de índice usan FTS5 real y un sustituto de coseno NumPy temporal (fuera del parche), no sqlite-vec nativo. HNSW sí ejecuta CatBoost nativo, con vectores sintéticos agrupados de 384 dimensiones, 100 consultas, 80 candidatos, ef=128 y reranking NumPy exacto a 10. No representa toda la latencia de la API ni la calidad semántica de E5. Latencias medianas.

| Componente | Referencia | Nuevo | Observación |
|---|---:|---:|---|
| Duplicados 2000 notas, scan vs postings calientes | 111.45 ms | 9.05 ms | 12.32×, 103 candidatos; excluye apertura |
| Duplicados 2000 notas, construcción fría | 111.45 ms | 300.23 ms | 2.69× más lenta; coste de preparación |
| Mean pooling 8×512×384 | 0.6600 ms | 0.1238 ms | 5.33×; 6 MiB de tensor temporal evitado; diferencia máxima 0 |
| Routing temático 1000 notas etiquetadas sintéticas | 10.77 ms | 1.84 ms | 5.85×; Recall 100% en ambos, prueba favorable al routing |

| Corpus | Exacto p50 | HNSW f32 p50 / Recall@10 | HNSW INT8 p50 / Recall@10 |
|---|---:|---:|---:|
| 5000 | 0.173 ms | 0.240 ms / 98.4% | 0.191 ms / 98.5% |
| 20000 | 2.663 ms | 0.318 ms / 95.5% | 0.235 ms / 93.7% |

Construcción a 20000: 3884 ms (f32), 2395 ms (INT8). Payload vectorial del grafo: 30.72 MB f32 vs 7.68 MB INT8, 75% menos. No incluye grafo, objetos, temporales ni SQLite; mantener los float32 para reranking impide afirmar 75% menos RAM total o disco. En corpus pequeños exacto gana; ANN sacrifica recall y tiene coste de construcción. Las cifras no justifican habilitarlo automáticamente.

Se obtuvieron 6670 salidas completas idénticas respecto a la base original en `compare_optimization.py` (modos B–F, presupuestos y niveles; corpus de programación). El modo F conserva Recall@10 91.67%, MRR/nDCG 0.9167, abstención 80%, exactitud extractiva 91.67% y 70.90 tokens estimados. Este ensayo no incluye E5. La corrección del hash de un carácter puede cambiar resultados en otros corpus. 73 tests aprobados (38 base y 35 nuevos acumulados), 2 E5 omitidos y 1 MCP STDIO deseleccionado. Los tests de hooks originales no estaban en la copia local reconstruida. Ruff y `uv sync --locked --extra dense` no pudieron ejecutarse con dependencias nativas en el entorno sin acceso de red. La repetición de la comparación de bóveda completa de fase 3 agotó el tiempo antes de producir cifras; no se reporta como válida.

## Reproducción

```bash
uv sync --locked --extra dense
.venv/bin/ruff check .
.venv/bin/pytest -q
PYTHONPATH=. .venv/bin/python benchmarks/run.py
PYTHONPATH=. .venv/bin/python benchmarks/compare_optimization.py /ruta/a/base
# Opcional: instala CatBoost únicamente para evaluación experimental.
uv pip install --python .venv/bin/python catboost==1.2.8
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. .venv/bin/python benchmarks/advanced.py --notes 5000
OPENBLAS_NUM_THREADS=1 PYTHONPATH=. .venv/bin/python benchmarks/advanced.py --notes 20000
```

Para E5, seguir `BENCHMARKS.md` y repetir `benchmarks/run.py`/`benchmarks/late.py` y LongMemEval con `fixed` y `markdown`. Se añadió CI para pruebas nativas, y ejecución E5 opcional manual mediante `workflow_dispatch`. CI no se ejecutó porque GitHub devolvió HTTP 403 al intentar crear una rama. La publicación y la evaluación nativa siguen bloqueadas, no se alteró `main`.
