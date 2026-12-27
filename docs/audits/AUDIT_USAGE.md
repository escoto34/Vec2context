# Coste de registrar lecturas de historiales largos

**Decisión.** Mantener `VEC_TRACK_USAGE=sidecar` en Lab. Es útil si se
necesitan frecuencias de acceso y se releen notas con historiales largos.
El modo predeterminado sigue escribiendo en Markdown. Para evitar toda
escritura de contadores existe `VEC_TRACK_USAGE=0`.

## Ensayo local

Base de referencia `02f3dd4`. En la ejecución de referencia, cProfile
atribuyó 4,17 de 5,01 segundos acumulados a verificar registros, incluyendo
4,13 segundos en el filtro de contenido. Volver a guardar una nota para
actualizar dos campos exigía validar y serializar su historial y volver
a cargarlo en la siguiente consulta. Se conserva la validación de las notas
al cargarlas y al guardar cualquier cambio en Markdown.

La tabla compara los tres modos en la misma implementación. Se midieron
cinco tandas por combinación, cada una con una lectura de calentamiento y
cinco lecturas completas de una nota con 250 revisiones. Se alternó el orden
entre tandas. Se muestra la mediana de las cinco medianas y su rango.
El pico es la mediana de los máximos de tracemalloc, que también añade
sobrecarga. Los bytes corresponden a los archivos reemplazados en una tanda.
No miden escrituras físicas, amplificación del sistema de archivos ni RSS.

| Historial | Modo | Mediana ms | Rango ms | Pico Python en bytes | Bytes por 5 lecturas |
|---|---|---:|---:|---:|---:|
| Repetido | Markdown | 38,95 | 36,95–40,18 | 3 908 241 | 5 586 365 |
| Repetido | Auxiliar | 6,95 | 4,87–7,12 | 26 954 | 525 |
| Repetido | Sin seguimiento | 0,75 | 0,74–1,15 | 13 674 | 0 |
| Distinto | Markdown | 597,77 | 586,49–634,24 | 3 910 743 | 5 590 815 |
| Distinto | Auxiliar | 6,84 | 4,26–7,00 | 26 954 | 525 |
| Distinto | Sin seguimiento | 0,77 | 0,75–0,86 | 13 674 | 0 |

Con seguimiento hubo cinco reemplazos atómicos por tanda en ambos modos.
En el modo auxiliar se reemplazó cinco veces un archivo de 105 bytes en esta máquina.
La primera página contabiliza un acceso y las páginas siguientes ninguno.

## Coste de apertura

Una prueba independiente midió 15 aperturas calientes sin SQLite ni eventos
en una bóveda sintética de 500 notas. Con caché activa la mediana pasó de
1,21 ms sin auxiliares a 2,51 ms con 500 auxiliares. Cada archivo añade una
entrada al directorio y trabajo de validación. El coste puede superar el
ahorro con notas pequeñas. El seguimiento por eventos se probó funcionalmente,
sin atribuirle una mejora de latencia. Falta medir bóvedas grandes, aperturas
frías y sistemas de archivos diferentes antes de considerar otro valor por defecto.

## Reproducción y alcance

Tras `uv sync --locked --extra dense`, ejecutar `.venv/bin/python -m benchmarks.usage`
con una configuración limpia. El ensayo usa directorios sintéticos temporales.
[Resultados por tanda](../../benchmarks/audit-usage.json). Para el perfilado de
referencia, ejecutar en la revisión base `python -m cProfile -m benchmarks.history`.

Los contadores afectan al orden de los ejemplos en `skill_discover`. La prueba
de integración compara la misma recuperación antes y después de cambiar
esas frecuencias. También se prueban reemplazo externo, pérdida de un contador,
error de escritura antes de renombrar, concurrencia, salida abrupta después
de lecturas completadas, exportación, edición, borrado y reconstrucción del
índice. No se simuló un corte eléctrico. Consulta [operación y recuperación](../PRODUCTION.md#optional-usage-metadata-lab).
