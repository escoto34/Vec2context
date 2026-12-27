# Fase 2 — Caché incremental de registros Markdown

Base original: `47d1d66d52cd2fbc1120982112e5513874e78b07552f5f52b66675fb4ec2988e`. Esta fase se aplica sobre las optimizaciones de `PERFORMANCE_OPTIMIZATION.md`.

## Diseño y garantías

- Una única instantánea RAM por proceso, con un ámbito identificado por la ruta resuelta de la bóveda. Se toma y devuelve bajo un mutex, mientras `flock` conserva la exclusión por ámbito. Cambiar de ámbito descarta la instantánea anterior. No se persiste contenido adicional en SQLite ni en disco.
- Cada apertura sigue recorriendo las entradas del directorio y verificando las firmas de archivos Markdown (dispositivo, inodo, tamaño, mtime y ctime en nanosegundos). Se validan de nuevo las notas nuevas o modificadas. El escaneo sigue siendo O(N); se reduce la lectura, parseo, validación y hashing de notas sin cambios. No es una prueba criptográfica de igualdad de contenido: se asume el mismo modelo de confianza local y un sistema de archivos con metadatos fiables. No editar simultáneamente con el servidor.
- Los modelos Pydantic se copian profundamente antes de exponerlos al código que opera sobre la bóveda. Se evitan referencias compartidas a listas mutables. Las escrituras y bajas invalidan las entradas correspondientes. Los cambios de huella de backend fuerzan el cálculo de un hash de índice nuevo. Se sigue contrastando el manifiesto SQLite para detectar entradas ausentes, cambios y bajas.
- El límite es 4.096 notas y 16 MiB de tamaño agregado de sus archivos Markdown, **no** un límite exacto de consumo RAM. Se conserva temporalmente una copia de los modelos durante una apertura. Una operación fallida no publica la instantánea; `memory_reindex` fuerza validación completa. Una eliminación externa se refleja al volver a abrir el ámbito; el proceso puede conservar datos anteriormente leídos en RAM hasta entonces. No hay garantía de borrado físico en memoria. `VEC_RECORD_CACHE=0` desactiva esta caché y fuerza lectura y validación completa en cada apertura; reiniciar los clientes para cambiar esa opción.
- Se rechazan entradas Markdown no regulares (incluidas FIFO) y enlaces simbólicos. `screen()` evita normalización Unicode y análisis por carácter únicamente cuando la cadena es ASCII, donde NFKC es identidad y no existen caracteres Cf. Conserva las expresiones de exclusión, tratamiento de espacios y rechazo de NUL; el camino Unicode no cambia.
- Sin dependencias nuevas, ni cambios de formato, autoridad de Markdown, política de permisos, ranking, modelo, umbrales ni esquema de API.

## Benchmarks locales

Medianas: 9 mediciones por operación caliente o con caché desactivada; 5 aperturas frías (se desactiva y reactiva la caché antes de cada una, fuera de la medida). El corpus se prepara antes de medir. Cada caso usa la misma cantidad de registros sintéticos de tamaño breve. Python 3.13.5, SQLite 3.46.1, AMD EPYC 9V74. La búsqueda usa FTS5 real y sustituto local NumPy para el coseno de sqlite-vec; no mide rendimiento nativo ni E5. La preparación no incluye la sincronización física por archivo, pero `memory_get` sí realiza las escrituras reales del programa. Los resultados reflejan carga compartida y ruido; no hay p95, RSS ni evaluación de memoria generativa.

| Notas | Operación | Original ms | Fase 1 ms | Fase 2 ms |
|---:|---|---:|---:|---:|
|100|Apertura fría|12.153|10.666|9.865|
|100|Apertura caliente|11.634|10.654|1.861|
|100|Búsqueda|13.156|12.080|3.492|
|100|memory_get|14.311|12.629|3.305|
|100|Sin caché|13.169|11.047|8.466|
|500|Apertura fría|56.610|62.920|54.258|
|500|Apertura caliente|71.087|58.290|9.448|
|500|Búsqueda|70.664|54.645|15.032|
|500|memory_get|68.080|50.408|12.735|
|500|Sin caché|65.095|55.672|45.346|
|2000|Apertura fría|213.957|227.861|231.860|
|2000|Apertura caliente|224.946|229.972|43.979|
|2000|Búsqueda|242.954|212.812|61.042|
|2000|memory_get|231.752|200.053|44.516|
|2000|Sin caché|222.595|199.416|175.527|

La apertura fría de 2.000 notas empeora frente a la original (8,4%). La apertura caliente mejora 5,11× y la búsqueda 3,98×. El escaneo de metadatos y la búsqueda vectorial exacta conservan su crecimiento lineal. La caché se orienta al servidor persistente, no al arranque de un comando CLI aislado. No se ha medido su coste RAM real ni su rendimiento por encima de los límites de la caché.

## Validación

61 pruebas aprobadas de `test_memory.py`, `test_retrieval.py`, `test_optimization.py` y `test_record_cache.py`; dos E5 omitidas y una MCP STDIO excluida. Las pruebas de hooks y Ruff no se ejecutaron en este entorno. Se añaden 19 casos de regresión en esta fase, incluyendo reutilización, desactivación, edición con mtime y tamaño conservados, invalidación y borrado, aislamiento de modelos, cambio de fingerprint, reconstrucción, manifiesto ausente, límites, enlaces, FIFO, escritura desde otro proceso y equivalencia de la exclusión de cadenas ASCII/Unicode. Repetida la prueba de 6.670 comparaciones del corpus de programación, sin diferencias de listas completas. El sustituto de coseno no se incluye en los cambios. No se ha ejecutado la suite nativa ni probado con modelos E5 o LongMemEval en esta fase.

## Reproducción nativa

```bash
uv sync --locked --extra dense
.venv/bin/ruff check .
.venv/bin/pytest -q
PYTHONPATH=. .venv/bin/python benchmarks/record_cache.py --sizes 100 500 2000
PYTHONPATH=. .venv/bin/python benchmarks/compare_optimization.py ../vec2context-base
PYTHONPATH=. .venv/bin/python benchmarks/run.py
```

Para comparar, ejecutar el nuevo `record_cache.py` con `PYTHONPATH` apuntando al checkout original y al checkout de fase 1 usando el mismo intérprete, máquina y entorno. El script crea bóvedas temporales, nunca usa datos reales. Para E5 seguir `BENCHMARKS.md`; el script `record_cache.py` desactiva E5 a propósito. Aún se debe medir p95, RSS, notas con historiales largos y corpus de más de 4.096 notas antes de generalizar estos resultados.

## Estado

La lectura de GitHub confirma que `main` sigue en el commit original. Un nuevo intento de crear la rama `perf/incremental-retrieval` devolvió HTTP 403. No hay push ni commit remoto. El parche acumulado incluye las dos fases; el diferencial de fase 2 se aplica únicamente si ya se aplicó la fase 1.
