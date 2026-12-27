# Inventarios de símbolos externos

Se usaron las distribuciones instaladas por `uv sync --locked --extra dense`
en Python 3.12. El [programa](../../benchmarks/source_replay.py) lee el AST de
archivos Python sin ejecutar el código analizado. Conserva funciones y clases
de nivel superior con nombre único por paquete. Los [datos](../../benchmarks/audit-source-replay.json)
registran versiones, mediciones y puntuaciones, sin texto de respuestas.

## Recuperación

Ejecutar `.venv/bin/python -m benchmarks.source_replay`. Cada ficha contiene
solo el nombre y la ruta. Se busca el ID de la definición. Las consultas
segmentadas derivan del nombre mediante expresión regular. La tabla muestra
aciertos en primer lugar en modo F. El JSON incluye también B, MRR@5 y
aciertos entre los cinco primeros.

| Corpus y consulta | Base | VEC_CODE_TERMS=1 | Diccionario exacto y después segmentación |
|---|---:|---:|---:|
| Click, HTTPX y MCP literal | 746/765 | 719/765 | 765/765 |
| Click, HTTPX y MCP segmentada | 289/679 | 655/679 | 655/679 |
| Pydantic literal | 661/683 | 650/683 | 683/683 |
| Pydantic segmentada | 378/661 | 620/661 | 620/661 |

Se eligió probar el diccionario después de revisar los tres primeros paquetes.
Pydantic quedó reservado para contrastar la decisión. El 100 % literal es
consecuencia directa de disponer de un catálogo completo de nombres únicos.
El experimento queda aislado en el benchmark. Antes de incorporarlo al producto
hay que medir colisiones, bajas, cambios de nombre, referencias por ámbito y
consultas naturales. Un diccionario simple también basta para las preguntas
literales de la siguiente prueba.

## Localización generativa

Ejecutar `.venv/bin/python -m benchmarks.source_replay MODELO` con cada
etiqueta local registrada en los datos. Ollama usa 4096 tokens de ventana,
temperatura cero y un máximo de 40 tokens de respuesta. Las semillas 17 y 83
permutan el inventario y el orden de las variantes. Por paquete se consulta
al llegar a la mitad y al final. El objetivo se extrae deliberadamente de
fuera de las últimas ocho fichas. La condición reciente puede contener la
misma ruta asociada a otros símbolos. F busca directamente por símbolo
hasta ocho fichas. Se evalúa coincidencia exacta de la ruta tras quitar
espacios exteriores. Las llamadas son independientes y solo crece el índice.

| Modelo | Vacío | Reciente | F | Entrada reciente → F | Salida reciente → F | Mediana ms reciente → F |
|---|---:|---:|---:|---:|---:|---:|
| MiniCPM5 2B Q4_K_M | 0/12 | 4/12 | 10/12 | 1472 → 743 | 66 → 84 | 581,5 → 365 |
| Qwen 2.5 Supercoder 3B Q5_K_M | 0/12 | 3/12 | 8/12 | 1242 → 598 | 59 → 72 | 694,5 → 401,5 |
| Gemma 4 E4B | 0/12 | 3/12 | 11/12 | 1563 → 725 | 74 → 98 | 2374 → 2321 |

Ollama comunicó los tokens reales acumulados por condición. La estimación
portátil del texto de F suma 809 por modelo y excluye la plantilla de chat.
La duración incluye la solicitud local y posibles cargas en frío, excluye
indexación y selección y coincide con otros trabajos. Todos los finales
fueron normales. F situó el objetivo primero en las 12 tareas. Los fallos
restantes ocurrieron al generar o dar formato a la respuesta.

El diseño favorece la recuperación de información antigua y usa preguntas
generadas sobre código real. Doce tareas compartidas son insuficientes para
clasificar modelos. No se evaluaron edición, conversaciones reales prolongadas,
historial completo, E5 ni tokenizadores de clientes comerciales.
