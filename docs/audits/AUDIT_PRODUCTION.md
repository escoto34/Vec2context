# Auditoría de Vec2context 0.3.0

Comparación con `main` en `45c7f94`. Las diez fases anteriores quedan como línea base histórica. Los cambios de almacenamiento, políticas y clientes se validaron por etapas. Las mediciones de escala preceden a los últimos controles de JSON. Las cifras describen ejecuciones locales, algunas con carga concurrente. No constituyen objetivos de servicio.

## Decisión de despliegue

Usar [la configuración conservadora](../PRODUCTION.md) con Markdown privado, búsqueda exacta y política Core explícita. Activar solo lectura si el agente no necesita escribir. Para una migración, detener todos los procesos antiguos, respaldar, comprobar la restauración en otro ámbito y evitar mezclar versiones. Resolver cualquier diario pendiente con 0.3 antes de volver a 0.2. Los controles de evidencia y las reservas de contexto dependen de datos que proporciona el operador. El perfil de herramientas se elige por separado.

| Componente | Decisión y motivo | Prueba necesaria para ampliar su uso |
|---|---|---|
| Diario, comprobación de ámbito, límites de entrada y copia diferida | Conservar en Core por integridad y aislamiento | Simular pérdida eléctrica y probar más sistemas de archivos |
| Eventos y caché ampliada | Lab en Linux local por coste de RAM y límites de inotify | Medir múltiples escritores, sesiones largas y pérdida de eventos |
| Contadores de uso | Mantener por defecto. Desactivables si no se usa la señal temporal | Comparar ranking a largo plazo antes de cambiar el valor por defecto |
| Evidencia, escritura como inferencia, recuperación preventiva | Candidatos Core con política explícita | Medir falsas alarmas, abstención y errores en proyectos externos |
| Intención, MMR, rutas temáticas, grafo, ventanas de código | Lab por dependencia del corpus y regresiones | Ganancias pareadas por familia sin perder restricciones ni evidencia |
| ANN y cuantización | Lab por pérdidas de vecinos y reconstrucción en frío | Medir el frente de Pareto con filtros reales, memoria total y reinicios |
| Techo de contexto | Usar cuando se conoce la capacidad real del motor | Confirmar capacidad tras cambiar modelo o servidor |
| Reserva dinámica, tokenizador y perfil automático | Lab hasta validar la telemetría en más clientes | Comparar desbordamientos, ciclos y tareas completadas por perfil |

Cada interruptor se puede retirar del entorno del lanzador y reiniciar el proceso. INT4 se ejecuta únicamente en el banco de pruebas. No se añadió un servicio generativo obligatorio.

## Método y almacenamiento

CachyOS, i7-10850H de 6 núcleos y 12 hilos, 30 GiB de RAM, Quadro T1000 Mobile, unos 597 GiB libres en disco al inicio. Python 3.12.13, SQLite 3.53.1, sqlite-vec 0.1.6, NumPy 2.3.5 y CatBoost 1.2.8. Bóvedas sintéticas privadas. Se utilizó una copia de Git de la base y se verificaron por hash E5 y la muestra LongMemEval. Los tiempos están en ms salvo indicación expresa.

El perfil con 500 notas atribuyó 1,57 de 5,23 s a deepcopy. La nueva vista copia registros cuando se solicitan para mutación. Las proyecciones internas de lectura comparten la caché. El bloqueo exclusivo por ámbito también serializa lectores. Un arranque grande puede superar la espera de otro proceso.

| 2.000 notas | Base | Copia diferida | Con eventos |
|---|---:|---:|---:|
| Apertura fría | 341,20 | 268,20 | 236,50 |
| Apertura caliente, mediana | 58,95 | 12,32 | 0,54 |
| Búsqueda caliente | 74,59 | 17,28 | 6,16 |
| Lectura caliente | 70,52 | 14,00 | 6,15 |

Otra ejecución concurrente dio 291, 402 y 463 ms en frío. La mejora en frío es incierta. Con 250 revisiones y contenido repetido la lectura mediana bajó de 860,71 a 47,11 ms al reutilizar validaciones idénticas dentro de cada nota. Con revisiones distintas empeoró de 759,81 a 840,74 ms. Con `VEC_TRACK_USAGE=0` se midieron 0,91 ms y cero reemplazos frente a cinco, y el pico de tracemalloc bajó de 3.912.891 a 13.686 bytes. Una edición todavía reescribe el historial completo.

| Notas | Frío s | CPU proceso s | RSS pico KiB | Bytes en ámbito | Estadísticas p50/95/99 | Búsqueda p50/95/99 |
|---:|---:|---:|---:|---:|---|---|
| 100.000 | 27,39 | 63,96 | 600.908 | 503.988.532 | 7,55 / 11,44 / 13,59 | 272 / 383 / 401 |
| 200.000 | 77,12 | 156,44 | 1.146.540 | 1.008.592.500 | 14,12 / 19,37 / 22,29 | 526 / 647 / 686 |

Cien consultas por operación con marcadores únicos, caché ampliada y eventos. CPU incluye preparación. EXPLAIN QUERY PLAN confirmó búsqueda por clave en manifest, recorrido de embeddings y árbol temporal para ordenar. El coste lineal de la búsqueda exacta persiste. La escala probada corresponde a notas cortas con hash.

El [WAL de SQLite](https://sqlite.org/wal.html) cubre la base de datos. Un rollback por copias de archivos exigiría retener las versiones anteriores y recuperar también las eliminaciones. Se eligió un diario de rehacer privado en el mismo directorio con sincronización, renombrado, comprobación completa y repetición idempotente. Una edición divergente bloquea la recuperación. El checksum detecta daños accidentales, cualquier actor con control del directorio puede sustituirlo. Las pruebas cubren importación interrumpida en otro proceso, errores de escritura, corrupción, conflicto externo, publicación y retirada. Las autorizaciones y registros auxiliares quedan fuera de la transacción. Un lector de Markdown ajeno al bloqueo puede observar estados intermedios.

La cola de [inotify](https://man7.org/linux/man-pages/man7/inotify.7.html) se vacía bajo bloqueo. Desbordamiento, invalidación y reconciliación periódica fuerzan una nueva revisión. Las modificaciones mediante mmap, enlaces externos y almacenamiento de red limitan la garantía de detección. Evitar ediciones manuales concurrentes. Véanse [operación](../PRODUCTION.md) y [seguridad](../SECURITY.md).

## Recuperación, ablaciones y regresiones

Se conservaron los resultados en 6.670 comparaciones de la prueba de regresión por defecto. En 24 consultas positivas y cinco negativas de programación, BM25 y RRF alcanzaron recall 0,9167 y el vector hash 0,8333. La configuración F obtuvo precisión@10 de 0,0917, MRR y nDCG de 0,9167, abstención 0,80 y 70,90 tokens estimados. Su p50/p95 pasó de 0,322/0,425 a 0,345/0,461. E5 obtuvo recall 0,9167 y 70,76 tokens con p50 de 5,05 a 7,07.

La muestra agrupada de LongMemEval utiliza 25 preguntas y 59 sesiones depuradas. Es una evaluación parcial de recuperación. Con hash se midió recall 0,9667, MRR 0,98 y nDCG 0,9424. Con E5 se obtuvo 0,9867, 1 y 0,9622 respectivamente, precisión 0,228 y 708,6 tokens estimados. El p50 E5 pasó de 36,67 a 57,97. Con `VEC_WINDOW_POLICY=code` el nDCG cayó a 0,9611 y el consumo subió a 719,36. En la prueba tardía de E5 el umbral 0,82 recuperó 7/8 positivos sin falsos positivos y 0,84 recuperó 4/8.

| 5.000 vectores de 384 dimensiones, 100 consultas | Recall@10 | p50 | p95 | Bytes de vectores |
|---|---:|---:|---:|---:|
| NumPy exacto | 1 | 0,283 | 0,356 | 7.680.000 |
| HNSW FP32 | 0,984 | 0,425 | 0,641 | 7.680.000 |
| HNSW INT8 | 0,985 | 0,230 | 0,271 | 1.920.000 |
| INT4 empaquetado y segunda pasada exacta sobre 80 | 1 | 1,212 | 2,485 | 980.000 adicionales |

INT4 solo obtuvo 0,81 antes de la segunda pasada. El tamaño excluye el grafo y la matriz exacta necesaria para reordenar. En 1.000 vectores la reconstrucción HNSW por apertura costó 118,95 ms en caliente frente a 2,32 compartido y 4,32 exacto. El índice invertido de duplicados en 5.000 notas costó 868 ms en frío y 25,87 ms reutilizado frente a 311 ms del recorrido. La ruta temática redujo p50 de 2,58 a 1,16 con recall 1 en el corpus etiquetado de 1.000 notas. Una etiqueta errónea puede excluir evidencia relevante.

| 100 variantes en diez familias | Recall | Ambas restricciones | Precisión | Tokens estimados |
|---|---:|---:|---:|---:|
| Consulta directa | 0,46 | 0,40 | 0,473 | 71,44 |
| Preventiva | 0,81 | 0,73 | 0,805 | 111,36 |
| Preventiva y grafo | 0,815 | 0,74 | 0,808 | 127,03 |
| Preventiva e intención | 0,94 | 0,89 | 0,928 | 115,69 |
| Preventiva, intención y grafo | 0,945 | 0,90 | 0,932 | 135,54 |

En desarrollo, autenticación pasó de 0,75 a 1, publicación de 0,45 a 1 y respaldos de 0,50 a 1 con `VEC_INTENT_FOCUS=1`. MMR no mejoró el recall. En otro conjunto local bilingüe de 18 positivas y cuatro negativas, intención subió recall@3 de 0,778 a 0,833, MRR hash de 0,722 a 0,778 y MRR E5 de 0,722 a 0,741. Al combinar con `VEC_MMR=1`, E5 cayó a 0,778 y 0,713. Abstención 1. Estos ejemplos de transferencia se escribieron en el proyecto y requieren réplica externa.

## Clientes, verificación y presupuesto

En el laboratorio de políticas de 30 casos, recall positivo pasó de 0,227 con consulta directa a 0,909 con recuperación preventiva compacta y avanzada. En diez intentos de autoverificación, el modo declarado aceptó diez y el de inferencia cero. Con evidencia obsoleta, strict bloqueó diez y warn señaló diez. La vinculación a commits completos SHA-1 o SHA-256 contrasta el archivo local con el blob y registra un hash para detectar cambios. Una coincidencia comprueba contenido, no demuestra que la interpretación sea verdadera ni que un test pase. La información recuperada sigue siendo entrada no confiable.

Los perfiles compacto, estándar y avanzado expusieron 5, 12 y 22 herramientas y 5.444, 48.492 y 86.530 bytes de definición. El límite de herramientas y la ventana se configuran independientemente. En 100 llamadas repetidas se obtuvieron 100 respuestas con tarjetas en normal, una con deduplicación, seis casi lleno y cero lleno. La contabilidad también consume espacio. La mediana de lectura de telemetría fue 0,019 ms y la publicación 6,06. Con 500 notas, checkpoint costó 9,11 frente a 27,56 de una escritura normal. La primera búsqueda posterior costó 21,97 frente a 12,78. El flujo de recuperación obtuvo 0,9167.

- [Codex App Server](https://developers.openai.com/codex/app-server/) 0.177.4, hilo efímero y MCP real. Con muestras sintéticas 1, 8.192, 15.800 y 16.384 se permitió recuperar en los dos primeros estados. Con Qwen local y motor de 4.096 la telemetría alcanzó 3.891/3.891 efectivos y suspendió la recuperación. En otra sesión exec la autorización del cliente impidió efectuar la llamada solicitada.
- Claude Code 2.1.347 con MiniCPM local y MCP de solo lectura recuperó el puerto sintético 8261. El cliente informó 2.541 tokens nuevos, 2.422 de caché y 153 de salida. En otra sesión con Qwen, [StatusLine](https://code.claude.com/docs/en/statusline) informó 2.905 de 1.000.000 mientras Ollama ejecutaba una ventana de 4.096. Configurar `VEC_CONTEXT_CEILING=4096` en ese caso. Se probó el límite con telemetría simulada.
- El host publica la muestra. MCP puede limitar sus propias respuestas. La compactación interna del cliente y la recuperación automática posterior en proyectos prolongados siguen sin validarse. Consultar [telemetría](../CONTEXT_TELEMETRY.md) y [perfiles](../MODEL_PROFILES.md).

## Investigación y decisiones

Se revisaron publicaciones y fragmentos de implementaciones originales sin incorporar código ajeno ni pesos. Los enlaces de código se fijan a revisiones concretas.

- [MemGPT](https://arxiv.org/abs/2310.08560) y la [memoria de Letta](https://github.com/letta-ai/letta/blob/1131535716e8a31c9a437f8695e25ac98f203a24/letta/schemas/memory.py) motivan la separación entre resumen activo y almacenamiento recuperable. Aquí el host controla los límites y el agente puede solicitar detalles progresivamente.
- [Mem0](https://arxiv.org/abs/2504.19413) y su [flujo de memoria](https://github.com/mem0ai/mem0/blob/50d6f4435b39a94fcc410fc25b45e237849d3bc5/mem0/memory/main.py) muestran el valor de gestionar actualizaciones. Se mantienen procedencia y versiones explícitas para poder revisar una inferencia repetida.
- El [observador de MemSearch](https://github.com/zilliztech/memsearch/blob/e40301d10f668249a1a3c8b350d94c46a10348bd/src/memsearch/watcher.py) agrupa cambios. Aquí se agrupan rutas al abrir el ámbito sin instalar un capturador de conversaciones. La [estrategia híbrida de Claude-mem](https://github.com/thedotmack/claude-mem/blob/3eab016ebaf3d368d3b5bf245bc9b7f091cdf66b/src/services/worker/search/strategies/HybridSearchStrategy.ts) ilustra la intersección con IDs permitidos. El ámbito de Vec2context se establece antes de recuperar.
- [GraphRAG](https://arxiv.org/abs/2404.16130) utiliza [síntesis global](https://github.com/microsoft/graphrag/blob/9f837908c0cac04e3673f52db5f64800ac1cadb9/packages/graphrag/graphrag/query/structured_search/global_search/search.py). [HippoRAG](https://arxiv.org/abs/2405.14831) combina [búsqueda y propagación por grafo](https://github.com/OSU-NLP-Group/HippoRAG/blob/d5c8329422e0a0b834a15874545cb6a74b4f9b26/src/hipporag/HippoRAG.py). [A-MEM](https://arxiv.org/abs/2502.12110) explora [notas enlazadas que evolucionan](https://github.com/agiresearch/A-mem/blob/ceffb860f0712bbae97b184d440df62bc910ca8d/agentic_memory/memory_system.py). El experimento local limita saltos y usa relaciones declaradas. Quedan abiertas la propagación ponderada y la síntesis global con verificación.
- [LongMemEval](https://arxiv.org/abs/2410.10813) y sus [métricas de recuperación](https://github.com/xiaowu0162/LongMemEval/blob/9e0b455f4ef0e2ab8f2e582289761153549043fc/src/retrieval/eval_utils.py) distinguen acceso a sesiones y respuesta final. [Lost in the Middle](https://arxiv.org/abs/2307.03172) motiva controlar la posición de la evidencia en una réplica futura.
- Se usaron Git y GitHub Actions para comprobar revisiones y despliegue. Context7 no devolvió la dependencia específica de inotify y se contrastó con documentación original. AST, coverage, cProfile, tracemalloc y EXPLAIN permitieron inspección local sin instalar Graphify.

## Reproducción

Desde una copia limpia, ejecutar primero la [validación del paquete](../PRODUCTION.md). Usar un directorio temporal nuevo para cada salida, incluidas las descargas explícitas descritas en [benchmarks](../BENCHMARKS.md). Para repetir la línea base usar un checkout separado de `45c7f94` con su propio entorno. Los bancos añadidos después de esa revisión se pueden invocar por ruta absoluta contra el PYTHONPATH de la base si utilizan sus mismas interfaces.

```bash
umask 077
export VEC_HOME="$(mktemp -d)" VEC_PROJECT=synthetic
export PYTHONPATH=. OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
uv sync --locked --extra dense --extra events
uv pip install catboost==1.2.8
source .venv/bin/activate
python benchmarks/run.py
python benchmarks/advanced.py
python benchmarks/history.py
python benchmarks/policy_transfer.py
for focus in 0 1; do
  for mmr in 0 1; do
    VEC_INTENT_FOCUS=$focus VEC_MMR=$mmr python benchmarks/coding_lab.py retrieval
  done
done
python benchmarks/coding_lab.py risks
python benchmarks/context_budget.py
python benchmarks/compaction.py
python benchmarks/model_profiles.py
python benchmarks/telemetry.py
python benchmarks/policy_lab.py
python benchmarks/workflow.py
# Genera cientos de miles de archivos temporales. Verificar espacio e inodos.
VEC_FS_EVENTS=1 VEC_LARGE_CACHE=1 python benchmarks/scale.py --notes 200000 --samples 100
```

Para los pilotos locales seguir [Coding Lab](../CODING_LAB.md). Preparar el piloto estándar y las variantes adicionales en directorios distintos, con un solo modelo, `--pilot --repeats 1` y semilla de diseño 2026. Verificar que el modelo exista localmente. Conservar artefactos, respuestas y evaluadores fuera de Git. No se incluyeron datos de sesiones en este informe.

## Validación de distribución y seguimiento

- `uv sync --locked --extra dense`, `.venv/bin/ruff check .`, `.venv/bin/pytest -q` y `uv build` correctos. Con dense, 256 pruebas pasaron y 13 quedaron omitidas. Con eventos, CatBoost y E5 pasaron las 269. Cobertura combinada de líneas y ramas del proceso principal 87,18 %. El [inventario estructural](FUNCTION_AUDIT.md) cubre 49 clases y 218 funciones del paquete. Sigue pendiente una revisión semántica individual actualizada de todas las rutas, incluidos scripts y subprocesos.
- Wheel en entornos limpios de Python 3.11, 3.12, 3.13 y 3.14. Actualización de 0.2 a 0.3 con búsqueda de una nota sintética antes y después de reindexar, desinstalación del paquete e instalación y retirada por scripts en copia desechable. Las pruebas de recuperación usan copias sintéticas. La publicación de una versión etiquetada queda fuera de este ejercicio.
- Ensayo local de seis procesos por configuración, cuatro escritores y dos lectores, 15 aperturas por proceso. Cada escritor confirmó tres notas por apertura. Se comprobó que el recuento fuese múltiplo de tres y coincidiera con manifest, tanto con eventos como sin ellos. Tras reconstruir quedaron 180 notas en cada caso y PRAGMA integrity_check devolvió ok. El ensayo no reproduce un corte eléctrico.
- El [archivo de métricas](../../benchmarks/audit-0.3.json) conserva cifras por etapa. Las variantes de coding_lab se identifican por dos dígitos, primero intención y luego MMR. En workflow la escritura media pasó de 19,44 a 29,93 ms y la recuperación de 1,85 a 3,33. En réplicas intercaladas base, cambio, cambio, base con carga local, la recuperación dio 1,77, 1,39, 2,37 y 2,43. En ese mismo orden, las medianas con historiales distintos y seguimiento activo fueron 662,53, 685,00, 803,25 y 689,62. No se aisló el efecto causal de la carga.

## Evaluación generativa local

Se probaron MiniCPM5-2B Q4_K_M (2,52 B, e680c6c9f903), Qwen2.5 Supercoder 3B Instruct Q5_K_M (3,09 B, 84ac3379bb6b) y Gemma 4 E4B Q4_K_M (8 B totales según Ollama, c6eb396dbd59). Parámetros totales y capacidad efectiva son magnitudes distintas. No se midió un modelo de frontera. No se usaron servicios de pago ni se midieron energía, precio de hardware o coste de reintentos humanos.

### Código con endpoint compatible

Qwen, perfil compacto, temperatura cero, máximo 192 tokens, Bubblewrap 0.13.1 y Python 3.14 del sistema. Docker no permitía acceder al socket y Podman no estaba disponible. Diez funciones de Python, una variante por familia y una repetición. El evaluador carga el oráculo después de generar y ejecuta las soluciones en un entorno aislado sin red. Las comprobaciones miden resultados funcionales y límites. No evalúan mantenibilidad. Los 80 ensayos originales, los 30 controles adicionales y los diez de host_only se ejecutaron en bloques separados. Las etiquetas de configuración se describen en [Coding Lab](../CODING_LAB.md).

Cada fila contiene tareas completas sobre diez, grupos de pruebas sobre treinta, tokens de entrada, salida y caché declarados por el proveedor y tiempos de generación en segundos por rango más próximo. Caché es un subconjunto de entrada. El límite de 192 indica posibles truncamientos. La última columna cuenta soluciones que Python 3.12 no pudo analizar después de extraer el código. Se excluye el tiempo de calificación. Con diez observaciones p95 y p99 son el máximo.

| Modelo | Variante | Tareas | Grupos | Entrada / salida / caché | p50/95/99 s | 192 | Sintaxis |
|---|---|---:|---:|---|---|---:|---:|
| qwen | base | 0 | 2 | 3982 / 1014 / 3722 | 3.38 / 29.60 / 29.60 | 3 | 5 |
| qwen | core | 2 | 7 | 5928 / 1165 / 4345 | 8.32 / 15.75 / 15.75 | 1 | 4 |
| qwen | empty | 0 | 2 | 882 / 703 / 258 | 2.67 / 10.97 / 10.97 | 0 | 1 |
| qwen | focus | 2 | 10 | 6299 / 1031 / 3987 | 7.54 / 15.54 / 15.54 | 0 | 1 |
| qwen | host_only | 1 | 10 | 2749 / 512 / 314 | 4.40 / 11.17 / 11.17 | 0 | 0 |
| qwen | lab | 1 | 5 | 6268 / 1000 / 3876 | 7.43 / 18.90 / 18.90 | 0 | 3 |
| qwen | minus_evidence | 1 | 5 | 5875 / 1338 / 3816 | 7.97 / 11.45 / 11.45 | 4 | 5 |
| qwen | minus_graph | 2 | 9 | 5934 / 1206 / 3458 | 7.01 / 11.50 / 11.50 | 3 | 3 |
| qwen | minus_preventive | 0 | 2 | 3982 / 1095 / 3334 | 3.43 / 12.19 / 12.19 | 3 | 5 |
| qwen | minus_write_guard | 2 | 8 | 6284 / 970 / 3671 | 5.00 / 11.31 / 11.31 | 2 | 3 |
| qwen | native | 5 | 20 | 4088 / 335 / 365 | 3.82 / 4.87 / 4.87 | 0 | 0 |
| qwen | strict | 0 | 1 | 6305 / 1126 / 3932 | 6.91 / 33.85 / 33.85 | 1 | 3 |

Las 120 solicitudes finalizaron con una sola llamada al proveedor en cada caso. Ninguna usó una segunda vuelta de herramientas. El resultado mide principalmente la información preventiva, el formato y el coste de anunciar herramientas. No demuestra eficacia del control de escritura. Frente a native, Core ganó en una familia y perdió en cuatro, Lab ganó en una y perdió en cinco. Core consumió 45 % más entrada y Lab 53 % más. Quitar el catálogo con host_only redujo 32,8 % la entrada frente a native y perdió cuatro tareas sin ganar ninguna. Las diferencias entre Core y minus_graph, que aplican las mismas políticas, advierten de variabilidad entre ejecuciones.

El control native incluye las once decisiones sintéticas en orden. La variante 00 coloca primero las dos relevantes. Esta posición favorece el historial completo y debe variarse para una evaluación confirmatoria. La compactación nativa del cliente queda sin medir.

### Lectura local con protocolo nativo

Ollama /api/chat, pensamiento desactivado, temperatura cero, semilla 2026, máximo 64 tokens, 87 solicitudes independientes por modelo en orden barajado. Se comparan aciertos exactos sobre 29 preguntas, positivas sobre 24 y abstenciones correctas sobre cinco. Las instrucciones exigen responder solo con los datos suministrados, de modo que none es un control de abstención. El conteo de entrada corresponde a prompt_eval_count. El servidor no informó caché. Qwen compartió máquina y cola con el piloto de programación, lo que afecta a los tiempos.

| Modelo | Contexto | Aciertos | Positivas | Abstenciones | Entrada / salida | p50/95/99 s | Fin por límite |
|---|---|---:|---:|---:|---|---|---:|
| minicpm | none | 5 | 0 | 5 | 1920 / 116 | 0.22 / 0.23 / 3.86 | 0 |
| minicpm | full | 17 | 12 | 5 | 26483 / 131 | 4.01 / 4.08 / 18.42 | 0 |
| minicpm | hybrid | 7 | 2 | 5 | 3345 / 129 | 0.39 / 0.98 / 4.79 | 0 |
| qwen | none | 5 | 0 | 5 | 1651 / 58 | 2.64 / 7.58 / 8.43 | 0 |
| qwen | full | 15 | 11 | 4 | 25924 / 115 | 8.49 / 15.65 / 15.75 | 0 |
| qwen | hybrid | 10 | 6 | 4 | 3072 / 126 | 2.44 / 10.55 / 11.34 | 0 |
| gemma | none | 5 | 0 | 5 | 1729 / 58 | 1.38 / 1.60 / 1.80 | 0 |
| gemma | full | 9 | 4 | 5 | 23711 / 302 | 7.08 / 10.35 / 11.06 | 0 |
| gemma | hybrid | 9 | 4 | 5 | 3080 / 275 | 2.11 / 6.08 / 6.26 | 0 |

MiniCPM perdió diez respuestas exactas con la recuperación híbrida y Qwen perdió cinco. Gemma mantuvo el mismo número de aciertos. La disminución de entrada no compensó la pérdida de calidad en los dos primeros modelos. En un intento previo con una interfaz compatible distinta, MiniCPM produjo 83 respuestas vacías de 87 y cero aciertos. Se interrumpió Gemma tras cinco vacías de cinco. Qwen obtuvo 14, 12 y 5 aciertos con contexto completo, híbrido y vacío. Ese protocolo no garantizaba desactivar el razonamiento y se excluyó del análisis nativo.

### Código con protocolo nativo

Los tres modelos utilizaron los mismos controles sin herramientas, a temperatura cero, semilla 2026, con hasta 192 tokens. El host aplicó la recuperación Core en host_only. Los ensayos usaron el mismo evaluador aislado y las mismas diez familias del piloto anterior. Las columnas tienen el significado de la tabla de código anterior.

| Modelo | Variante | Tareas | Grupos | Entrada / salida / caché | p50/95/99 s | 192 | Sintaxis |
|---|---|---:|---:|---|---|---:|---:|
| gemma | empty | 0 | 7 | 988 / 1470 / — | 21.40 / 34.20 / 34.20 | 4 | 4 |
| gemma | host_only | 5 | 17 | 2842 / 1530 / — | 24.37 / 39.61 / 39.61 | 3 | 3 |
| gemma | native | 7 | 21 | 4282 / 1592 / — | 19.92 / 26.69 / 26.69 | 3 | 3 |
| minicpm | empty | 0 | 1 | 1002 / 720 / — | 1.21 / 9.26 / 9.26 | 1 | 1 |
| minicpm | host_only | 2 | 8 | 2717 / 1323 / — | 5.15 / 7.23 / 7.23 | 4 | 3 |
| minicpm | native | 4 | 14 | 4198 / 452 / — | 2.69 / 4.96 / 4.96 | 0 | 0 |
| qwen | empty | 0 | 2 | 882 / 591 / — | 3.14 / 7.47 / 7.47 | 0 | 0 |
| qwen | host_only | 2 | 13 | 2749 / 474 / — | 2.90 / 10.25 / 10.25 | 0 | 0 |
| qwen | native | 5 | 20 | 4088 / 335 / — | 2.41 / 7.04 / 7.04 | 0 | 0 |

Las 90 solicitudes finalizaron sin errores del proveedor. En comparación pareada con el historial completo, host_only perdió dos tareas en Gemma, dos en MiniCPM y tres en Qwen, sin victorias. El ahorro de entrada fue 33,6 %, 35,3 % y 32,8 % respectivamente. El historial está muy comprimido de origen y cabe íntegro en la ventana. Para estas tareas pequeñas conviene conservarlo cuando se pueda.

**Hipótesis de modelos pequeños.** MiniCPM y Qwen con recuperación resolvieron dos tareas cada uno y Gemma sin historial ninguna. Las decisiones que se necesitan para resolverlas se omitieron deliberadamente en el control vacío. Gemma con las mismas ayudas obtuvo cinco y con historial completo siete. El piloto demuestra el valor de suministrar información ausente en este conjunto. No establece equivalencia entre capacidades ni superioridad en proyectos largos.

## Pendientes y criterios de salida

| Pendiente | Límite observado y siguiente comprobación |
|---|---|
| Matriz completa de 80.000 ensayos | Se encontraron ocho etiquetas locales, entre ellas cuantizaciones del mismo modelo. Solo se validaron tres modelos principales y una variante por familia. Repetir el diseño de [Coding Lab](../CODING_LAB.md) con diez modelos distintos, diez repeticiones y 100 tareas, conservando resultados individuales, uso y errores. |
| Sesiones reales prolongadas | Repetir con repositorios independientes, valores rotados, historia distractora, pruebas privadas y varias sesiones. Comparar por familia con intervalos de incertidumbre. Medir también coste por tarea resuelta y consumo de energía. |
| Compactación nativa y alternativas | Las pruebas de los clientes se limitaron a telemetría, descubrimiento y recuperación. Pendientes una compactación nativa completa y comparaciones ejecutadas de Mem0, Letta y Claude-mem en entornos aislados con la misma política de privacidad. |
| Recuperación adaptativa | Medir un selector de estrategias bajo presión de RAM, reranking semántico, resolución temporal de contradicciones y expansión multilingüe más allá de las reglas actuales. Mantener el ranking exacto como referencia. |
| Integridad y privacidad | Revisar rutas de baja cobertura, fallos de energía y escrituras con historiales extensos. Verificar rotación de autorizaciones y no conceder al agente la capacidad de verificar sus propias afirmaciones. |
| Promoción a Core | Exigir al menos paridad funcional y de seguridad en corpus externos, con una mejora medible de latencia, energía o coste total. Conservar las opciones reversibles hasta contar con evidencia suficiente. |

Las comparaciones y la investigación no constituyen certificación de producción. El resultado respalda un despliegue local controlado con copias probadas, límites explícitos y seguimiento de fallos.

## Réplica de Gemma 4 E4B

Se ejecutó de nuevo el piloto de código nativo contra el mismo modelo local c6eb396dbd59. Se reutilizaron el manifiesto, orden, semilla 2026, ventana 4.096, temperatura cero, máximo 192 y evaluador. Para reproducir la réplica hay que usar un archivo de salida nuevo con el mismo corpus y configuración. Reutilizar el anterior reanudaría la ejecución y omitiría los ensayos ya registrados.

| Variante | Tareas en ambas ejecuciones | Grupos en ambas | p50 inicial s | p50 réplica s | p95 y p99 réplica s |
|---|---:|---:|---:|---:|---:|
| Sin historial | 0/10 | 7/30 | 21,40 | 29,42 | 50,60 |
| Recuperación Core sin herramientas | 5/10 | 17/30 | 24,37 | 30,19 | 40,39 |
| Historial completo | 7/10 | 21/30 | 19,92 | 31,16 | 40,28 |

Los 30 archivos de código extraídos fueron idénticos byte por byte frente a sus pares. Coincidieron los 90 resultados de grupos y los recuentos agregados de entrada y salida. Diez generaciones volvieron a alcanzar el límite de salida. Las medianas de tiempo subieron en las tres variantes. Esta réplica comprueba reproducibilidad a semilla fija. Las diez familias siguen siendo las mismas y las observaciones adicionales no son muestras independientes.
