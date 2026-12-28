# Reevaluación final de Lab

La [evaluación local](BENCHMARKS.md) cubre almacenamiento con eventos, recuperación hash y E5, contexto, ANN con CatBoost, escala y pruebas con modelos locales. El [informe de Lab](audits/AUDIT_LAB_FINAL.md) enlaza los datos. El [plan externo](CODING_LAB.md) queda separado.

Se registran los ensayos de retirada individual y combinada de componentes en [ablación](ablation.md), la comparación de listas y el rescate léxico en [selección de evidencia](retrieval-recheck.md). El rescate puede añadir distractores y gastar más tokens. Antes de activarlo, repetir con proyectos independientes, medir respuestas correctas y coste, y cruzarlo con deduplicación y presupuestos de 320 y 800 tokens.

El [estudio de comunicación](communication.md) mide JSON, MessagePack, perfiles MCP, reutilización de validadores y formatos de lectura. Antes de promover un cambio, repetir con clientes independientes, invalidación de esquemas, respuestas erróneas, ítems anidados, concurrencia, bóvedas grandes y datos multilingües. Conservar el aislamiento, los avisos de evidencia y los dos canales de salida MCP.

Una función desactivada por defecto conserva su prueba y su hipótesis.
Registrar aquí cada nueva opción, su debilidad y el cambio que podría corregirla.
El piloto de almacenamiento sirve para validar el método y debe repetirse entonces.

## Matriz que se debe repetir

| Componentes | Debilidad a volver a medir | Interacción y controles |
|---|---|---|
| Identificadores de código | Mayor coste de tokens y coincidencias por fragmentos genéricos | Comparar VEC_CODE_TERMS=0 y 1 con benchmarks/code_identifiers.py, run.py y progressive_eval.py. Repetir con E5, MMR, filtros y repositorios independientes antes de promover. |
| Evidencia de habilidades L4 | Dos archivos diferentes pueden repetir una afirmación y dos verificaciones independientes pueden compartir archivo | Repetir con off, warn y strict, contadores auxiliares, contradicciones, selectores y cambios tras publicar. Medir falsos rechazos y coste de releer fuentes. |
| Conteo local del historial | Plantilla incorrecta, coste del tokenizador y sobreestimación de identificadores | Repetir el piloto con tokenizadores del cliente antes de insertar y contadores posteriores, comparando bytes, sonda y ajuste. Cruzar con reservas, compactación y cambios de modelo. Rechazar cualquier desbordamiento. |
| Vigencia de L0–L3 | Cambios del reloj y coste de muchas notas con fechas | Repetir límites, respaldo, conflictos, perfiles y recuperación con y sin eventos y manifiesto. Cruzar con HNSW, caché grande, reglas por ámbito y revisión de habilidades. Medir aperturas sin cambios y caducidad simultánea masiva. |
| Diagnóstico local | Un proceso separado desconoce el gasto acumulado del servidor | Comparar el plan y la acción de la muestra con el host en los tres perfiles, con reservas manuales, compactación, telemetría vencida y cambios de permisos. Comprobar privacidad y tamaño del catálogo. |
| Diario de recuperación | Cambios externos durante recuperación y publicación | Repetir las 23 posiciones de fallo de `benchmarks.journal` junto con las pruebas de salida abrupta, contadores, manifiesto, eventos e índice reconstruido. |
| Contadores auxiliares | Apertura con muchos archivos y coste de escritura | Markdown y seguimiento apagado frente a auxiliares, sin eventos y con ellos, con manifiesto y sin él. Repetir con historiales largos y bóvedas frías. |
| Manifiesto, caché de registros y caché grande | RAM, tamaño de SQLite, escrituras de metadatos y arranque | Alternar caché y eventos. Forzar pérdida de eventos, edición conservando mtime, borrado, reemplazo y reconstrucción. Medir también por encima de los límites de caché. |
| Duplicados, búsqueda temática, MMR, intención y expansión | Pérdida de excepciones y contaminación temática | Comparar búsqueda base, cada filtro y combinaciones con vigencia y verificación. Incluir cambios de tema y contradicciones. |
| Exacta, HNSW, cuantización, E5 y ventanas | Pérdida de recall, carga inicial y uso de RAM | Medir con índice frío y reutilizado, candidatos filtrados y copias reconstruidas. Separar costes de indexar y consultar. |
| Cobertura, parada, progresiva y relaciones | Una excepción puede reutilizar los términos de la regla | Repetir las cuatro variantes, variar profundidad de 0 a 3 y probar las nuevas señales de vigencia. Conservar la parada léxica rechazada como control de laboratorio, fuera del host. |
| Historial, selección adaptativa, formatos, perfiles y selectores | Generalización, truncamiento, sobreajuste y fallos de herramientas | Cruzar formatos con familias de modelos y presupuestos. Evaluar reglas, logística, árboles, GBDT, bandit y Pareto en proyectos reservados separados del ajuste. |
| Telemetría, reservas dinámicas, compactación, aislamiento y hooks | Contabilidad, reintentos y recuperación de L0 | Ventanas vacías, parciales, saturadas y desbordadas, telemetría caducada y sesiones simultáneas. Repetir las pruebas de integración con clientes disponibles. |

## Ejecución reproducible

Preparar un entorno de evaluación con `uv sync --locked --extra dense --extra events`
en Linux. El bloque ANN usa CatBoost 1.2.8, como el workflow opcional. Usar solo
pesos locales verificados y modelos ya instalados. Ejecutar desde la raíz.

```sh
export VEC_HOME="$(mktemp -d)"
.venv/bin/pytest -q
.venv/bin/python -m benchmarks.lab_recheck > "$VEC_HOME/checks.json"
```

Se puede seleccionar una o varias familias con `--suite storage`, `--suite context`,
`--suite retrieval` o `--suite ann`. Añadir `--e5 RUTA_LOCAL` para ventanas y repetir
`--model ETIQUETA_LOCAL` para cada piloto Ollama. El programa separa las bóvedas y
elimina las variables VEC heredadas. Registra por separado las pruebas medidas,
pendientes, bloqueadas y fallidas. La falta de un requisito solicitado o un fallo
devuelve un código de error después de ejecutar las demás pruebas.

El programa agrupa bancos existentes. La matriz incluye además pruebas que deben
ejecutarse por separado, especialmente sesiones largas, nuevas combinaciones y
proyectos reservados. Un informe con resultados pendientes no cierra la fase.
Revisar la lista de controles del código al finalizar para incluir opciones nuevas.

## Cómo decidir

1. Fijar el commit, versiones, equipo, presupuestos, semillas y evaluadores antes de medir.
   Repetir el control original en el mismo equipo. No ajustar con las tareas reservadas.
2. Comparar control, A, B y A+B. Para una métrica determinada, calcular la interacción
   como `(A+B − B) − (A − control)`. Medir si A sigue aportando valor cuando B está activo.
   Repetir la prueba quitando una función a la vez de la configuración completa.
3. Reportar tareas correctas, excepciones perdidas, abstención, aislamiento,
   tokens por éxito, latencia p50/p95/p99, RAM, almacenamiento y variación entre
   proyectos. Distinguir inferencia real de recuperación y costes estimados.
4. Exigir integridad y privacidad. Una pérdida de reglas críticas impide la promoción.
   Si una función solo mejora en combinación, estudiar una activación conjunta
   reversible. Si falta evidencia, mantenerla en Lab. Registrar la decisión por
   componente y enlazar los datos del nuevo commit.

## Segunda medición de las propuestas abiertas en 8922197

La [reevaluación de 36 propuestas](audits/AUDIT_RECHECK_36.md) incluye los 17 bancos
locales, eventos y ANN, 112 llamadas Qwen, 5000 notas con cambio de vigencia,
código real con MMR y la reproducción del control léxico rechazado.
Repetir `benchmarks.remaining` al cambiar la envoltura de respuestas.
Repetir `benchmarks.expiry_wave` para cambios en el índice, los contadores
y las cachés. El ensayo `benchmarks.repo_identifiers` requiere el commit
base completo. La [prueba de búsqueda con E5](BENCHMARKS.md#retrieval) se ejecutó localmente. Quedan pendientes proyectos reservados y sesiones
reales con telemetría de cliente.

### Referencias de implementación verificadas por el host

[Selección explícita](CHECKED_REPLAY.md) con y sin ejemplos del contrato actual.
Repetir [el protocolo](audits/AUDIT_CHECKED_REPLAY.md) con proyectos independientes,
candidatos reales y orden contrabalanceado. Cruzar eventos y caché ampliada con
ediciones, vencimientos y borrados durante las pruebas. Exigir una mejora
reproducible frente a la última versión y al contexto sin código, sin pérdidas
de L0, aislamiento ni validez y con coste total por éxito aceptable. Conservar
las variantes con límite de salida ampliado separadas del piloto inicial.

La [evaluación de apertura y búsqueda](audits/AUDIT_BOTTLENECKS.md) separa la caché
ampliada del uso de eventos. En futuras reevaluaciones conservar ambos casos
y medir memoria y latencia con historiales grandes y cambios masivos.

## Ablación de recuperación y caché

[Protocolo, resultados y reproducción](ablation.md). Conservar las variantes en
`benchmarks/ablation.py`, `ablation_api.py` y `ablation_holdout.py`. Antes de
cambiar el ranking, repetir con y sin vectores, corte relativo y deduplicación
por separado y combinados. Verificar los presupuestos de 320 y 800, falsos
positivos, evidencia repetida, notas largas, E5 y latencia de la API. Repetir
con confianza e importancia heterogéneas y tareas de generación independientes.
Mantener la caché bajo prueba con edición externa y aperturas frías. Resolver
las propuestas de REVIEW_SYNTHESIS.md antes de promover o retirar variantes.

## Corte adaptativo y deduplicación diferida

[Resultados y comandos](retrieval-recheck.md). Las propuestas F, G, J y L de
[la síntesis](REVIEW_SYNTHESIS.md) requieren separar equivalencia, cobertura,
coste y éxito de generación. Se conserva el ranking base. La opción
`VEC_ADAPTIVE_CUTOFF=1` queda en Lab. El control amplio `broad` se reproduce
en `benchmarks.cutoff_recheck` y con `benchmarks.adaptive_reader --broad`.
Repetir las variantes aisladas y combinadas con pesos, vectores y deduplicación
antes de promoción. Incluir consultas largas de una sola fuente, negativos,
coincidencias parciales, corpus externos independientes y más modelos pequeños.
La coincidencia de dos términos puede seguir capturando distractores frecuentes.
