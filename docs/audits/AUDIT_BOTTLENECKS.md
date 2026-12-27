# Cuellos de botella de Vec2context

Base `641de5e`, cambios de código hasta `7589e84`. [Mediciones](../../benchmarks/audit-bottlenecks.json).
CachyOS, Python 3.12, CPU, SQLite-vec y vectores hash. No se usaron memorias
personales, modelos generativos ni descargas de pesos.

## Apertura de la bóveda

La configuración normal guarda una instantánea de hasta 4096 notas y 16 MiB
de Markdown. El resto se vuelve a leer, analizar, validar y reconciliar en cada
apertura. Cinco escaneos calientes de 5000 notas dejaron 4520 lecturas fuera
de caché (904 por escaneo). En cProfile, de 852 ms acumulados en la carga,
454 ms correspondieron al análisis, incluidos 260 ms de revisión de texto.
El coste se paga bajo el bloqueo exclusivo. Las peticiones simultáneas del
mismo proyecto pueden esperar por él. Este piloto midió un solo cliente.

Se reutilizan comprobaciones positivas de hasta 512 cadenas idénticas durante
un escaneo. La tabla se descarta también ante errores. Se mantienen los
controles de cada campo distinto, del ámbito y de los historiales. La lectura
usa la entrada del directorio, evita seguir enlaces y compara el descriptor
abierto con la firma anterior y la ruta final.

La caché ampliada se puede activar con escaneo completo incluso sin inotify.
Es útil si se requiere detectar ediciones externas en cada operación.
Sigue siendo opcional. Los límites se expresan en bytes de Markdown y número
de registros. El RSS también incluye objetos, SQLite e intérprete.

### Búsqueda, mediana en milisegundos

| Notas | Base | Actual normal | Ampliada y escaneo | Ampliada con eventos |
|---:|---:|---:|---:|---:|
| 4000 | 38,34 | 28,05 | 28,91 | 8,21 |
| 5000 | 130,53 | 108,37 | 33,77 | 10,72 |
| 10000 | 714,01 | 558,82 | 68,54 | 20,20 |

Primera serie secuencial, nueve consultas por tamaño y configuración en
procesos separados. El programa verifica el ID esperado de cada respuesta.
Con nueve muestras p95 y p99 corresponden al máximo. Son orientativos.
El modo de eventos con caché ampliada ya existía. La columna de eventos
mide la configuración combinada, no la ganancia atribuible al parche.

La repetición en orden inverso (versión nueva primero y luego la base)
confirmó la dirección del cambio por defecto. Con 5000 notas la mediana
pasó de 127,12 a 110,96 ms y con 10000 de 699,77 a 570,09 ms.

Con 10000 notas, la primera apertura pasó de 2,44 s a 2,22 s en modo normal.
El pico de RSS fue 104,05 MiB antes y 104,36 MiB después, 107,10 MiB con
caché ampliada y 107,67 MiB con eventos. No extrapolar a historiales extensos.
La ampliación apenas aporta con 4000 notas y en esta corrida aumentó la
mediana de 28,05 a 28,91 ms. Cada cliente necesita mantener vivo su proceso
para reutilizar la instantánea.

## Distancia vectorial exacta

Una vez evitada la reconciliación repetida aparecen otros costes. Con
eventos y 10000 notas, consultar las estadísticas tardó 0,69 ms de mediana
frente a 20,20 ms al buscar. La búsqueda exacta examina los vectores y
ordena candidatos. El plan de SQLite usa un árbol temporal para el orden.
Un índice convencional por ID no ordena por similitud con una consulta nueva.

Se evita agrupar cuando el backend hash espera una sola ventana, sin filtros.
En la misma sentencia SQLite comprueba con el índice de la clave primaria
que los IDs sean no nulos y todos los desplazamientos sean cero. En ese caso
el par ID y desplazamiento garantiza un único vector por nota. Ante cualquier
excepción a esa condición se conserva la búsqueda agrupada. E5 y las búsquedas
filtradas usan directamente la ruta original.

[Comparación alternada](../../benchmarks/vector_scan.py) con 10000 notas en disco,
cuatro calentamientos y 40 pares por caso. Se verificaron los vecinos completos,
incluidos distancia, ID, desplazamiento y multiplicidad. La mediana con una
ventana pasó de 20,68 a 18,29 ms. Con una ventana extra al final del índice,
intentar la ruta rápida costó 21,18 frente a 20,67 ms. Por ello se limita el
intento al backend hash. Con la ruta agrupada en ambos lados se observaron
21,43 y 21,28 ms. El piloto usa vectores sintéticos, no inferencia E5.
Los planes de `scale` describen consultas de referencia fijas. Los de
`vector_scan` proceden de las sentencias ejecutadas por el adaptador.

## Calidad, costes restantes y límites

- El benchmark de 29 consultas mantuvo todas las métricas no temporales A–F.
  En F, recall y MRR fueron 0,9167, con 70,90 tokens estimados y abstención
  de 0,8. Las pruebas sintéticas no miden calidad generativa en repositorios.
- La primera indexación, las invalidaciones masivas y los procesos efímeros
  siguen pagando la validación de Markdown. El índice es reconstruible.
- Para escrituras duraderas el [perfil anterior](AUDIT_CHECKED_REPLAY.md)
  identifica un coste alto al crear miles de archivos. Se conservan la
  sincronización a disco y el diario. Reducir la durabilidad arriesgaría datos.
- En tareas de programación la [evaluación](AUDIT_CHECKED_REPLAY.md) midió
  una contribución importante del modelo y los reintentos. Reducir milisegundos
  del almacén no garantiza resolver más tareas. Conviene medir primero la
  calidad de la evidencia y el cumplimiento de contratos al evaluar agentes.

## Reproducción

Ejecutar con las opciones de entorno de Vec2context en sus valores normales
y comparar la primera línea de cada tamaño con la revisión base en otro
directorio. Las últimas dos configuraciones se miden en la revisión nueva.

```bash
uv sync --locked --extra dense --extra events
export VEC_HOME="$(mktemp -d)"
for n in 4000 5000 10000; do
  .venv/bin/python -m benchmarks.scale --notes "$n" --samples 9
  VEC_LARGE_CACHE=1 .venv/bin/python -m benchmarks.scale --notes "$n" --samples 9
  VEC_LARGE_CACHE=1 VEC_FS_EVENTS=1 .venv/bin/python -m benchmarks.scale --notes "$n" --samples 9
done
.venv/bin/python -m benchmarks.vector_scan
.venv/bin/python -m benchmarks.run
.venv/bin/python -m benchmarks.gate
```

Para repetir el perfil de las aperturas calientes en la base, ejecutar en
un proceso nuevo con la caché normal.

```python
from cProfile import Profile
from benchmarks.scale import measure
from vec2context.store import Vault

profile = Profile()
load = Vault._load_notes
def trace(self, previous, enabled):
    if previous:
        return profile.runcall(load, self, previous, enabled)
    return load(self, previous, enabled)

Vault._load_notes = trace
measure(5000, 2)
profile.print_stats("cumulative")
```
