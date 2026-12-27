# Generalización y control de regresiones

**Decisión de despliegue.** Conservar Core para uso ordinario. El ajuste de
presupuesto y el aislamiento son correcciones de integridad. La recuperación
progresiva, el formato por familia, la expansión a dos saltos, los selectores
aprendidos y la caché grande continúan en Lab. La calidad de las respuestas
sigue siendo el criterio principal. [Mediciones estructuradas](../../benchmarks/audit-generalization.json).

## Procedencia y comparabilidad

Se partió de `main` en `03d35b1` tras actualizar las referencias. La rama
incluye `15f8699` como antecesor. Su recorrido iterativo por posiciones conserva
filas distintas incluso cuando comparten ID o forman ciclos. También restaura
datos agregados históricos. Graphify en modo AST local identificó 503 nodos
y 1.215 aristas en el paquete inicial. Esto orientó la revisión de rutas de
recuperación, presupuesto y hooks. El análisis no cubre semánticamente cada
línea de todo el repositorio.

| Modelo | 0.3, historial / Core sobre 10 | Adaptive, n | Nativo | Auto | Progresivo |
|---|---:|---:|---:|---:|---:|
| Gemma 4 E4B Q4_K_M | 7 / 5 | 40 | 23 | 29 | 28 TOON |
| Qwen2.5 Supercoder 3B Q5_K_M | 5 / 2 | 50 | 11 | 13 | 21 declarativo |
| MiniCPM5 2B Q4_K_M | 4 / 2 | 50 | 13 | 9 | 26 declarativo |

El [piloto 0.3](AUDIT_PRODUCTION.md) limitó las generaciones a 192 tokens.
[Adaptive](AUDIT_ADAPTIVE.md) permitió 512. Recalculamos la suma de los
regímenes del [JSON histórico](../../benchmarks/audit-adaptive.json), incluido el
ahorro de entrada de Qwen de 72.336 a 9.380 tokens (87,0 %). Los recuentos
de los selectores suman 160 + 300 + 300 = 760. El repositorio aporta agregados,
sin registros individuales suficientes para reconstruir las particiones,
verificar el emparejamiento o entrenar LinUCB de nuevo. No se usaron esos
totales como ejemplos individuales. Los errores HTTP de MiniCPM impiden
interpretar sus tokens como coste de 50 respuestas completas.

## Réplica de programación dirigida

Se repitió únicamente `lab_host` de Gemma en `small_front`. Ollama local,
ventana 4096, salida 512, temperatura cero, semilla 2026, sin razonamiento
explícito, orden original, JSON y evaluador oculto Bubblewrap. Se conservaron
las diez funciones sintéticas y sus pruebas.

| Métrica | Adaptive histórico | Revisión |
|---|---:|---:|
| Dos reglas visibles | 4/10 | 10/10 |
| Recall de reglas | 0,70 | 1,00 |
| Funciones correctas | 2/10 | 6/10 |
| Grupos correctos | 12/30 | 19/30 |
| Entrada / salida | 3.168 / 1.834 | 3.600 / 1.624 |
| Total / resuelta | 2.501 | 870,7 |
| p50 / p95 / p99 en segundos | 23,30 / 79,39 / 79,39 | 35,63 / 52,50 / 52,50 |

Reprodujimos 4/10 antes del cambio sin inferencia. El enriquecimiento opcional
consumía bytes necesarios para `review` y `validation`. Ahora se reserva la
revisión primero y se avisa si falta la fuente. Se conservan los enlaces
`via` y `hop`. El máximo observado fue 200 unidades estimadas. Gemma acertó
autenticación y retención. Falló en lotes, publicación, caché y pruebas pese
a tener ambas reglas. Hubo cero truncamientos y cero errores de sintaxis.
El intervalo Wilson descriptivo del 95 % para 6/10 es 31–83 %. La mediana
de tiempo empeoró y aumentó la entrada. Hubo carga simultánea, incluida E5.
El máximo de la GPU fue 2.854 MiB y la energía estimada del dispositivo
fue 1,77 Wh en 378 muestras de aproximadamente un segundo. Incluye otras
aplicaciones. El contador energético de CPU denegó acceso sin privilegios.

El filtro de herramientas de `adaptive_eval` sobre el catálogo compacto ofrece
dos funciones, `context_retrieve` y `memory_get`. Corrige la descripción
histórica de cuatro. En dos consultas sobre el puerto de despliegue, la
pregunta abierta produjo cero solicitudes y la instrucción explícita produjo
una de recuperación. El adaptador recibió la solicitud estructurada sin
ejecutarla. La entrega previa de evidencia y la instrucción de devolver solo
código son explicaciones posibles de los ceros históricos. Falta aislarlas
factorialmente. [Protocolo oficial de Ollama](https://docs.ollama.com/capabilities/tool-calling).

## Transferencia fuera del laboratorio de programación

Se fijaron las heurísticas con los resultados históricos. El nuevo piloto
usó dos preguntas sobre constantes reales de `preventive.py` y `budget.py`
y una pregunta sobre un TTL de frontend ausente, con distractores repetidos.
Cada combinación recibió dos semillas (37 y 83), temperatura 0,2, ventana
4096, 24 tokens de salida y orden aleatorio reproducible. Se puntuó por
igualdad exacta tras quitar espacios exteriores. Las respuestas esperadas
quedaron fuera del prompt. Es una prueba controlada de recuperación y cálculo.
Los historiales completos conservan repeticiones y la bóveda deduplica.
La asignación de 1.800 bytes es simulada. En este primer piloto el selector
usó su valor predeterminado de 512 para el riesgo de truncamiento. La prueba
de transferencia posterior comunicó los 24 reales.

| Modelo | Aciertos por brazo sobre 6 | Entrada nativo / Core / Selective / Auto / Progressive / nueva |
|---|---:|---|
| Gemma | 6 | 1.100 / 1.520 / 1.544 / 1.148 / 1.514 / 942 |
| Qwen | 2 | 982 / 1.500 / 1.530 / 1.024 / 1.488 / 838 |
| MiniCPM | 2 | 1.028 / 1.456 / 1.480 / 1.070 / 1.438 / 890 |

Las seis configuraciones empataron en cada modelo. Qwen y MiniCPM acertaron
solo las dos abstenciones. Hubo diez truncamientos entre 108 respuestas.
Las repeticiones de una pregunta están correlacionadas. Los intervalos de
Wilson del JSON describen proporciones y los percentiles altos con pocas
muestras corresponden al máximo. No sustentan afirmaciones de superioridad.

Una cuarta pregunta extrajo la asignación de `room` de `orchestrator.py`
y la constante `HEADROOM` de `budget.py`. El historial excede la asignación
del host, aunque cabe en la ventana del modelo. Se añadió una ablación con
JSON forzado. En la primera ejecución los 12 casos del selector perdían
toda la selección al añadir los metadatos finales a una respuesta de 1.790
bytes. Ahora se descartan únicamente hojas sin prioridad, manteniendo raíces
fijadas, enlaces necesarios y L0. Repetimos esas 12 llamadas sin cambiar el
enunciado ni el evaluador. Las 12 devolvieron selección progresiva. La
inspección de la representación mostró ambos fragmentos. Ningún brazo
acertó el resultado exacto de 200 en las 42 pruebas finales. Se registraron
dos truncamientos. Este caso pasó a ser de diagnóstico al motivar una
corrección y requiere otro conjunto independiente para evaluar eficacia.
No demuestra una mejora generativa de la ruta nueva. El JSON conserva la
primera medición en `before_fit` y la matriz corregida en `two_files`.

## Recuperación, coste e integridad

| Conjunto | Recall | Precisión | MRR | nDCG | Abstención |
|---|---:|---:|---:|---:|---:|
| 29 consultas hash, modo F | 0,917 | 0,092 | 0,917 | 0,917 | 0,80 |
| LongMemEval E5, modo F | 0,987 | 0,228 | 1,000 | 0,962 | sin negativos |

Se reutilizaron los archivos locales E5 y el subconjunto oracle. Son las
primeras 25 preguntas con 59 sesiones agrupadas. No mide respuestas ni el
corpus completo. En 100 tareas de `progressive_eval` Core y Lab recuperaron
ambas reglas en 87 casos. Progresivo alcanzó 88, con recall 0,94, precisión
0,855 frente a 0,87 en Core y abstención 8/10 frente a 7/10. Todos conservaron
20/20 reglas L0. La precisión de Lab bajó desde el 0,89 histórico a 0,87.
Se revisaron referencias obsoletas, ciclos, IDs repetidos, cambios de versión,
errores de transporte y manejo de ventanas vacías, parciales y saturadas.
Una evidencia en disputa requiere revisión. La lectura histórica ya no
repone su cuerpo automáticamente.

En la fusión progresiva se sustituyó la serialización de cada prefijo por
el recuento UTF-8 de cada fila más dos bytes por los delimitadores de lista.
En 10 series alternadas de 200 llamadas con resúmenes de 120 caracteres
acentuados y presupuesto 4096, la mediana por llamada para 2, 4 y 25 filas
pasó de 21,5 / 52,3 / 894,9 a 18,6 / 33,6 / 177,3 µs. Las primeras mediciones
sin alternar fueron variables para las listas pequeñas. La reutilización de
la primera consulta evita repetirla cuando el selector pasa a progresivo.
El resultado vive solo durante esa selección.

Con 5.000 notas y 40 búsquedas, p50/p95/p99 en ms fueron 126,9/147,3/172,3
por defecto, 253,8/326,7/340,9 con eventos sin caché suficiente y
23,5/29,0/33,4 con eventos y caché grande. Solo la última mantuvo vigilancia
activa. Pico de RAM de ese proceso 82.188 KiB, almacenamiento 25.189.956 bytes.
Los tiempos se tomaron bajo carga variable. EXPLAIN mostró búsqueda por
índice del manifiesto y recorrido con ordenamiento temporal para la distancia
exacta. No se cambió ese motor. Se conserva reconciliación desde Markdown.

## Decisiones basadas en las fuentes

- [Adaptive-RAG](https://arxiv.org/abs/2403.14403) motiva distinguir la
  complejidad y la suficiencia antes de ampliar la recuperación. La regla
  local aprovecha la primera lectura. Se evita un clasificador generativo.
- [LongLLMLingua](https://arxiv.org/abs/2310.06839) y
  [Lost in the Middle](https://arxiv.org/abs/2307.03172) motivan medir
  posición y compresión. Se conservan procedencia y advertencias durante
  el ajuste. El nuevo piloto no justifica imponer un formato universal.
- [RRF](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)
  combina listas por rango. La regresión estaba después de la búsqueda.
  Se mantiene la clasificación híbrida actual.
- [LinUCB](https://arxiv.org/abs/1003.0146) permite explorar con incertidumbre.
  Se aceptan características serializadas y se excluyen estrategias ajenas
  del recuento de entrenamiento. La escasez de observaciones mantiene
  activas las reglas. Falta validación prospectiva con recompensas reales.
- [LongMemEval](https://arxiv.org/abs/2410.10813),
  [Mem0](https://arxiv.org/abs/2504.19413) y
  [Letta](https://docs.letta.com/v1-sdk/concepts/stateful-agents) señalan
  la importancia de actualizar recuerdos y separar estado activo y duradero.
  Se mantiene la escritura explícita y la revisión local. Se descartaron la
  reinyección automática de disputas, el cambio global de proyecto durante
  un hook y la repetición ilimitada de lecturas. No se eliminaron motores Lab.

## Reproducción y límites

En Linux con Ollama, los tres modelos ya instalados, Bubblewrap, NVIDIA y
copias locales de E5 y oracle, ejecutar desde la raíz en un entorno sin
otras opciones VEC. El script genera un directorio privado para cada réplica.

```bash
uv sync --locked --extra dense --extra events
VEC_E5_DIR=/ruta/e5 bash scripts/generalization.sh /ruta/oracle.json
```

Se ejecutaron los componentes del script por separado. Una réplica sobre la
revisión final no produce la incidencia anterior a `61f81ad`. El control
previo se obtiene ejecutando `python -m benchmarks.generalization --multi`
en `687987f` y guardando el resultado como `before_fit`. No se incluyen
respuestas, transcripciones, pesos, configuraciones privadas ni código generado.

Validación local con Ruff, 313 pruebas correctas y 13 omitidas en dense,
34 correctas en el conjunto con eventos, wheel limpio Python 3.12, CLI y
MCP STDIO en tres perfiles. Claude conectó el servidor y Codex descubrió
22 herramientas y pasó cuatro controles sintéticos. Hubo una advertencia
WebSocket de Codex y una carrera de limpieza al clonar plugins. Tras limitar
Git a archivos locales en ese chequeo desechable terminó correctamente.
Antigravity se probó con eventos sintéticos y conversaciones concurrentes.
[CI obligatorio](https://github.com/escoto34/Vec2context/actions/runs/50225423456)
y [ANN y oracle](https://github.com/escoto34/Vec2context/actions/runs/50225423433)
pasaron en `687987f`. E5 se ejecutó localmente para evitar descargar pesos.

Pendientes para promoción a Core son proyectos externos multiarchivo con
cambios prolongados de requisitos, conversaciones reales entre temas, más
familias y tamaños de modelo, validación fuera de muestra tras el ajuste y
medición aislada de energía y latencia. El piloto de código evalúa funciones
individuales. No demuestra equivalencia general entre modelos de distinto tamaño.

## Reevaluación del host y de la abstención frente a 7be99dd

Graphify mostró que los dos selectores invocan la recuperación progresiva.
Se revisaron tres límites compartidos entre componentes.

- **Contrato del cliente.** Con recuperación preventiva y selección adaptativa
  desactivada, el perfil compacto recibía argumentos exclusivos de otros
  perfiles. La misma prueba con el registro real de herramientas y una bóveda
  temporal pasó de 2/3 a 3/3 perfiles.
- **Coherencia.** Una revisión pendiente podía quedar oculta al sustituir el
  resumen. Una disputa durante la lectura también dejaba utilizable el resumen
  anterior. Ahora ambas interrumpen la expansión. Una segunda búsqueda fallida
  deja de parecer una búsqueda válida sin novedades.
- **Entrega.** El formateador respeta la abstención por contradicción y conserva
  el aviso de procedencia del historial. El aviso no garantiza que el modelo
  ignore instrucciones incrustadas.

Con los mismos archivos de prueba sobre ambas versiones,
`pytest -q tests/test_orchestrator.py tests/test_progressive.py` pasó de
35/41 a 41/41. En `python -m benchmarks.progressive_eval` (100 escenarios
sintéticos, 20 controles L0 y 10 consultas negativas) las tres variantes
mantuvieron sus métricas de calidad y presupuesto. En progresiva, recall 0,94,
precisión 0,855, ambos hechos 0,88, retención L0 1, abstención 0,8 y 217,14
tokens estimados de media. La mediana se mantuvo en 47,19 ms y el p95
de 50,47 a 53,51 ms. Una ejecución por versión no permite atribuir el cambio
de latencia al parche. No se midió calidad generativa. Progresiva sigue en Lab.

## Integridad del contexto frente a 0229e99

[Mediciones locales](../../benchmarks/audit-integrity.json). Doce pruebas sobre
entrega, formato y sincronización pasaron de 1/12 a 12/12. Una prueba
adicional comprueba el alcance de los campos del catálogo. El cambio protege
las reglas L0 elegibles y evita confirmar una restauración incompleta.
Los clientes antiguos sin indicador positivo requieren actualización para
restaurar automáticamente. Ver [recuperación](../COMPACTION_RECOVERY.md) y
[telemetría](../CONTEXT_TELEMETRY.md).

- Las 100 tareas sintéticas de recuperación progresiva mantuvieron recall
  0,94, precisión 0,855, ambos hechos 0,88 y retención L0 20/20. Al ejecutar
  las dos versiones consecutivamente, p50 pasó de 47,57 a 47,41 ms y p95 de
  51,59 a 52,12 ms. El p95 de la primera ejecución con otras cargas fue 82,23 ms.
- El catálogo compacto aumentó de 5472 a 5550 bytes, el estándar de 48492 a
  48826 y el avanzado de 86530 a 86864. El tamaño de los esquemas de entrada
  no cambió. En el escenario de presupuesto normal se conservaron 400 fichas
  en 100 llamadas. Los formatos conservaron las métricas del corpus original.
- La prueba inicial de restauración a 500 notas con cargas concurrentes dio
  p50 de 1,90 frente a 4,35 ms. En una bóveda compartida de 500 notas
  sintéticas y un checkpoint, se alternó qué versión se ejecutaba primero
  en cinco pares de procesos con una lectura de calentamiento y 100 lecturas
  medidas por proceso. La mediana de p50 fue 1,69 frente a 1,75 ms y la
  mediana de p95 fue 3,13 frente a 2,92 ms. No se concluye una mejora de velocidad.
- HNSW compartido y reconstruido mantuvieron recall@10 de 1 en ocho consultas
  sobre 1000 vectores sintéticos. CatBoost 1.2.8 se usó en un entorno aislado.
  Esta ronda no mide calidad generativa ni clientes externos en vivo.

## Recuperación de lotes frente a f6e40b8

Se ejecutó el mismo `benchmarks/journal.py` en ambas versiones sobre bóvedas
sintéticas privadas. Se interrumpió un lote de ocho notas en cada posición.
Para evaluar cambios externos se creó un borrador en el destino siguiente
después de guardar cada una de las primeras siete notas. El evaluador exige
preservar el borrador, mantener el diario pendiente y completar dos aperturas
coherentes tras apartar el borrador en una copia de revisión.

| Escenario | Base | Revisión |
|---|---:|---:|
| Error antes de escribir | 8/8 | 8/8 |
| Error después de escribir | 8/8 | 8/8 |
| Borrador externo durante la aplicación | 0/7 | 7/7 |

[Resultados por posición](../../benchmarks/audit-journal.json). Ejecutar
`.venv/bin/python -m benchmarks.journal` y `.venv/bin/pytest -q tests/test_journal.py`.
Las pruebas incluyen además terminación abrupta de procesos, repetición de
publicaciones, retirada interrumpida, sustitución del diario, registros
duplicados y cambios externos con y sin caché de notas. Se conserva el
formato v1. Un diario pendiente se valida antes de aplicar las filas y se
comprueba cada destino nuevamente durante la aplicación.

Las comprobaciones añaden lecturas de archivos. No se cuantificó su coste
en importaciones masivas. El ensayo no simula un apagón físico ni garantiza
exclusión frente a escritores que ignoren el bloqueo. Consultar
[recuperación operativa](../PRODUCTION.md#recovery-in-03).

## Respaldo de habilidades

En `f867c72` bastaban dos etiquetas de origen distintas para aceptar experiencias
verificadas del mismo tema. Con `VEC_EVIDENCE_POLICY=strict` se revisa cada
dependencia al descubrir, generar, validar, aprobar y volver a consultar el
procedimiento mediante las rutas con revisión. La comprobación exige anclas
vigentes, dos orígenes declarados y dos huellas diferentes del archivo completo.
Un selector conserva su semántica de vigencia por valor. Varias claves del
mismo archivo cuentan como un solo documento. La selección reserva diversidad
antes de recortar a ocho resultados por uso. Las políticas off y warn conservan
el criterio anterior.

Para reproducir, ejecutar `.venv/bin/pytest -q tests/test_context_policy.py -k skill`
en ambas versiones con el mismo archivo de pruebas y un entorno desechable.
Pasaron 0/8 casos en la base y 8/8 tras el cambio. Cubren ancla ausente, archivo
compartido, copia idéntica, selectores, caducidad, borrado de una tercera fuente,
edición tras publicar y una fuente poco consultada entre nueve experiencias.
La suite local completa registró 381 aprobadas y 14 omitidas.

Control con `benchmarks/run.py`, backend hash, 24 documentos y 29 consultas.
Las seis variantes conservaron calidad y tokens. En una ejecución por versión,
p95 en ms pasó de 0,148 a 0,101 (A), 0,341 a 0,295 (B), 0,543 a 0,493 (C),
0,521 a 0,624 (D), 1,071 a 0,594 (E) y 0,613 a 0,884 (F). Este control
no mide el coste de revisar habilidades ni permite atribuir cambios de velocidad.

Dos textos diferentes pueden derivarse del mismo error. La huella tampoco
demuestra que el procedimiento sea correcto. La revisión deja intactos el
historial y las copias de SKILL.md ya publicadas, que requieren revisión local.
El criterio sigue en Lab hasta evaluar también los falsos rechazos.

## Diagnóstico local y catálogo MCP

El punto de partida `d07d62a` requería inspeccionar las opciones por separado.
Se añadió `vec2context doctor` como prototipo local del grupo I. En un entorno
limpio con el wheel base y las opciones predeterminadas, ejecutar
`VEC_MCP_PROFILE=compact vec2context doctor` y repetir para cada perfil.

| Perfil | Herramientas | Bytes del catálogo JSON UTF-8 |
|---|---:|---:|
| compact | 5 | 6108 |
| standard | 12 | 54000 |
| advanced | 22 | 96052 |

Se midió la serialización local de `ToolSurface.catalog()` con `budget.encoded`.
Los clientes pueden transformar los esquemas. La medición no permite inferir
tokens facturados. Al indicar un directorio E5 ausente en la instalación base,
el diagnóstico identificó las dependencias opcionales y ambos archivos faltantes.
Las nueve pruebas en `tests/test_doctor.py` incluyen muestras sintéticas con
0, 4000 y 8192 tokens ocupados de 8192 y verifican que la bóveda sigue ausente.

## Calibración por modelo y conteo del historial

Base `087afaa`. [Datos de 93 llamadas locales](../../benchmarks/audit-token-calibration.json)
con Ollama 0.40.21, ventana 4096, semilla 2026, temperatura cero, un mensaje de
usuario, sin herramientas y generación limitada a un token. Para cada modelo
se midió un punto como sonda (incluye la plantilla y el propio punto), doce
entradas de ajuste y doce de evaluación. Los textos de evaluación son distintos
de los de ajuste. Se repiten ejemplos de inglés, español, chino, Python, JSON e
identificadores. Las repeticiones tienen distinta longitud y están correlacionadas.

La tabla cuenta subestimaciones por cada doce mensajes de evaluación.
La columna de texto usa bytes UTF-8 divididos por tres y redondeados hacia
arriba. Es la heurística interna de recuperación aplicada aquí a un mensaje
para comparar, mientras que el gestor MCP ya usa bytes y margen de protocolo.
El ajuste suma la sonda y aplica la mayor tasa residual por byte de ajuste
con un mínimo de un tercio. MAE es el error absoluto medio en tokens.

| Modelo | Texto | Texto + sonda | Ajuste | Bytes + sonda | MAE texto + sonda | MAE ajuste |
|---|---:|---:|---:|---:|---:|---:|
| MiniCPM5 2B Q4_K_M | 8 | 2 | 2 | 0 | 18,67 | 53,92 |
| Qwen2.5 Supercoder 3B Q5_K_M | 6 | 3 | 1 | 0 | 21,92 | 90,83 |
| Gemma4 E4B Q4_K_M | 7 | 3 | 1 | 0 | 22,00 | 90,42 |

El ajuste aún se queda corto hasta ocho tokens y aumenta el error medio
en los tres modelos. Queda como control experimental. No se aplica en producción.

### Reproducción con conteo conocido

Otras seis llamadas por modelo midieron el texto real de `format_selection`
para historiales sintéticos de diez bloques basados en los ejemplos de evaluación.
Se reprodujo cada contador observado con 384 y 512 tokens disponibles después
de las reservas externas. El criterio habitual de bytes más margen rechazó
los 36 casos. El contador observado más 128 tokens admitió 33, once por modelo.
Los tres descartes fueron identificadores con 384 disponibles. La prueba comprueba
la decisión con el conteo conocido, sin validar un tokenizador predictivo.
No mide calidad, latencia de un cliente real ni equivalencia con Codex o Claude.

Para repetir desde la raíz con modelos ya instalados, ejecutar para cada
etiqueta de `MODELS` en `benchmarks/token_calibration.py`

```bash
.venv/bin/python -m benchmarks.token_calibration gemma4:e4b
.venv/bin/python -m benchmarks.token_calibration gemma4:e4b --history
```

La prueba `tests/test_token_calibration.py` reproduce los contadores guardados
sin contactar con Ollama. El piloto no cambia la estimación en el servidor.

## Consolidación temporal

En `bc2f69b` el buscador ya excluía una decisión sustituida al reconstruir
SQLite. Sin embargo, una lectura directa o paginada por ID aún devolvía su
cuerpo. Además, una fusión con versiones actuales podía reutilizar una nota
inactiva. Se corrigieron ambas rutas. La revisión explícita por
`memory_evidence` conserva el contenido y las relaciones históricas.

Cada nueva fusión asigna el mismo instante a ambas revisiones antes de escribir
el diario. A partir de ese instante, incluido el límite, la revisión secundaria
queda sustituida. La recuperación tras fallo conserva esa marca. Si las fechas
retroceden o las versiones no crecen, la consulta por fecha requiere seleccionar
una versión explícita. No se reescriben historiales anteriores.

Editar una nota inactiva requiere indicar el estado incluso si solo se corrige
su texto. Las autorizaciones anteriores que normalizaban un estado omitido a
activo no sirven para reactivar una nota tras actualizar. El cambio afecta
a CLI y MCP. No requiere migración de Markdown ni de SQLite.

Con las mismas pruebas en ambas versiones pasaron 3 de 13 casos en la base y
13 de 13 después. Incluyen dos solicitudes concurrentes dentro de un proceso,
reconstrucción, retroceso del reloj, recuperación tras error de escritura y
autorizaciones sintéticas. El diario pasó además las 23 posiciones de fallo y
conflicto en `python -m benchmarks.journal`.

```bash
.venv/bin/pytest -q tests/test_memory.py tests/test_journal.py -k 'historical_boundary or inactive_even or superseded_after or inactive_update or legacy_grant or ambiguous_recorded or merge_write_error or two_agents'
```

El instante registrado describe una revisión local. Una regla puede entrar en
vigor en otra fecha. Los intervalos de vigencia independientes siguen pendientes.

## Intervalos de vigencia

Base `fe3be94`. Las fechas opcionales de L0–L3 se guardan en Markdown y se
normalizan a UTC. Las revisiones sin límites conservan su representación.
Una operación usa un único instante tras tomar el bloqueo. Se excluyen del
índice las notas futuras y vencidas al abrir la bóveda con índice. También se
comprueba la vigencia en lecturas sin índice, reglas críticas, checkpoints,
relaciones, conflictos, fusiones y selección de fuentes para habilidades.
Dos reglas con intervalos contiguos pueden compartir título. Las habilidades
publicadas fuera del servidor no se retiran automáticamente.

Con el extra events y el mismo archivo de pruebas, pasaron 5/14 en la base
(la base rechazaba todos los campos nuevos, incluidos los inválidos) y 14/14
con el cambio. El conjunto ampliado con eventos y manifiesto pasó 77/77.
Se usaron datos sintéticos, incluyendo retroceso de reloj, etiquetas horarias,
actualización autorizada, exportación, restauración y reconstrucción.

El primer prototipo consultó 3000 veces el manifiesto en 15 aperturas de 200
notas temporales sin cambios. La mediana pasó de 1,97 a 0,56 ms al comprobar
en RAM si cambió la vigencia. El control reproducible fuerza las consultas
adicionales sobre el código actual. Midió 2,44 frente a 0,66 ms y 3000 frente
a cero consultas individuales al manifiesto. Aún se comparan los intervalos
de todas las notas temporales en cada apertura incremental. Faltan pruebas
con caducidad simultánea y bóvedas grandes.

```bash
uv sync --locked --extra dense --extra events
.venv/bin/python -m benchmarks.validity
VEC_FS_EVENTS=1 VEC_INDEX_MANIFEST=1 .venv/bin/pytest -q tests/test_validity.py tests/test_events.py tests/test_record_cache.py tests/test_journal.py tests/test_usage.py
```

En `benchmarks/run.py` con hash, 24 documentos sin fechas y 29 consultas,
las seis variantes conservaron métricas de calidad y tokens. En una corrida
por versión, p95 en ms pasó de 0,149 a 0,111 (A), 0,295 a 0,350 (B), 0,588
a 0,282 (C), 0,631 a 0,441 (D), 0,551 a 0,800 (E) y 0,490 a 0,543 (F).
Las diferencias puntuales incluyen aumentos y descensos y no permiten atribuir
un cambio de velocidad al tratamiento de fechas.
