# Evaluación local de recuperación / Local retrieval evaluation

## Reproducción / Reproduction

Desde la raíz, en Linux x86-64 con uv. La primera prueba sólo requiere el entorno base. Las llamadas a `fetch.py` son descargas explícitas opcionales, con SHA-256 fijado. El servidor nunca descarga datos o pesos. Para medir el pico de RAM se ejecuta un proceso por corpus y backend.

```bash
uv sync --frozen --extra dense
source .venv/bin/activate
export PYTHONPATH=.
unset VEC_E5_DIR
python benchmarks/run.py
python benchmarks/workflow.py

cache="$HOME/.cache/vec2context-eval"
python benchmarks/fetch.py oracle "$cache"
python benchmarks/run.py "$cache/oracle.json"
python benchmarks/fetch.py e5 "$cache"
export VEC_E5_DIR="$cache"
python benchmarks/run.py
python benchmarks/workflow.py
python benchmarks/run.py "$cache/oracle.json"
python benchmarks/late.py
python -m pytest tests/test_retrieval.py
```

* [programming.tsv](../benchmarks/programming.tsv) contiene 24 memorias ES/EN de programación, una pregunta por memoria y cinco preguntas sin respuesta añadidas desde el script. Conjunto pequeño de desarrollo con términos compartidos. Sin partición de prueba independiente.
* [LongMemEval cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/tree/98d7416c24c778c2fee6e6f3006e7a073259d48f) (MIT), primeras 25 consultas de oracle. Reunimos sus 59 sesiones en un índice común, sin metadatos reveladores en los textos. Etiquetas de relevancia por `answer_session_ids`. Cada sesión es una sola unidad de evaluación, incluso cuando supera el máximo permitido para notas del producto. Se mide localización de sesiones, sin evaluar extracción de hechos ni reconstruir el protocolo oficial. Algunas preguntas dependen del tiempo y el script omite fechas. Los distractores compartidos pueden contener coincidencias reales sin etiquetar.
* [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx) (MIT), ONNX `model_qint8_avx512_vnni.onnx` y tokenizer, ~135 MB combinados. Prefijos `query: ` y `passage: `, 512 tokens como máximo, media enmascarada y normalización L2, dos hilos intraoperador. Para ARM conviene probar antes la variante ONNX apropiada. Se puede apuntar `VEC_E5_DIR` a un directorio de confianza con archivos equivalentes `model.onnx` y `tokenizer.json`. Reiniciar el servidor al cambiar archivos. El modo ligero usa proyecciones hash con signo de palabras y trigramas, 768 dimensiones, sin semántica multilingüe aprendida.

## Diseño

A incluye el texto completo ordenado por ID. B usa FTS5 BM25 ponderado sobre el texto de las memorias. C aplica coseno exacto de sqlite-vec al vector de cada documento y acepta similitud ≥0,22 (hash) o ≥0,84 (E5 corto) o 0,82 (E5 segmentado sin coincidencias léxicas o modo C). D combina B y C con RRF (constante 60). E añade a D una bonificación lineal por cobertura de términos. F corresponde a `Index.search` en producción. Ajusta D por nivel, confianza e importancia, conserva puntuaciones ≥55 % de la mejor y protege coincidencias BM25 entre los primeros K si aparecen también en el grupo de vecinos segmentados, limita a dos más el número de términos únicos, deduplica por Jaccard y sigue hasta dos relaciones de primer grado. El ensayo E perdió MRR en las sesiones largas, por lo que se excluyó ese ajuste en F. No se evaluó un cross-encoder.

B–F devuelven tarjetas con hasta 180 caracteres de resumen, límite de 10 y presupuesto estimado de 800 tokens. Los tokens se estiman como bytes UTF-8 del JSON de resultados divididos entre tres, redondeando hacia arriba. Excluyen petición, envoltorio MCP, fichas completas, fuentes y mensajes extra. A devuelve todo, su cobertura total es 100 % aunque las métricas de orden sólo miran los primeros diez IDs. R, P, MRR y nDCG son medias macro de recall, precisión (divisor 10 aun si faltan resultados), rango recíproco y ganancia acumulada descontada normalizada con relevancia binaria, a corte 10 en consultas positivas. Con una nota relevante, P no puede superar 0,1. Abstención mide listas vacías ante las cinco consultas negativas. Exactitud extractiva comprueba la respuesta entre corchetes de la primera tarjeta en preguntas positivas sintéticas. **No se midió calidad generativa**. Esta prueba de extracción no representa el uso que haría un LLM del historial.

El índice se escribe en lotes de ocho, se cierra y reabre antes de leer. Tres pasadas con el modelo en memoria, sin caché de consultas. Latencias en ms incluyendo serialización para estimar tokens. Tiempo de indexación, SQLite y pico RSS de Linux se reportan por corpus y backend porque los seis métodos comparten el índice y proceso. Se incluyen pesos cargados en RAM pero se excluyen del tamaño de SQLite. Intel Core i7-10850H, Python 3.12.13 y SQLite 3.53.1. Las cifras de rendimiento son orientativas bajo carga compartida. Resultados sin redondear en [benchmarks](../benchmarks/).

## Programación

**hash** · 43.8 ms de indexación · 136.0 KiB · 49.0 MiB RSS

|Modo|R|P|MRR|nDCG|Tokens|Ahorro|Abst.|Exact.|p50|p95|
|---|---|---|---|---|---|---|---|---|---|---|
|A|0.417|0.042|0.122|0.189|1580.0|0.00%|0.00%|4.17%|0.08|0.11|
|B|0.917|0.092|0.917|0.917|117.2|92.58%|80.00%|91.67%|0.20|0.37|
|C|0.833|0.083|0.812|0.818|59.6|96.23%|100.00%|79.17%|0.23|0.39|
|D|0.917|0.092|0.917|0.917|117.2|92.58%|80.00%|91.67%|0.34|0.59|
|E|0.917|0.092|0.917|0.917|117.2|92.58%|80.00%|91.67%|0.40|0.66|
|F|0.917|0.092|0.917|0.917|70.9|95.51%|80.00%|91.67%|0.38|0.56|

**e5** · 1535.0 ms de indexación · 88.0 KiB · 564.3 MiB RSS

|Modo|R|P|MRR|nDCG|Tokens|Ahorro|Abst.|Exact.|p50|p95|
|---|---|---|---|---|---|---|---|---|---|---|
|A|0.417|0.042|0.122|0.189|1580.0|0.00%|0.00%|4.17%|0.09|0.11|
|B|0.917|0.092|0.917|0.917|117.2|92.58%|80.00%|91.67%|0.21|0.40|
|C|0.875|0.088|0.875|0.875|68.6|95.66%|80.00%|87.50%|8.84|16.72|
|D|0.917|0.092|0.917|0.917|121.9|92.29%|80.00%|91.67%|9.30|17.19|
|E|0.917|0.092|0.917|0.917|121.9|92.29%|80.00%|91.67%|12.29|19.80|
|F|0.917|0.092|0.917|0.917|70.8|95.52%|80.00%|91.67%|9.18|16.99|

## LongMemEval oracle agrupado

**hash** · 349.6 ms de indexación · 1560.0 KiB · 78.3 MiB RSS

|Modo|R|P|MRR|nDCG|Tokens|Ahorro|Abst.|Exact.|p50|p95|
|---|---|---|---|---|---|---|---|---|---|---|
|A|0.180|0.040|0.066|0.099|287439.0|0.00%|—|—|6.03|8.73|
|B|0.967|0.224|0.980|0.942|723.1|99.75%|—|—|48.33|68.41|
|C|0.000|0.000|0.000|0.000|1.0|100.00%|—|—|0.29|0.43|
|D|0.967|0.224|0.980|0.942|723.1|99.75%|—|—|47.64|69.87|
|E|0.953|0.220|0.880|0.877|723.3|99.75%|—|—|111.43|153.37|
|F|0.967|0.224|0.980|0.942|723.1|99.75%|—|—|42.09|54.97|

**e5** · 115321.6 ms de indexación · 3232.0 KiB · 629.0 MiB RSS

|Modo|R|P|MRR|nDCG|Tokens|Ahorro|Abst.|Exact.|p50|p95|
|---|---|---|---|---|---|---|---|---|---|---|
|A|0.180|0.040|0.066|0.099|287439.0|0.00%|—|—|4.97|14.75|
|B|0.967|0.224|0.980|0.942|723.1|99.75%|—|—|42.19|58.46|
|C|0.533|0.132|0.720|0.555|218.3|99.92%|—|—|10.22|21.33|
|D|0.987|0.228|1.000|0.962|722.8|99.75%|—|—|53.39|72.93|
|E|0.973|0.224|0.900|0.898|723.4|99.75%|—|—|94.50|113.81|
|F|0.987|0.228|1.000|0.962|708.6|99.75%|—|—|42.38|66.43|

## Flujo completo de la API

* hash obtiene 91.67% de recuperación entre aperturas, 23.22 ms por escritura y 7.59 ms por lectura de media. Detecta 4/4 contradicciones.
* e5 obtiene 91.67% de recuperación entre aperturas, 89.77 ms por escritura y 18.29 ms por lectura de media. Detecta 4/4 contradicciones.

El ensayo workflow.py abre una bóveda temporal por ejecución, guarda los 24 casos y recupera cada uno en una conexión nueva. Incluye Markdown, validación, puntuación y reconciliación. Se conservaron las [mediciones de la versión anterior](../benchmarks/v0.1/). Los cuatro intentos de contradicción son casos conocidos de desarrollo. En tests/test_memory.py hay además 13 pares parametrizados, con cuatro incompatibilidades y nueve controles negativos. Se detectaron las cuatro y no se bloquearon los nueve controles. No cubren todas las formas posibles de una política.

## Cambios y costes de 0.2

En las mismas 25 consultas y 59 sesiones de LongMemEval oracle, el Recall@10 de E5 vectorial pasó del 17,47 % al 53,33 %. La recuperación F con E5 pasó del 85,47 % al 98,67 % y nDCG subió de 0,861 a 0,962. BM25 obtuvo 96,67 % de recall. Las notas largas se indexan completas en ventanas de 256 tokens con 32 de solapamiento. Cada ID recibe la máxima similitud entre sus ventanas. Indexar el subconjunto con E5 pasó de 25,4 a 115,3 segundos, SQLite de 1444 a 3232 KiB y el contexto medio F de 546 a 709 tokens estimados. La p95 de búsqueda F pasó de 49 a 66 ms. La carga compartida afecta las latencias. El modo ligero conserva el 91,67 % de recall en programación y el ahorro estimado del 95,51 %. Sigue siendo la opción inicial por coste y facilidad de instalación.

[late.py](../benchmarks/late.py) compara umbrales de coseno sobre ocho notas sintéticas con un mismo relleno contable y una frase española repetida diez veces al final. Hay ocho preguntas positivas en inglés y ocho sin respuesta. Es una calibración deliberadamente simple de sensibilidad a la posición. A 0,84 se acertaron 4/8 primeras posiciones, a 0,82 fueron 7/8 y no hubo falsos positivos en ninguno de los dos casos. A 0,80 aparecieron dos falsos positivos. [Datos](../benchmarks/late.json).

Relajar a 0,82 en todos los documentos segmentados bajó el recall híbrido al [96,67 %](../benchmarks/e5-oracle-relaxed.json) en el subconjunto externo. Se eligió 0,82 para ventanas sin señales léxicas y 0,84 cuando existe una coincidencia BM25. Para aislar ese cambio de ordenación se repitieron D, E y F sobre el mismo índice E5 persistido. A, B, C, indexación y RSS proceden de la ejecución inicial. El script de reproducción crea el índice desde cero con la política final. Estos datos se usaron para ajustar parámetros, por lo que no estiman generalización fuera del conjunto.

## English summary

On the pooled LongMemEval development subset, E5 hybrid Recall@10 increased from 85.47% to 98.67%. Building the index took 115.3 seconds compared with 25.4 seconds before. The programming benchmark still recovered 22 of 24 notes and abstained on four of five unrelated queries. Bilingual policy checks caught all four known conflicts. These are retrieval and synthetic policy checks, without generative accuracy measurements.
