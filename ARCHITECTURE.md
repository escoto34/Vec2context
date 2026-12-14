# Arquitectura y límites

## Flujo local

Un proceso STDIO por cliente y un subcomando por invocación de CLI comparten la función call. El registro TOOLS declara contratos Pydantic, nombres y descripciones. El adaptador MCP publica sus esquemas y ejecuta operaciones síncronas fuera del bucle asíncrono. La API safe convierte rechazos en respuestas con ok falso. Los consumidores deben inspeccionar ese campo aunque el transporte indique éxito.

| Nivel | Uso | Política de recuperación |
|---|---|---|
| L0 | Restricciones esenciales | Escritura confirmada, prioridad determinista en context_retrieve. Mantener además la autoridad en instrucciones del cliente. |
| L1 | Estado de trabajo | Checkpoints explícitos, últimos primero al reanudar. |
| L2 | Decisiones, preferencias y hechos | Nivel por defecto para hechos respaldados. |
| L3 | Experiencias | Episodios seleccionados, separados de las reglas generales. |
| L4 | Procedimientos | Borrador excluido hasta aprobación humana. |

El presupuesto y el filtro level también limitan L0. Si una regla debe estar siempre presente, no delegar esa garantía al servidor. El cliente controla su ventana, compactación y llamadas. La skill vec-recall decide si consultar según la tarea. La consulta vacía reanuda, las palabras normalizadas e identificadores enrutan la búsqueda temática. Las tarjetas incluyen un pasaje breve, el cuerpo se lee por ID y la evidencia se lee por versión. El coste estimado abarca los resultados serializados, sin el envoltorio MCP ni llamadas posteriores.

## Escritura y reconciliación

Cada archivo UUID hexadecimal .md contiene un encabezado JSON de una línea entre delimitadores Markdown y el cuerpo actual. level expresa el tipo. Los metadatos incluyen UID, proyecto, estado, origen, evidencias, enlaces por ID, historial y fechas UTC. source puede ser un commit y ancla de sección. Las lecturas completas con memory_get actualizan accessed y uses. El agente debe suministrar referencias duraderas. No se descargan fuentes.

El agente selecciona y generaliza candidatos. El servidor filtra secretos, exige evidencia, compara texto normalizado y Jaccard, revisa títulos repetidos salvo ámbitos de ejecución explícitamente distintos y aplica una puntuación de importancia, confianza, diversidad léxica, número de evidencias y tipo de validación. Un rechazo por conflicto incrementa un contador, sin guardar el texto nuevo. memory_conflicts muestra esos contadores hasta la siguiente revisión. El algoritmo desconoce la veracidad de una cita y puede fallar con paráfrasis. El coste de redescubrimiento, estabilidad y utilidad futura quedan a juicio del agente. La frecuencia prioriza ejemplos para skills. La vigencia se administra por estado, sin caducidad automática. Las fusiones requieren una síntesis revisada y versiones actuales. El historial conserva ambas fuentes.

El comparador ES/EN extrae una propiedad del título de notas L0 o L2 activas y compara valores para el mismo sujeto y entorno. Admite puertos, retención, tiempos de espera y activación de TLS, compresión o caché. Unifica unidades de tiempo y números de cero a diez en ambos idiomas. Las entidades explícitas pueden identificar al sujeto. El entorno se determina por el título y la primera oración. Ambigüedades como rangos, negaciones y varios valores se dejan para revisión por título. No es un modelo de inferencia textual. Una actualización autorizada puede introducir incompatibilidades que memory_conflicts revisa al consultar el conjunto activo.

Cada operación toma flock por ámbito con espera máxima de 10 segundos. El proceso relee y valida los Markdown, compara SHA-256 del registro indexable y huella de backend con manifest, y actualiza sólo cambios y bajas en SQLite. La escritura usa reemplazo atómico por archivo y fsync. SQLite usa transacciones y journal ordinario. WAL no aportaba lectores concurrentes con este bloqueo. Tras un fallo, la siguiente apertura corrige diferencias. Un índice dañado se descarta con memory_reindex. Una edición manual no crea versiones ni eventos. No editar simultáneamente con el servidor. Una fusión, publicación o importación de varios archivos puede quedar parcial si se interrumpe. Revisar antes de reintentar.

## Búsqueda y escalabilidad

La unidad es una nota autocontenida. El título, entidades y etiquetas aportan contexto. FTS5 consulta todo el texto. E5 mantiene una única representación hasta 512 tokens con prefijo y tokens especiales incluidos. Para entradas mayores usa ventanas de 256 tokens con 32 compartidos y repite el prefijo de pasaje. Agrupa los vectores por ID antes del límite de vecinos y conserva el coseno máximo y la posición del fragmento para el resumen semántico. Los desplazamientos son auxiliares y se regeneran con el texto. Las consultas mantienen el límite de 512 tokens. Al actualizar desde 0.1 se migra la tabla de vectores y la huella del modelo fuerza la reindexación de E5. El modo ligero conserva sus vectores. Separar decisiones largas en notas con relaciones. La interfaz VectorStore admite otro almacén mediante inyección en Index. La implementación local guarda blobs float32 y calcula coseno exacto con sqlite-vec. La tabla persistente evita recalcular vectores sin cambios. E5 usa lotes de ocho, CPU y carga diferida. No hay caché de prompts. La poda, fusión RRF, umbrales, deduplicación y seguimiento de enlaces se detallan en [los experimentos](BENCHMARKS.md).

El presupuesto acota la salida. Tanto la reconciliación de archivos como el cálculo exacto de vecinos siguen siendo lineales. La RAM incluye historial y registros de todo el ámbito. El bloqueo también cubre la inferencia. Probar con el corpus real antes de crecer. Para escalar, medir primero un manifiesto incremental por archivo, ventanas adaptativas y vecinos aproximados. No hay sincronización remota ni HTTP.

## Destilación

Dos fuentes verificadas con una etiqueta común permiten proponer una skill. El agente aporta instrucciones generalizadas y prueba casos positivos y negativos. El servidor valida procedencia y formato, guarda el borrador como hipótesis y sólo escribe SKILL.md privado al autorizar la versión. Una nueva candidata con el mismo nombre requiere confirmación y retira la anterior del índice mientras sigue publicada en disco. Aprobar una versión anterior crea una revisión nueva. La validación estructural no certifica comportamiento. [Ensayo independiente](tests/SKILL_EVAL.md).
