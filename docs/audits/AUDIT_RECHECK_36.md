# Reevaluación de las 36 propuestas abiertas en 8922197

Los números de fila corresponden a la [matriz de 102 propuestas](../REVIEW_IMPLEMENTATION_MATRIX.md).
La revisión cubre las 15 parciales y las 21 experimentales que figuraban en
esa revisión. Distinguimos la idea original de la parte que existe en código.
Los [resultados locales](../../benchmarks/audit-recheck-36.json) incluyen mediciones
con trabajos concurrentes. Las latencias son orientativas. Ningún resultado
de estos corpus determina por sí solo una configuración universal.

## Decisiones por propuesta

| Fila | Decisión y evidencia |
|---|---|
| 2 | Mantener contadores auxiliares como opción explícita de Core. Con historiales largos reducen reescrituras, pero añaden archivos que reconciliar. El seguimiento apagado sigue disponible. |
| 3 | Mantener el manifiesto en Lab. Un digest previo no sustituye la comprobación de cambios externos. La sincronización puede escribir durante una lectura. |
| 6 | Mantener la calibración de abstención en Lab. En las consultas negativas la progresiva acierta 8/10. La muestra no permite fijar márgenes universales. |
| 7 | Mantener la indexación estructural parcial. Los 240 símbolos del repositorio permiten probar identificación, pero no resolución de referencias AST/LSP. |
| 10 | Conservar las reglas como alternativa determinista. Las pruebas de selectores verifican el cálculo, pero no la probabilidad real de resolver tareas. |
| 12 | Mantener parcial la evaluación pareada. El piloto nuevo usa cuatro semillas y ejemplos compartidos, sin proyectos independientes reservados. |
| 14 | Conservar los intervalos como opción explícita de Core. El ensayo de 5000 notas valida el cruce de fechas. La consulta histórica por fecha de registro no es una consulta bitemporal general. |
| 21 | Conservar la corrección del árbol. No persistir un selector hasta disponer de validación por modelo y proyecto y una política de invalidación. |
| 22 | Mantener parcial la abstención semántica. Los pilotos con hash no calibran distancias de E5. Falta un modelo E5 local verificado. |
| 23 | Mantener parcial. Se publican agregados sin conversación. Faltan trazas de tareas externas autorizadas y un conjunto reservado. |
| 25 | Mantener la expansión por relaciones en Lab. El piloto enlazado no cubre grafos densos. Un umbral por documento requiere evaluación separada. |
| 26 | Mantener parcial. Las anclas de archivo, commit y valor no delimitan rangos de líneas. Un cambio de contexto fuera del rango puede alterar el significado. |
| 27 | Conservar los bytes del catálogo como diagnóstico. La conversión de bytes a tokens sigue en Lab por subestimaciones previas. |
| 28 | Mantener ANN en Lab. INT8 pierde vecinos y el coste de construcción depende de reutilizar el índice. CatBoost se probó por separado, sin añadirlo al entorno base. |
| 35 | Mantener la asignación por cobertura en Lab. Mejora el caso dividido y deja errores en excepciones. |
| 38 | Mantener el manifiesto por archivo en Lab. La transición de 5000 notas sin eventos fue más lenta con la opción activa. |
| 40 | Mantener parcial la unificación del planificador. El host conoce su ventana, el servidor controla los datos. Conservar esos límites de confianza. |
| 42 | Mantener los conjuntos de evidencia en Lab. En Qwen la recuperación completa de hechos divididos pasó del 50 al 100 %, con 2/4 respuestas correctas. |
| 43 | Mantener parcial el contexto de código. Combinar MMR con expansión no recuperó las pérdidas en nombres literales. |
| 45 | Mantener VEC_CODE_TERMS desactivado. Se benefician los nombres mixtos separados a costa de otras consultas. |
| 54 | Mantener el bloqueo exclusivo. La recuperación y SQLite pueden escribir al abrir. Falta medir contención multiproceso antes de separar lectores. |
| 58 | Conservar el contador opcional del host en Lab. Los conteos posteriores de Ollama no prueban la exactitud de una predicción previa del cliente. |
| 59 | Mantener parcial la partición externa. Los nombres provienen de un repositorio real y las consultas se generan mecánicamente. |
| 60 | Implementada por petición explícita. El indicador se añade después de ajustar la respuesta. Ninguno de los 14 pares perdió reglas ni checkpoints. |
| 62 | Mantener parcial la evaluación generativa. Las 112 llamadas nuevas miden respuestas breves, sin sesiones extensas de desarrollo. |
| 63 | Mantener el control de regresiones en CI. La promoción automática carece de validación externa suficiente. |
| 68 | Mantener el registro separado de cobertura y acierto. Qwen falló cuatro casos autónomos aun recibiendo evidencia completa. Falta medir proyectos largos. |
| 72 | Mantener parcial la separación de servicios. El cálculo del margen opcional vive en BudgetManager. No se movieron los controles de autorización. |
| 75 | Mantener la selección por facetas en Lab. No se observó una mejora general en los casos con excepciones. |
| 76 | Mantener la recuperación preventiva configurable. Se necesita una muestra representativa de consultas irrelevantes para estimar el coste de activación. |
| 78 | Mantener parcial. El host elige el formato. Los bytes y la procedencia conservada no identifican el mejor formato generativo. |
| 83 | Mantener parcial. Se corrigió el desplazamiento de ventanas al expandir identificadores. La agregación por cobertura entre ventanas sigue pendiente. |
| 91 | Conservar revisión estricta como opción del operador. La puntuación de confianza compuesta sigue en Lab. Huellas diferentes no garantizan independencia. |
| 92 | Mantener los cambios incrementales del manifiesto en Lab. Cuando todas las notas cambian de vigencia se pierde el beneficio de aperturas calientes. |
| 93 | Mantener parcial. Ya hay caché de registros y eventos, pero no una caché persistente de consultas. Antes de introducirla hace falta invalidación por vigencia, ámbito y evidencias. |
| 94 | Mantener la abstención por suficiencia en Lab. La parada léxica pierde todas las excepciones de la prueba. El control rechazado sigue disponible. |

## Qué cambió y qué sigue en Lab

**Presupuesto visible.** En los perfiles estándar y avanzado, las dos lecturas
aceptan `include_remaining=true`. La estimación es conservadora y posterior al
coste del mensaje. Se añade al final solo si cabe. Antes de implementar, las
cuatro pruebas iniciales del contrato fallaban. En 14 pares de consultas a
siete ocupaciones de una ventana de 8192 con reserva de 512, el campo apareció
en nueve respuestas y costó 27–28 bytes adicionales en cada una. Los catálogos
estándar y avanzado crecieron 427 bytes cada uno. El compacto conservó 6115
bytes. La estimación no acredita que el cliente permita otra lectura.

**Almacenamiento.** Los 17 bancos de las cuatro suites se completaron con
dependencias locales. El manifiesto redujo la mediana de apertura sin caché de
949 a 856 ms en 2000 notas. En 500 notas con eventos, seguimiento normal y
caché caliente, la apertura pasó de 2,37 a 3,84 ms al añadir el manifiesto.
Con 250 versiones distintas, cinco lecturas escribieron 5 590 815 bytes en
Markdown frente a 525 en auxiliares. Sin eventos, escanear 500 notas pasó de
7,78 a 12,95 ms al añadir todos los auxiliares.

En el nuevo ensayo de caducidad se activaron 2500 notas y vencieron otras
2500 a la vez. Las cinco configuraciones conservaron las 5000 fuentes, los
2500 IDs correctos en SQLite y las respuestas de B y F en seis fases, incluida
la inversión del reloj y la reconstrucción. Con eventos y el límite normal de
4096 notas, el sistema volvió al escaneo. Con caché grande y eventos la apertura
sin cambios bajó de 647 a 11 ms, pero la transición subió de 2302 a 3273 ms.
La primera prueba combinada falló porque simulaba límites de la caché normal
mientras la caché grande estaba activa. Se probaron ambos límites por separado,
manteniendo las mismas comprobaciones y los mismos valores de producción.

**Recuperación.** F mantuvo recall y MRR de 0,9167 y 70,90 tokens estimados
en 29 consultas. Con identificadores consumió 72,97 tokens. La expansión
mantuvo 6/6 consultas literales sintéticas y elevó las consultas por partes de
1/6 a 6/6. El corpus de código usa definiciones de nivel superior de Python
del commit base, incluidos distractores, sin enviar código al modelo. Se excluyen
nombres repetidos de las consultas. Las consultas por partes se derivan de los
mismos símbolos y no representan una muestra independiente de usuarios.

| Consultas generadas, aciertos en primer lugar | Base | Expansión | Expansión + MMR |
|---|---:|---:|---:|
| Literales | 135/228 | 128/228 | 128/228 |
| Con guiones bajos, separadas | 62/97 | 59/97 | 59/97 |
| Mixtas, separadas | 5/35 | 20/35 | 20/35 |

Se detectó que los términos adicionales de FTS alteraban el desplazamiento
de fragmentos vectoriales. Se conservó la longitud original de las palabras
clave al reconstruir el extracto y se versionó el índice derivado. La prueba
usa una ventana simulada y reprodujo el desplazamiento antes del arreglo.
La repetición posterior conservó los resultados de las cuatro combinaciones
de expansión y MMR. El benchmark de transferencia mejoró recall@3 de 0,778
a 0,833 con enfoque de intención, con 32,36 a 35,68 tokens medios estimados.

**ANN.** Para 5000 vectores y 100 consultas, la mediana exacta fue 1,09 ms.
HNSW INT8 midió 0,84 ms con recall@10 de 0,985 y construcción de 1760 ms.
INT4 sin reordenamiento obtuvo 0,81. Con reordenamiento obtuvo 1,0 en 4,72 ms.
Con 1000 vectores, HNSW compartido tardó 237 ms en la primera lectura y
3,96 ms en caliente frente a 6,10 ms en caliente con exacta. El coste de
reconstruir HNSW por lectura fue de 235 ms de mediana en caliente.

**Modelos y contexto.** Qwen2.5 Supercoder 3B Q5_K_M realizó 64 llamadas en
cuatro escenarios y 48 con el control léxico. Por estrategia hubo cuatro
semillas por escenario. Con el mecanismo actual se resolvieron 4/16 casos
base y 6/16 con cobertura. Los dos aciertos adicionales fueron casos divididos.
El control léxico con parada perdió el único acierto de excepciones, de 1/4
a 0/4. Las 100 tareas de recuperación mantuvieron 88/100 conjuntos completos
y 217,14 tokens medios estimados en las cuatro combinaciones de cobertura y
parada. Se reutilizaron escenarios conocidos, por lo que no se atribuye
generalización al piloto. No se repitieron las 760 inferencias originales.

En el barrido de presión, a 800 unidades disponibles ambas estrategias
recuperaron cero conjuntos completos. A 1600 ambas lograron 93/100 y a
4096 la adaptativa alcanzó 100/100 frente a 93/100 de la selectiva. En 30
consultas sintéticas la recuperación preventiva obtuvo recall positivo de
0,909 frente a 0,227 de la consulta sin reformular. En diez ejemplos de
representación, declarativo usó 439 bytes de media frente a 854,6 de JSON,
con procedencia conservada en ambos. Estos bytes no son tokens facturados.

## Reproducción

Usar una copia con el historial de Git de la revisión base, una bóveda privada
desechable y Python 3.12. El extra events requiere Linux. Ejecutar ANN en
un entorno independiente con CatBoost 1.2.8. Los comandos generativos
requieren la etiqueta local ya instalada. E5 sigue pendiente.

```bash
uv sync --locked --extra dense --extra events
.venv/bin/python -m benchmarks.lab_recheck --suite storage --suite retrieval --suite context
.venv/bin/python -m benchmarks.expiry_wave
.venv/bin/python -m benchmarks.remaining
.venv/bin/python -m benchmarks.repo_identifiers
.venv/bin/python -m benchmarks.code_identifiers
.venv/bin/python -m benchmarks.gate
VEC_CODE_TERMS=1 .venv/bin/python -m benchmarks.run
UV_PROJECT_ENVIRONMENT=.venv-ann uv sync --locked --extra dense
uv pip install --python .venv-ann/bin/python catboost==1.2.8
.venv-ann/bin/python -m benchmarks.lab_recheck --suite ann
model=hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M
.venv/bin/python -m benchmarks.coverage_eval --model "$model"
.venv/bin/python -m benchmarks.coverage_eval --model "$model" --lexical
```
