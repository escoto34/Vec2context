# Evaluación independiente de las propuestas para Vec2context

Base común `362fb98`. Se agruparon 102 entradas de seis informes por su decisión principal. Los identificadores solo tienen sentido junto con el autor. Se normalizaron en memoria los escapes Markdown del JSON de Copilot para leerlo sin modificar el original. El total cuenta propuestas por autor, incluidas coincidencias. Cada fila del inventario conserva el título original. Las prioridades son juicios técnicos. Solo se contrastaron en código los hallazgos señalados y se ejecutó el microcaso del árbol.

## Estado de las rondas de evaluación

La [ronda posterior a la matriz](audits/AUDIT_REVIEW_FOLLOWUP.md) compara identificadores, formato explícito del host, validación de regresiones, pruebas de parsers y borrado recuperable. El [inventario](REVIEW_IMPLEMENTATION_MATRIX.md) mantiene abiertas las dependencias de datos externos.

Los grupos G y J tienen una [ablación de cuatro variantes](audits/AUDIT_COVERAGE.md).
La parada léxica queda descartada para el host. D incluye ya la corrección del
árbol descrita abajo. Sigue pendiente validar en repositorios independientes.
La [segunda ronda](audits/AUDIT_GENERALIZATION.md#integridad-del-contexto-frente-a-0229e99) aborda la entrega de reglas, la confirmación de restauración y el bloqueo de telemetría de A, B y C. H incluye [pruebas de interrupción del diario](audits/AUDIT_GENERALIZATION.md#recuperación-de-lotes-frente-a-f6e40b8). Quedan pendientes la revisión de anclas de evidencia y la vigencia de las afirmaciones. F tiene [mediciones de escritura y apertura](audits/AUDIT_USAGE.md) y una opción experimental para contadores. El [manifiesto incremental](audits/AUDIT_MANIFEST.md) está en Lab. La [reevaluación final](LAB_RECHECK.md) sigue pendiente hasta completar las propuestas restantes. E requiere calibración por cliente y K
pruebas temporales. L sigue aplazado. La inclusión en el inventario no significa
que se haya implementado cada propuesta.

K cuenta con una [prueba de vigencia de habilidades](audits/AUDIT_GENERALIZATION.md#respaldo-de-habilidades). Quedan abiertas la dependencia semántica y la evaluación con proyectos independientes.

I ya tiene [diagnóstico local](../README.md#install) con pruebas de privacidad y configuración incompleta. Incluye la medición del catálogo solicitada en E. Siguen pendientes la calibración por cliente y la consolidación de las opciones dispersas.

E incluye [93 mediciones locales y reproducción de conteos de historial](audits/AUDIT_GENERALIZATION.md#calibración-por-modelo-y-conteo-del-historial). Queda validar el conteo previo con las plantillas y telemetría de clientes reales.

K incluye [consolidación temporal](audits/AUDIT_GENERALIZATION.md#consolidación-temporal) y pruebas de concurrencia. Los [intervalos de vigencia](audits/AUDIT_GENERALIZATION.md#intervalos-de-vigencia) están en Lab. Las excepciones por ámbito (`vec2context/scope.py`, `tests/test_scope_exceptions.py`) y la consolidación semántica determinista con cola de revisión y protección anti-autoverificación (`vec2context/consolidation.py`, `vec2context review-queue`, `tests/test_consolidation.py`) ya están implementadas. La configuración tipada `VEC_*` (`vec2context/settings.py`) quedó integrada en `doctor.py`. La matriz completa de las 102 propuestas se mantiene en [REVIEW_IMPLEMENTATION_MATRIX.md](REVIEW_IMPLEMENTATION_MATRIX.md).

## Orden de trabajo y condiciones de aceptación

| Grupo | Decisión | Prueba que decide |
|---|---|---|
| A | Primero, preservar texto y reglas L0 en la entrega al cliente | Colocar una excepción después del carácter 240, usar Python indentado, tablas y expresiones con barras. Exigir fidelidad o aviso estructurado de incompletitud y abstención ante reglas esenciales incompletas. Respetar el presupuesto. |
| B | Primero, comunicar estado y cobertura con campos compatibles | Cambiar el idioma del mensaje y recortar la respuesta bajo presión. Solo restaurar el checkpoint exacto con L0 completa. Conservar compatibilidad con servidores anteriores mediante negociación o fallo conservador. Posponer la división general de módulos. |
| C | Primero, recuperar la sincronización del host | Simular muestra ausente, caducada, revisión en conflicto y medición fresca. Exigir que el host legítimo se recupere sin habilitar lecturas de contenido con telemetría inválida. Probar contención por separado. |
| D | Corregir el árbol en Lab antes de acelerar o persistir selectores | Comparar cada corte con un cálculo exhaustivo, invertir etiquetas, permutar filas y probar empates. Después perfilar entrenamiento. Validar persistencia solo con aislamiento por proyecto y modelo. |
| H | Revisar integridad antes de cambiar almacenamiento | Interrumpir importación, borrado y recuperación en cada frontera de escritura sobre bóvedas sintéticas. Verificar idempotencia, anclas, permisos y ausencia de reapariciones. Las propuestas de seguridad requieren pruebas propias. |
| J | Preparar evaluación independiente antes de promover funciones | Separar repositorios de ajuste y evaluación. Parear tarea, semilla y modelo, usar pruebas ocultas y registrar evidencia efectivamente entregada, éxito, errores y coste por éxito. Medir diferencias con intervalos por tarea. |
| F | Perfilar escrituras y apertura antes de añadir índices | Comparar seguimiento de uso activado y desactivado con historiales crecientes. Medir bytes escritos, p95 y RAM. Simular eventos perdidos y verificar reconstrucción desde Markdown. Rechazar pérdida de cambios externos o alteraciones de ranking sin justificar. |
| E | Lab para calibración de tokens | Comparar por cliente la estimación y los contadores reales en código y varios idiomas. Mantener reserva conservadora ante ausencia de medición. Rechazar desbordamientos. |
| G | Lab para selección de conjuntos completos de evidencia | Comparar ranking individual, cobertura y cobertura con coste marginal bajo idéntico presupuesto. Medir reglas completas, abstenciones, errores y tareas resueltas. Incluir tareas sin evidencia y casos con excepciones. |
| I | Prototipo de diagnóstico local | Mostrar configuración efectiva y motivo de abstención sin contenido, rutas privadas ni secretos. Probar instalaciones incompletas. |
| K | Investigación sobre vigencia y consolidación | Simular cambios de requisitos, excepciones por ámbito y múltiples agentes. Exigir que una inferencia repetida nunca se convierta automáticamente en hecho. |
| L | Aplazar prefetch, nuevos modelos de ranking, ampliaciones ANN y podas de Lab | Exigir un cuello medido o una ablación independiente que justifique cada coste o retirada. No introducir llamadas externas obligatorias. |

## Qué confirmó la revisión de código

- En `api.py:613` la ruta de notas prioritarias toma los primeros 240 caracteres. El contador de acortamientos posterior cubre la sustitución por una referencia. El corte inicial puede perder una excepción aunque sobre presupuesto. En `representation.py:38–49,165–166` los formatos compactos normalizan espacios y TOON sustituye barras verticales. JSON conserva el texto recibido, pero no puede recuperar lo ya omitido.
- En `compaction.py:99–103` la transición a restaurado depende de una frase en español y de encontrar el cuerpo del checkpoint. Un indicador positivo de completitud evitaría depender de redacción.
- En `budget_client.py:21–32` la sincronización consulta primero el estado. En `api.py:906–920` una muestra pasiva obsoleta bloquea esa consulta. El bloqueo afecta a ese recorrido del cliente. La llamada directa de sincronización tiene una ruta distinta.
- En `api.py:439–440,577,588` la lectura completa o la primera página pueden guardar contadores. Ya existe `VEC_TRACK_USAGE=0`. Usarlo como control experimental antes de diseñar otra capa de persistencia.
- Gemini PERF-003 y MiMo PERF-001 proponen sacar la suma de cuadrados del bucle. En `success_orchestrator.py:287–300` también faltan los primeros `min_leaf - 1` valores del acumulador izquierdo. Precalcular la suma de cuadrados no corrige ese error. Incluso tras hacerlo quedan la ordenación y las copias de particiones al mejorar el corte.

## Contraste de las 16 propuestas de GitHub Copilot

Las 16 encajan en los doce grupos existentes. Se conservan por autor para mantener la trazabilidad. La aportación que priorizaría es evaluar por separado qué evidencia falta y cuándo conviene detener una búsqueda. No promovería la utilidad marginal directamente a Core.

| Afirmación | Contraste en la base revisada | Decisión |
|---|---|---|
| El modo F puede reordenar resultados | `retrieval.py:461–480` multiplica por confianza, importancia y nivel antes del corte. Que cambie el orden no demuestra una pérdida de calidad. | Comparar con y sin multiplicador, manteniendo candidatos y presupuesto. Medir qué restricciones salen del conjunto final. |
| El uso frecuente favorece recuerdos antiguos | El ranking F no utiliza `uses`. En `api.py:771` sí se usa para elegir relaciones. | No añadir decaimiento al ranking por este motivo. Evaluar sesgo en la selección de relaciones. |
| La expansión tiene un límite de 64 | `relations.py:21–33` cuenta enlaces examinados, incluidos duplicados. No equivale a 64 resultados ni a 64 consultas SQL. | Medir cobertura perdida en grafos con ciclos antes de cambiar el límite. |
| La caché admite 250 000 notas | `store.py:353` establece también un límite de 256 MiB en el modo grande. | No interpretar el máximo como rendimiento demostrado. Medir aperturas, invalidación y RAM por proceso. |
| El ámbito completo puede incluir notas ajenas a la consulta | `orchestrator.py:27–56` filtra por elegibilidad y presupuesto, sin exigir coincidencia temática. Es una opción explícita dentro del mismo ámbito. | Medir interferencia entre tareas. Esto por sí solo no demuestra fuga entre proyectos. |

### Experimento recomendado para el grupo G

Cruzar dos factores en cuatro variantes. El primero compara la selección actual con cobertura por conjunto (RET-001 y CTX-002). El segundo compara la parada actual con parada por coste marginal (EXP-002). Mantener modelo, formato, presupuesto, semillas y corpus constantes. Usar pruebas ocultas para puntuar el resultado sin entregar al selector la lista de hechos esperados.

Combinar tareas con regla y excepción en documentos distintos, consultas sin respuesta y cambios de tema. Registrar evidencia entregada, tareas resueltas, abstenciones incorrectas, rondas, coste por éxito y p95. Una excepción crítica perdida impide la promoción. Si solo disminuyen las rondas y cae el éxito, rechazar el cambio. Evaluar el compilador completo (EXP-003) únicamente después de aislar el efecto de cada factor.

## Reproducción mínima del error del árbol

Ejecutado con el código de la revisión base, sin entrenar un modelo externo.

```python
from vec2context.success_orchestrator import _build_tree

for first in (1, 0):
    labels = [first] * 4 + [1 - first] * 8
    tree = _build_tree([[i] for i in range(12)], labels, list(range(12)),
                       depth=0, max_depth=1, min_leaf=4, prior=0.5)
    print(first, tree.threshold)
```

Se obtuvo 7.5 para la primera orientación y 3.5 para la inversa. El único corte perfecto es 3.5 en ambas. Esto demuestra un fallo del selector experimental. Su impacto sobre respuestas generativas todavía no se ha medido.

## Inventario de propuestas

El grupo indica el experimento o decisión al que remitir cada idea. No implica aprobar todos los detalles del diseño original.

| Informe | ID | Propuesta | Grupo |
|---|---|---|---|
| deepseek | ARCH-001 | Contrato de respuesta versionado y semántica uniforme de ok, presupuesto y autoridad | B |
| deepseek | PERF-001 | Lecturas puras y contabilidad de uso sin reescritura de Markdown | F |
| deepseek | PERF-002 | Catálogo persistente e indexación incremental con lecturas compartidas | F |
| deepseek | CTX-001 | Contabilidad de tokens calibrada por modelo con presupuesto defendible | E |
| deepseek | CTX-002 | Representación fiel, compacta y sin truncar identificadores | A |
| deepseek | RET-001 | Calibración de recuperación híbrida y abstención basada en margen y estabilidad | G |
| deepseek | RET-002 | Indexación y ranking conscientes de código y estructura de repositorio | G |
| deepseek | MEM-001 | Lápidas y ciclo de vida completo de borrado y checkpoints | H |
| deepseek | SEC-001 | Recuperación de journal sin efectos ejecutables automáticos | H |
| deepseek | ORCH-001 | Reparación y simplificación del orquestador adaptativo | D |
| deepseek | UX-001 | Diagnóstico estructurado y trazabilidad de decisiones de contexto | I |
| deepseek | EVAL-001 | Protocolo experimental preregistrado con evaluación pareada y datos realistas | J |
| deepseek | EVAL-002 | Estudio factorial del cruce modelo pequeño con Vec2context frente a modelo grande | J |
| deepseek | EXP-001 | Memoria bitemporal con contradicciones y validez temporal explícitas | K |
| deepseek | EXP-002 | Compilador determinista de contexto por tarea con presupuesto inverso | G |
| deepseek | ARCH-002 | Consolidación de mecanismos adaptativos y presupuesto de complejidad | D |
| gemini | CTX-001 | Representación compacta sin pérdida por defecto y eliminación del enrutamiento por nombre de modelo | A |
| gemini | PERF-001 | Separar contadores de uso (uses/accessed) del archivo Markdown autoritativo | F |
| gemini | RET-001 | Evitar truncamiento silencioso a 240 caracteres de reglas L0 fijadas en context_retrieve | A |
| gemini | PERF-002 | Escape reversible en TOON y contabilidad incremental en progressive.py y orchestrator.py | A |
| gemini | PERF-003 | Corregir O(d*n^2) en _build_tree, entrenamiento redundante y persistencia real en success_orchestrator.py | D |
| gemini | RET-002 | Abstención consciente de similitud semántica E5 en progressive.py | G |
| gemini | EVAL-001 | Registro individual sanitizado JSONL y evaluación multiarchivo fuera de muestra | J |
| gemini | ARCH-001 | Consolidar la configuración dispersa (35+ variables VEC_*) en un único módulo tipado | I |
| gemini | RET-003 | Alcance por documento del umbral vectorial y expansión de grafo más allá del primer resultado | G |
| gemini | SEC-001 | Anclas de evidencia por rango de líneas | H |
| gemini | CTX-002 | Calibración opcional del estimador de tokens y exposición de catalog_bytes() | E |
| gemini | PERF-004 | Extra opcional ann en pyproject.toml y evaluación de cuantización INT8 por fila | L |
| gemini | MEM-001 | Metadatos bi-temporales ligeros (valid_from, valid_until, superseded_by) | K |
| gemini | ARCH-002 | Separar inferencia ONNX fuera de LOCK_EX y evaluar LOCK_SH para lecturas | F |
| gemini | EXP-001 | Compilación de contexto consciente de restricciones (Constraint-Aware Context Compilation) | G |
| gemini | EXP-002 | Valor Esperado de Recuperación (EVR) y puente opcional con RepoMap/LSP externos | G |
| hy4 | CTX-001 | Rebase alcanzable con telemetria ausente u obsoleta | C |
| hy4 | SEC-001 | Filtro de escritura separado del filtro de consulta | H |
| hy4 | CTX-002 | Asignacion del presupuesto por utilidad marginal | G |
| hy4 | CTX-003 | Prefetch y working set anticipado de handles | L |
| hy4 | SEC-002 | Vigencia tipada y renovacion de anclas | H |
| hy4 | PERF-001 | Manifiesto persistente por archivo con digest verificado | F |
| hy4 | PERF-002 | Revisiones en almacenamiento append-only separado | F |
| hy4 | ARCH-001 | Planificador unico de contexto | B |
| hy4 | ARCH-002 | Nucleo como biblioteca y adaptadores delgados | B |
| hy4 | RET-001 | Recuperacion por conjuntos completos de evidencia | G |
| hy4 | RET-002 | Indexacion contextual determinista sin LLM | G |
| hy4 | RET-003 | Reranking local opcional con presupuesto explicito | L |
| hy4 | RET-004 | Recuperacion por identificadores y analisis de codigo ligero | G |
| hy4 | MEM-001 | Memoria de restricciones con vigencia, ámbito y excepciones | K |
| hy4 | MEM-002 | Consolidacion episodio a hecho guiada por el host | K |
| hy4 | MEM-003 | Memoria de errores y soluciones fallidas | K |
| hy4 | EVAL-001 | Contabilidad de tokens del proveedor integrada | E |
| hy4 | EVAL-002 | Matriz multi-sesion con repositorios reales y ablaciones factoriales | J |
| hy4 | UX-001 | Configuracion minima con explicacion de recuperacion | I |
| mimo | ARCH-001 | Estado estructurado para context_resume (eliminar contrato por cadena de mensaje) | B |
| mimo | ARCH-002 | Persistir y cargar el estado entrenado del selector o retirar save_model_state | D |
| mimo | ARCH-003 | Contrato de concurrencia explicito: error tipado de bloqueo y lectores paralelos | C |
| mimo | ARCH-004 | Manifiesto persistente de metadatos para apertura sub-lineal | F |
| mimo | PERF-001 | Precomputar total_sq en _build_tree | D |
| mimo | PERF-002 | Suite de regresion de rendimiento en CI | J |
| mimo | RET-001 | Unificar el presupuesto con un tokenizador real opcional | E |
| mimo | RET-002 | Particion out-of-sample e inferencia estadistica en benchmarks de recuperacion | J |
| mimo | CTX-001 | Presupuesto restante visible en cada respuesta de recuperacion | B |
| mimo | CTX-002 | Validacion end-to-end del ciclo de compactacion en clientes reales | C |
| mimo | EVAL-001 | Evaluacion generativa end-to-end con diseno pareado y estadistica declarada | J |
| mimo | EVAL-002 | Gate de promocion Core/Lab automatizado | J |
| mimo | SEC-001 | Property-based testing y fuzzing de journal, recuperacion y parsers | H |
| mimo | UX-001 | vec2context doctor: diagnostico unificado de configuracion | I |
| mimo | SIM-001 | Reducir selectores de exito y formatos de representacion sin evidencia | L |
| mimo | MEM-001 | Consolidacion por lotes con cola de revision | K |
| mimo | EXP-001 | Contabilidad de evidencia entregada como metrica central del presupuesto | J |
| mimo | EXP-002 | Compilacion de skills L4 desde trazas verificadas | L |
| mimo | EXP-003 | Caducidad de notas ligada a la huella de los archivos que citan | H |
| muse | PERF-001 | Presupuesto con tokenizador real del host y contabilidad incremental en todas las rutas | E |
| muse | ARCH-001 | Descomponer api.execute y Vault.open en servicios con autorización centralizada | B |
| muse | ORCH-001 | Un solo selector calibrado con log de recompensas; retirar árbol/GBDT/Pareto | D |
| muse | EVAL-001 | Evaluación confirmatoria held-out multisessión con coste por tarea resuelta | J |
| muse | RET-001 | Selección de conjunto de evidencias por utilidad marginal sobre facetas | G |
| muse | CTX-001 | Puerta de valor esperado: decidir no recuperar antes de gastar contexto | G |
| muse | SEC-001 | L0 anclada por defecto y cadena de procedencia verificable (anti-autorrefuerzo) | H |
| muse | REP-001 | Formato de presentación calibrado por sonda del host, sin hardcode por familia | A |
| muse | MEM-001 | Validez temporal de afirmaciones: intervalos, supersesión y exclusión del índice | K |
| muse | RET-003 | Segmentación de identificadores de código y símbolos bajo demanda (integraciones externas) | G |
| muse | UX-001 | Doctor de configuración y ejemplos de host copiables por cliente | I |
| muse | PERF-002 | Apertura incremental con manifiesto persistente verificado por contenido | F |
| muse | RET-002 | Fragmentos multi-ventana con agregación por cobertura (no solo max) | G |
| muse | MEM-002 | Procedencia por principal y sesión, con espacios privados opt-in | K |
| muse | PERF-003 | Lectores concurrentes con snapshots inmutables y WAL de solo lectura (solo servidor persistente) | F |
| muse | EXP-001 | Working-set predictivo acotado (prefetch estructural con auto-apagado anti-thrashing) | L |
| copilot | ARCH-001 | Separar RetrievalPlanner, EvidenceGate y ContextAssembler | B |
| copilot | RET-001 | Optimizar conjuntos completos por cobertura marginal | G |
| copilot | MEM-001 | Tipos semánticos y vigencia de memoria | K |
| copilot | CTX-001 | Representación mínima suficiente por tarea | A |
| copilot | SEC-001 | Modelo de confianza compuesto | H |
| copilot | PERF-001 | Conteo incremental de manifest y candidatos | F |
| copilot | PERF-002 | Caché persistente de consultas | F |
| copilot | RET-002 | Abstención calibrada por suficiencia | G |
| copilot | SEC-002 | Canal obligatorio de datos no confiables | H |
| copilot | ARCH-002 | Biblioteca embebible y servicio opcional | B |
| copilot | MEM-002 | Olvido reversible y retención | K |
| copilot | CTX-002 | Presupuesto por utilidad marginal | G |
| copilot | EVAL-001 | Banco end-to-end independiente | J |
| copilot | EXP-001 | Working set predictivo | L |
| copilot | EXP-002 | Parada por coste marginal | G |
| copilot | EXP-003 | Context compiler mínimo suficiente | G |

La [reevaluación de las 36 propuestas abiertas en 8922197](audits/AUDIT_RECHECK_36.md)
separa las capacidades medidas de los objetivos aún parciales y actualiza
la matriz sin cambiar los valores predeterminados.
