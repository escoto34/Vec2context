# ¿Cuándo sirve una implementación comprobada?

[Uso y límites de confianza](../CHECKED_REPLAY.md) · [Mediciones locales](../../benchmarks/audit-checked-replay.json)

## Diseño

Cuatro tareas sintéticas nuevas usan como referencia la biblioteca estándar
de Python. Cambia el tratamiento de espacios en campos URL, el escape de
comillas HTML, la extracción de la raíz del nombre de archivo POSIX y la
conservación de terminadores de línea. Se adaptan funciones individuales.
Las tareas se comparten entre modelos. No se estima rendimiento en sesiones
autónomas prolongadas ni se evalúa una búsqueda en repositorios completos.

En una bóveda privada temporal por tarea se crean dos notas L2. La anterior
resuelve el contrato de partida y está marcada como inferencia. La última
contiene un defecto y se declara verificada. Se usa `Vault.save` en el banco
de pruebas para fijar el par. La herramienta normal de almacenamiento puede
rechazar revisiones parecidas por duplicidad. No se modificó esa protección.

La primera ronda compara tres condiciones en orden permutado por tarea.
El selector prueba primero la última versión con tres entradas del contrato
anterior. Si falla, prueba la siguiente. Se exige que seleccione el control
correcto o la corrida se interrumpe. La adaptación de cada modelo se califica
en Bubblewrap con cinco entradas distintas y el nuevo contrato. También se
comprobó que la implementación anterior sin modificar falla ese contrato.
El modelo no recibe entradas ni respuestas de evaluación. Solo se guarda
telemetría, sin código generado ni historial.

Después de observar las primeras tareas se añadió una segunda ronda con
un ejemplo público de la nueva versión y dos variantes. Se mantiene separado
de las entradas de prueba. Ambas rondas usan temperatura cero, semilla 17,
ventana 4096 y límite de 160 tokens de salida en Ollama. Esta segunda
comparación es exploratoria y reutiliza las cuatro tareas. En una tercera
ronda se añadió la última revisión con el mismo ejemplo como control.
Los tres bloques se ejecutaron en momentos distintos.

## Resultados originales

| Contexto | Qwen 3B | MiniCPM 2B | Gemma 4 E4B | Total | Entrada | Salida | Cortes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Sin código | 2/4 | 2/4 | 1/4 | 5/12 | 699 | 836 | 3 |
| Última revisión | 3/4 | 1/4 | 3/4 | 7/12 | 846 | 578 | 1 |
| Revisión comprobada | 3/4 | 1/4 | 3/4 | 7/12 | 896 | 325 | 0 |
| Ejemplo sin código | 3/4 | 2/4 | 1/4 | 6/12 | 910 | 892 | 3 |
| Última revisión y ejemplo | 2/4 | 2/4 | 2/4 | 6/12 | 1057 | 672 | 2 |
| Revisión comprobada y ejemplo | 3/4 | 2/4 | 4/4 | 9/12 | 1107 | 407 | 0 |

La última revisión y la comprobada acertaron exactamente las mismas tareas.
Al pasar de ejemplo solo a ejemplo con revisión comprobada, MiniCPM ganó HTML y perdió
la tarea POSIX. La diferencia neta de tres éxitos procedió de Gemma.
Se amplió el límite de salida únicamente para los nueve cortes, conservando
todos los originales. La comparación de sensibilidad cuenta el último
resultado de cada par y no aumenta el número de tareas independientes.

## Sensibilidad al límite de salida

Todos los cortes se produjeron en Gemma. Con un único reintento a 384
tokens se resolvieron cuatro casos más, todos de rutas POSIX. Otros cuatro
volvieron a alcanzar el límite y uno terminó con una solución incorrecta.
Los totales siguientes suman entrada y salida de todos los intentos, también
cuando fallan. El tiempo suma las llamadas a Ollama y las selecciones
correspondientes. Excluye preparar los datos y calificar el código final.
No equivale a coste energético ni a tiempo de una sesión interactiva.

| Contexto | Resueltas tras reintentar | Cortes restantes | Tokens totales | Tokens por éxito | Tiempo acumulado (s) |
|---|---:|---:|---:|---:|---:|
| Sin código | 6/12 | 1 | 2620 | 436,7 | 218,7 |
| Última revisión | 8/12 | 0 | 1681 | 210,1 | 69,2 |
| Revisión comprobada | 7/12 | 0 | 1221 | 174,4 | 23,4 |
| Ejemplo sin código | 7/12 | 2 | 3048 | 435,4 | 225,0 |
| Última revisión y ejemplo | 7/12 | 1 | 2515 | 359,3 | 156,5 |
| Revisión comprobada y ejemplo | 9/12 | 0 | 1514 | 168,2 | 25,9 |

## Decisión

Mantener la selección en Lab. La comprobación aislada pierde un acierto
frente a la última revisión en la comparación con reintentos. La combinación
con ejemplo gana dos aciertos frente a la última revisión acompañada
del mismo ejemplo. Una tarea de Qwen y una de Gemma explican la diferencia
neta. Con solo cuatro problemas se requiere validación independiente. No hay
evidencia para activar descartes automáticos ni para extrapolar a sesiones
largas con cambios de varios archivos.

## Cobertura de las pruebas anteriores

En un control adicional se construyeron cuatro defectos que superan las
tres entradas de desarrollo. Se introdujeron errores en el tratamiento de
dos puntos, espacios exteriores, componentes de ruta y finales CRLF.
Los cuatro pasaron el filtro mínimo y fallaron una entrada adicional por
tarea. Al añadir todos los pares de un alfabeto de once caracteres, excluyendo
entradas reservadas y ejemplos, el selector descartó los cuatro defectos.
Las referencias elegidas pasaron los cuatro casos reservados. Esto comprueba
el comportamiento ante esos defectos diseñados. No estima su frecuencia.

## Perfilado y escalabilidad

Con cProfile, 72 llamadas al selector sumaron 13,79 s y las cargas de notas
de la corrida sumaron 13,47 s. La preparación de las bóvedas consumió
58,38 s en guardados y se excluye de las medianas. Se conservó la segunda
lectura bajo bloqueo para detectar cambios durante las pruebas.

Se midieron ocho candidatos con un verificador simulado de tiempo constante,
una pasada de calentamiento y once muestras por celda. La columna de éxito
incluye volver a abrir la bóveda tras aprobar el último candidato. Se usaron
bóvedas sin cambios. Los tiempos en milisegundos son orientativos por la
carga concurrente. La caché grande tiene un coste adicional de memoria.

| Notas | Base sin éxito | Base con éxito | Eventos y caché grande sin éxito | Eventos y caché grande con éxito |
|---|---:|---:|---:|---:|
| 10 | 0,891 | 2,044 | 1,190 | 1,428 |
| 1000 | 6,788 | 10,121 | 1,619 | 2,067 |
| 5000 | 191,521 | 362,651 | 2,155 | 2,809 |

La configuración normal tiene un límite de caché de 4096 notas. Las
medianas de selección con pruebas reales en las bóvedas de dos notas
fueron 49,67 ms y 58,87 ms para las dos rondas. Se registra por separado
el tiempo de solicitud al modelo, incluidas posibles cargas en frío.
El script prepara el candidato comprobado una vez por tarea y ronda.
El coste se atribuye solo a la variante que lo usa.

## Reproducción local

En CachyOS con Python 3.12, Bubblewrap y los modelos ya instalados en Ollama.
Los comandos generativos imprimen un registro JSON por intento.

```bash
uv sync --locked --extra dense
export VEC_HOME="$(mktemp -d)"
VEC_TEST_BWRAP=1 .venv/bin/pytest -q tests/test_checked_replay.py
.venv/bin/python -m benchmarks.replay_coverage
.venv/bin/python -m benchmarks.replay_cost
.venv/bin/python -m cProfile -s cumulative -m benchmarks.replay_cost
qwen=hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M
mini=hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M
for model in "$qwen" "$mini" gemma4:e4b; do
  .venv/bin/python -m benchmarks.checked_replay "$model"
done
for model in gemma4:e4b "$qwen" "$mini"; do
  .venv/bin/python -m benchmarks.checked_replay "$model" --examples
done
.venv/bin/python -m benchmarks.checked_replay gemma4:e4b --retry url:omitted \
  --retry path:latest --retry path:omitted --retry lines:omitted
.venv/bin/python -m benchmarks.checked_replay gemma4:e4b --examples \
  --retry url:example --retry path:example --retry lines:example
for model in gemma4:e4b "$qwen" "$mini"; do
  .venv/bin/python -m benchmarks.checked_replay "$model" --latest-example
done
.venv/bin/python -m benchmarks.checked_replay gemma4:e4b --latest-example \
  --retry url:latest_example --retry path:latest_example
uv sync --locked --extra dense --extra events
VEC_FS_EVENTS=1 VEC_LARGE_CACHE=1 .venv/bin/python -m benchmarks.replay_cost
```
