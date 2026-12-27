# Manifiesto incremental y coste combinado de las lecturas

**Decisión.** Mantener `VEC_INDEX_MANIFEST=1` en Lab. La caché de registros
y los eventos siguen siendo preferibles para sesiones calientes en Linux.
Los resultados justifican volver a probar el manifiesto tras las demás
propuestas, sobre todo con índices grandes y clientes que abren un proceso
por consulta. [Datos por ejecución](../../benchmarks/audit-manifest.json).

## Qué cambia

La tabla SQLite `manifest` ya conservaba una huella de los campos indexables.
La opción añade un sufijo derivado del texto Markdown, la versión del formato,
la huella del backend y la huella canónica. Al abrir sin caché aún se recorre
el directorio y se valida cada nota. Una coincidencia evita volver a serializar
el registro para comprobar su índice. La optimización no evita la lectura en
frío del Markdown ni autentica el archivo. Los contadores auxiliares no cambian
el texto de la nota. Una escritura de contadores dentro de Markdown sí puede
invalidar el sufijo aunque el contenido indexable permanezca igual.

Sin coincidencia se ejecuta la comprobación canónica. SQLite se puede
reconstruir desde Markdown. Desactivar la variable deja de reutilizar los
sufijos persistidos. Para eliminarlos, reconstruir el índice con la opción
apagada. Las versiones anteriores verán una discrepancia y recalcularán
la huella. Los cambios del parser o los campos indexables requieren actualizar
la versión del formato de la huella.

## Apertura sin caché de registros

Cada serie alternó cinco aperturas por variante sobre la misma bóveda y un
índice ya creado. Los tiempos incluyen lectura, validación y sincronización
hasta entrar en el contexto. No incluyen la búsqueda de comprobación ni el
cierre. No se vació la caché de archivos del sistema operativo. La primera
apertura que materializa los sufijos se midió aparte.

| Notas | Serie | Desactivado | Activado | Primera materialización |
|---:|---|---:|---:|---:|
| 500 | Validación | 54,13 ms | 48,71 ms | 53,83 ms |
| 500 | Repetición | 50,22 ms | 46,77 ms | 54,07 ms |
| 2000 | Validación | 213,92 ms | 197,06 ms | 226,74 ms |
| 2000 | Repetición | 206,91 ms | 191,80 ms | 227,92 ms |

La serie preliminar a 500 notas empeoró de 55,81 a 59,46 ms. Se conserva en
los datos. La implementación final evita trabajo adicional cuando la caché ya
conoce la huella. En la validación, SQLite creció 36 864 bytes con 500 notas y
147 456 con 2000. No se midieron cientos de miles de notas ni historiales
extensos en este ensayo.

## Efecto combinado en sesión

Medianas de cinco reaperturas indexadas después de una lectura contabilizada,
con 500 notas cortas, caché de registros activa y todos los auxiliares presentes
en las variantes correspondientes. La columna de eventos usa inotify activo
y verificado. La lectura previa se mide por separado en el JSON. Cada variante
usa una bóveda sintética nueva. El orden fijo y la muestra pequeña limitan las
conclusiones.

| Contadores | Eventos | Manifiesto | Validación | Repetición |
|---|---|---|---:|---:|
| Markdown | No | No | 2,52 ms | 2,60 ms |
| Markdown | No | Sí | 2,44 ms | 2,89 ms |
| Markdown | Sí | No | 1,03 ms | 1,55 ms |
| Markdown | Sí | Sí | 1,49 ms | 1,60 ms |
| Auxiliares | No | No | 4,27 ms | 4,22 ms |
| Auxiliares | No | Sí | 4,05 ms | 4,13 ms |
| Auxiliares | Sí | No | 1,23 ms | 1,32 ms |
| Auxiliares | Sí | Sí | 1,40 ms | 1,54 ms |

Los eventos redujeron la penalización de los auxiliares. La combinación
de las tres opciones no fue la más rápida. La apertura sin índice del
[ensayo anterior](AUDIT_USAGE.md) tiene un alcance diferente.

Para reproducir en Linux, ejecutar `uv sync --locked --extra dense --extra events`
y `.venv/bin/python -m benchmarks.manifest`. Para incluir además los ensayos
de historiales y caché, seguir [la matriz de reevaluación](../LAB_RECHECK.md).
