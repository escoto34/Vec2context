# Comparativa de las cinco propuestas posteriores a la matriz

Base limpia `20850e3` extraída con `git archive`, prototipo local heredado,
versión revisada por defecto y revisión con `VEC_CODE_TERMS=1`. Se usaron el
mismo entorno dense, backend hash, bóvedas desechables y los benchmarks
originales. Los [resultados completos](../../benchmarks/audit-review-followup.json)
incluyen las regresiones. Se evaluó recuperación sintética sin generación.

## Recuperación

| Escenario | Base | Prototipo | Final por defecto | Final con identificadores |
|---|---:|---:|---:|---:|
| Recall y MRR de F, 29 consultas | 0,9167 | 0,9167 | 0,9167 | 0,9167 |
| Tokens estimados medios F | 70,90 | 72,97 | 70,90 | 72,97 |
| MRR de C | 0,8125 | 0,8333 | 0,8125 | 0,8333 |
| Tokens estimados medios C | 59,59 | 61,66 | 59,59 | 61,66 |
| Recall progresivo en 100 tareas | 0,94 | 0,94 | 0,94 | 0,94 |
| Dos hechos recuperados | 0,88 | 0,88 | 0,88 | 0,88 |
| Retención L0, 20 comprobaciones | 1 | 1 | 1 | 1 |
| Abstención progresiva, 10 consultas | 0,80 | 0,80 | 0,80 | 0,80 |

Las métricas de calidad y tokens de A–F se conservaron por defecto.
Con expansión, la búsqueda por palabras separadas acertó el primer resultado
en 6/6 ejemplos de identificadores frente a 1/6 sin expansión. Las consultas
literales se mantuvieron en 6/6 en ambos modos B y F. Es una prueba de
mecanismo pequeña. El coste adicional en F y la falta de validación externa
justifican mantenerla en Lab. Se conserva la normalización previa de Unicode,
la política de duplicados y el índice original al desactivarla. El nuevo
fingerprint evita mezclar representaciones anteriores y actuales.

## Latencia

El p95 progresivo aislado pasó de 87,38 a 89,77 ms. El prototipo midió 94,04 ms.
En Core individual pasó de 84,03 a 80,04 ms y en Lab individual de 86,99 a
83,26 ms. En ejecuciones con trabajo simultáneo se observaron 107,47 ms
para la versión predeterminada y 116,79 ms con identificadores en progresiva.
Se conservan ambas muestras. Los tiempos no establecen causalidad.

En seis rondas rotando el orden de ejecución en procesos separados, la
mediana del p95 de F fue 1,620 ms en la base, 1,761 ms por defecto y 1,753 ms
con expansión. En otras 20 parejas alternando el orden dentro del mismo proceso,
con bases SQLite nuevas y la clase Index de cada revisión, pasó de 1,710 a 1,635 ms.
No se observa una dirección estable.

La suite dense dio 471 aprobadas y 15 omitidas. La selección con eventos y
manifiesto dio 84 aprobadas. El recuento anterior de la matriz no coincidía con
sus filas. Antes de esta revisión había 20 parciales y 21 experimentales según
las filas. Tras reclasificar quedan 15 parciales y 21 experimentales.

## Otros cambios y límites

- El selector acepta `context_format` sin inferirlo del nombre del modelo.
  Se retiró `save_model_state`, que solo serializaba metadatos y no tenía
  consumidores. Queda pendiente una sonda del cliente. No se midió precisión
  generativa al cambiar de formato.
- El diario cubre borrados, retirada de habilidades y restauración autorizada.
  Se comprobaron las 23 posiciones de fallo y conflicto y se añadieron pruebas
  de interrupción del borrado y la restauración. Las marcas son locales y
  contienen únicamente el identificador en el nombre. Ver [seguridad](../SECURITY.md).
- Pruebas deterministas cubren ámbitos, afirmaciones, Unicode, JSON, TOML,
  Markdown y 100 mutaciones de bits del diario. La cobertura es acotada.
- La validación de CI usa `lab_recheck.run_one` para ejecutar los dos
  benchmarks aislados. Comprueba calidad, tokens, rondas y límites amplios
  de p95 para detectar degradaciones graves en runners compartidos.
  El umbral de 100 ms en B/F y 2000 ms en progresiva no detecta variaciones
  pequeñas. Superar este control no autoriza una promoción automática.

## Reproducción

Usar un VEC_HOME privado desechable y ejecutar desde la raíz.

```bash
uv sync --locked --extra dense
.venv/bin/python -m benchmarks.gate
.venv/bin/python -m benchmarks.code_identifiers
VEC_CODE_TERMS=1 .venv/bin/python -m benchmarks.run
VEC_CODE_TERMS=1 .venv/bin/python -m benchmarks.progressive_eval
.venv/bin/python -m benchmarks.journal
```
