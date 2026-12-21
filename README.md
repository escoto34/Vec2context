# Vec2context

Memoria local de proyecto para Codex, Claude Code y clientes MCP por STDIO. La versión 0.3 guarda notas verificables en Markdown y reconstruye búsqueda BM25 y vectorial con SQLite. Funciona en CPU sin cuentas, GPU, servicios residentes ni llamadas de red durante el uso. [English guide](README.en.md).

## Uso recomendado

Consulta [la guía de producción](PRODUCTION.md) para elegir un perfil, proteger las memorias, instalar, actualizar y recuperar una copia. La [auditoría de 0.3](AUDIT_PRODUCTION.md) recoge mediciones, regresiones y límites. Los motores aproximados y los experimentos Lab son opcionales. El modo de sólo lectura MCP se activa con `VEC_MCP_READ_ONLY=1`.

## Inicio en Linux

En CachyOS o Arch, instala `uv` con `sudo pacman -S uv` si hace falta. Desde la raíz del código o el tarball descomprimido, usa un directorio nuevo. El instalador sincroniza .venv con uv.lock y Python 3.12. La primera instalación puede descargar Python y dependencias.

```bash
./scripts/install.sh
source .venv/bin/activate
export VEC_PROJECT=demo-local
vec2context memory_store - <<'JSON'
{"title":"Catálogo offline","content":"El catálogo sincroniza los cambios con SQLite WAL.","source":"docs/catalog.md#sync","evidence":["Prueba offline de demostración"],"tags":["sqlite"],"level":2}
JSON
vec2context context_retrieve '{"query":"catálogo SQLite","budget":300}'
vec2context memory_stats
```

Copia el ID de 32 caracteres devuelto y usa `vec2context memory_get '{"id":"…"}'` para leer una nota y `memory_evidence` para revisar su origen. Para entradas privadas usa stdin con `-` y evita el historial de la terminal. Para quitar el entorno creado por el instalador ejecuta `deactivate` y `./scripts/uninstall.sh`. Conserva la memoria y la configuración de clientes. En un entorno virtual independiente también puedes instalar la rueda con `uv pip install dist/vec2context-0.3.0-py3-none-any.whl`. El bloqueo transitivo corresponde al instalador desde fuentes.

El modo ligero predeterminado vectoriza palabras y trigramas. Para semántica entre idiomas en CPU x86 usa `./scripts/install.sh dense`, después `python benchmarks/fetch.py e5 ~/.cache/vec-e5` y `export VEC_E5_DIR="$HOME/.cache/vec-e5"`. Propaga esa variable a todos los procesos del mismo proyecto. La primera consulta con el nuevo motor reindexa los datos. [Comparación y portabilidad](BENCHMARKS.md).

### Actualizar desde 0.2

Detén todos los procesos del ámbito, copia el directorio privado completo y
actualiza todos los clientes a la vez. La versión 0.3 recupera fusiones,
importaciones y publicaciones pendientes al abrir. Las versiones anteriores
desconocen el diario. Abre primero con `memory_stats` antes de volver a una
versión anterior. Consulta [recuperación](PRODUCTION.md) y
[resultados de la auditoría](AUDIT_PRODUCTION.md).

Para comprobar sólo lecturas, fija `VEC_MCP_READ_ONLY=1`. Para permitir escrituras
sin reescribir el historial al leer, fija `VEC_TRACK_USAGE=0`. En ese caso,
`uses` y `accessed` dejan de cambiar en `memory_get`.

Con historiales largos, `VEC_TRACK_USAGE=sidecar` (opcional) conserva los contadores
en un archivo privado por nota consultada. Cada lectura contabilizada sigue
haciendo una escritura atómica. Las aperturas pueden resultar más lentas si
hay muchos contadores. Consulta las [mediciones y límites](AUDIT_USAGE.md)
antes de activarlo. El modo predeterminado sigue siendo `1` (Markdown).

Para aperturas sin caché, `VEC_INDEX_MANIFEST=1` (Lab) reutiliza huellas en
SQLite y sigue validando Markdown. Consulta [costes e interacciones](AUDIT_MANIFEST.md)
y el [protocolo de reevaluación final](LAB_RECHECK.md).

### Actualizar desde 0.1

Detén los servidores anteriores y actualiza todos los clientes del ámbito. La primera apertura migra SQLite automáticamente. Para preparar una bóveda grande con E5 antes de iniciar clientes, ejecuta `vec2context memory_stats` con el mismo VEC_PROJECT y VEC_E5_DIR. El cálculo de fragmentos solapados puede tardar varios minutos. No se modifican los Markdown durante la migración.

Para detectar conflictos entre idiomas incluye en el título la propiedad y el componente, por ejemplo `Puerto del backend`. Especifica el entorno en la primera frase. Se comparan puertos, duraciones de retención, tiempos de espera y activación de TLS, caché o compresión. Revisa las alertas con `memory_conflicts`. Las reglas pueden equivocarse ante lenguaje ambiguo.

## Acceso y herramientas

El ámbito se deriva del UID de Linux y `VEC_PROJECT` o la ruta de trabajo resuelta. Asigna nombres únicos y estables. Los archivos viven en `$VEC_HOME/<sha256>`, por defecto bajo `~/.local/share/vec2context`. Nunca apuntes VEC_HOME al repositorio. El proceso que inicia MCP fija el ámbito. Lee [seguridad](SECURITY.md) antes de activar la integración.

`vec2context serve` inicia el servidor. [Configuración de los clientes y hooks](INTEGRATIONS.md) · [Guía de Google Antigravity](ANTIGRAVITY.md). Cada nombre de herramienta también es un subcomando con un objeto JSON opcional. La respuesta contiene `ok`, `message` e `items`. Revisa siempre ok. La CLI sale con código 1 si se rechaza la operación.

| Herramientas | Uso |
|---|---|
| memory_search, context_retrieve | query, budget 64–4096 estimado sobre items, limit 1–25, level opcional. La segunda antepone L0 y recupera L1 al iniciar sin consulta. |
| memory_get, memory_evidence | memory_get lee solo registros activos. memory_evidence permite consultar registros inactivos por id y elegir version o at (fecha ISO-8601 con zona horaria). |
| context_estimate_tokens | text. Aproximación por bytes UTF-8. |
| memory_store | title, content de 12–6000 caracteres, source, evidence como lista de 1–8 textos. Opcionales tags, entities, relations por ID, level, confidence e importance entre 0 y 1, validation user/verified/inference/hypothesis y status active/obsolete/superseded. |
| memory_update, memory_delete | Actualizar exige el registro completo con id y versión actual. Para editar registros inactivos indica status explícitamente. Reactivar exige status=active y autorización nueva. Campos omitidos recuperan valores por defecto. Borrar exige id y elimina todas sus versiones. |
| memory_conflicts, memory_consolidate | Sin parámetros proponen revisiones. Para fusionar dos registros activos, pasa primary con una actualización completa, secondary con id y secondary_version numérica. La segunda queda sustituida y vinculada. |
| memory_stats, memory_reindex | Recuento y motor, o reconstrucción del índice desde Markdown. |
| memory_export, memory_import | Exporta una copia JSON privada en el ámbito. Para restaurar coloca el archivo en la misma carpeta vacía de memorias y pasa backup con su ID sin extensión. |
| skill_discover, skill_list | Busca etiquetas repetidas entre fuentes verificadas o lista procedimientos. |
| skill_generate | name, description, procedure e ids de experiencias verificadas. El agente generaliza y el servidor compone el borrador. Repetir nombre con autorización crea otra versión. |
| skill_validate, skill_approve | id y version opcional. Revisa el texto y prueba el comportamiento antes de publicar o revertir. La publicación escribe published/nombre/SKILL.md en privado. |

Con `VEC_EVIDENCE_POLICY=strict`, cada experiencia de una habilidad requiere un ancla local vigente. Se exigen al menos dos etiquetas de origen distintas y dos archivos con contenido diferente. Si falla el respaldo después de publicar, `memory_get` bloquea el procedimiento y la recuperación revisada indica `support_changed`. Revisa por separado los archivos ya publicados. [Pruebas y límites](AUDIT_GENERALIZATION.md#respaldo-de-habilidades).

El host Python puede activar el [conteo local del historial](ADAPTIVE_CONTEXT.md#contador-local-de-historial-lab) en Lab si dispone del tokenizador y la plantilla exactos del cliente.

### Presupuesto restante por petición

En una sesión con presupuesto activo, los perfiles estándar y avanzado admiten
`{"include_remaining":true}` en `context_retrieve` y `context_resume`.
Si queda espacio, `remaining_estimate` indica el margen estimado por el servidor
tras contabilizar la respuesta y la reserva. Puede omitirse para proteger los
datos prioritarios. Consulta `context_budget_status` para la acción recomendada.
El indicador no mide la ventana interna del modelo. El perfil compacto conserva
su contrato. [Pruebas y límites](AUDIT_RECHECK_36.md).

### Vigencia opcional de memorias

En CLI y MCP estándar o avanzado puedes añadir `valid_from` y `valid_until`
a una regla, checkpoint, hecho o episodio. Omitir ambos mantiene el comportamiento
anterior. Por ejemplo, para una regla temporal de despliegue en una bóveda de prueba

```bash
vec2context memory_store '{"title":"Ventana de despliegue","content":"Verificar la réplica antes del despliegue.","source":"manual","evidence":["plan revisado"],"valid_from":"2030-01-01T00:00:00Z","valid_until":"2030-02-01T00:00:00Z"}'
```

El inicio se incluye y el final se excluye. Usa segundos y zona horaria explícita.
Al editar o fusionar, omitir un límite lo conserva. Enviar `null` lo elimina.
`memory_evidence` permite revisar fechas y versiones fuera de vigencia. El campo
`at` selecciona la versión registrada en ese instante. La vigencia se evalúa
con el reloj del host al abrir la bóveda. Una corrección del reloj puede cambiar
qué notas aparecen. No uses fechas como control de acceso.

Antes de guardar intervalos actualiza todos los clientes que abren la misma
bóveda. Las versiones anteriores rechazan campos desconocidos. Para volver a
una versión antigua conserva una copia previa, pues el historial también
guarda las fechas. [Resultados y limitaciones](AUDIT_GENERALIZATION.md#intervalos-de-vigencia).

### Diagnóstico local

Ejecuta `vec2context doctor` con el mismo entorno del servidor. Para simular
la decisión preventiva con un ejemplo sin guardar consultas, usa

```bash
printf '%s' 'continua' | VEC_CONTEXT_POLICY=core vec2context doctor -
```

El diagnóstico lee hasta 4096 caracteres UTF-8 por entrada estándar. Devuelve
JSON y termina con código 1 si detecta problemas de configuración o telemetría.
El campo `preventive` distingue recuperación apagada (`disabled`), falta de
ejemplo (`not_requested`), abstención del planificador (`no_plan`), presupuesto
agotado (`budget_blocked`), comprobación fallida (`preflight_failed`) y los
planes `task` o `resume`. Un plan puede existir aunque `sample_action` sea
`unknown` por falta de medición. La simulación parte de una muestra aislada
y desconoce el consumo posterior y las reservas manuales del proceso MCP.

El comando es exclusivo de la CLI. No abre la bóveda, busca recuerdos ni
carga modelos. Para E5 comprueba presencia de módulos y archivos legibles.
La comprobación no garantiza que el modelo pueda ejecutarse. El tamaño del
catálogo se expresa en bytes JSON y depende del perfil y los permisos.

### Confirmación

Para L0, reemplazos, fusiones, borrado, copias, restauración y publicación, revisa el JSON y ejecuta la CLI con `--confirm`. Para autorizar en cambio una llamada MCP concreta usa `--grant` con los mismos argumentos. Autoriza una sola ejecución en 120 segundos, mientras coincidan contenido y versiones. Sólo hay una autorización pendiente por ámbito. Ejemplo con `vec2context memory_export --confirm`. Los agentes no deben autorizarse a sí mismos.

### Desarrollo

```bash
uv sync --locked --extra dense
.venv/bin/ruff check .
.venv/bin/pytest -q
.venv/bin/python examples/check_clients.py
uv build
```

La prueba E5 requiere VEC_E5_DIR. La de clientes requiere ambos ejecutables. Las skills [vec-recall](skills/vec-recall/SKILL.md), [vec-curate](skills/vec-curate/SKILL.md) y [vec-distill](skills/vec-distill/SKILL.md) se distribuyen con el código. Revisa y copia sólo las carpetas deseadas a .agents/skills/ o .claude/skills/ del proyecto. El servidor no instala skills activas.

[Arquitectura](ARCHITECTURE.md) · [Investigación](RESEARCH.md) · [Pruebas de rendimiento](BENCHMARKS.md) · [Cambios](CHANGELOG.md)

### Orquestación adaptativa (Lab)

`VEC_ADAPTIVE_CONTEXT=auto` permite preservar una memoria completa cuando cabe, o recuperar selectivamente y ampliar fragmentos sin desplazar evidencias. Es una opción explícita que puede devolver notas de todo el ámbito. Consulta [ADAPTIVE_CONTEXT.md](ADAPTIVE_CONTEXT.md) antes de habilitarla.

[Evaluación de cobertura y parada en Lab](AUDIT_COVERAGE.md) con 100 tareas de recuperación y un piloto local con Gemma, Qwen y MiniCPM. Ambos controles son opcionales.

La [auditoría de generalización](AUDIT_GENERALIZATION.md) compara la nueva
ruta opcional del host con Core, Selective, Adaptive e historial completo.
En [integración del host](ADAPTIVE_CONTEXT.md#host-success-routing) se
explica cómo activar `success_options`, respetar las abstenciones y fijar
el formato. Para producción se conserva Core como recomendación.

### Excepciones por ámbito, cola de revisión y reevaluación final

- **Excepciones por ámbito (`scope` opcional en L0–L3):** permite coexistir a reglas generales y excepciones específicas (`env=prod`, `env=dev`, `component=frontend`, `version=2.x`, etc.) sin falsas contradicciones. Nunca sustituye el aislamiento de seguridad por `(uid, project)` de `Vault`.
- **Consolidación semántica (`vec2context review-queue`):** analiza en solo lectura contradicciones, redundancias, clústeres episódicos y patrones de fallo. Impide la autoverificación de inferencias repetidas.
- **Registro tipado `VEC_*` (`vec2context/settings.py`):** integrado con `vec2context doctor` para validar opciones sin abrir la bóveda ni exponer rutas privadas.

[Matriz de 102 propuestas](REVIEW_IMPLEMENTATION_MATRIX.md) · [Auditoría final de Lab](AUDIT_LAB_FINAL.md) · [Decisiones Core vs Lab](CORE_PROMOTION.md)

### Identificadores, formatos y borrados

- En Lab, `VEC_CODE_TERMS=1` indexa las partes de nombres como `HTTPServerConfig` conservando el nombre completo. La opción afecta al índice de texto y al vector hash. Al alternarla, el siguiente acceso con índice recalcula los datos derivados. No modifica las notas ni el detector de duplicados.
- En el host Python, usa `success_options=dict(context_format="toon")` para indicar el formato. La familia del modelo ya no lo determina. Sin configuración se utiliza JSON.
- Un borrado confirmado deja un archivo vacío `<id>.deleted` en el ámbito privado. Conserva esas marcas al sincronizar para impedir que una copia antigua vuelva a aparecer. Los checkpoints eliminados requieren otra operación. La importación autorizada en una bóveda vacía puede restaurar notas borradas y avisa cuántas recuperó. Las marcas locales no viajan en el JSON exportado. Actualiza todos los lectores antes de compartir la bóveda.
- Ejecuta `.venv/bin/python -m benchmarks.gate` para comprobar los umbrales de calidad y coste con datos sintéticos locales. [Comparación de las cinco propuestas](AUDIT_REVIEW_FOLLOWUP.md).

[Evaluación de símbolos externos con Ollama](AUDIT_SOURCE_REPLAY.md)

[Reparación de funciones con pruebas ocultas](AUDIT_HIDDEN_REPAIRS.md)

[Reanudación y cambios de requisitos en dos módulos](AUDIT_RESUMED_MODULES.md)

[Influencia del código anterior al reanudar](AUDIT_PRIOR_CODE.md)

### Referencias de código comprobadas por el host (Lab)

[Selección opcional mediante pruebas locales](CHECKED_REPLAY.md) para hosts
Python. Revalida la versión antes de devolverla y conserva el código como
referencia no confiable. [Resultados y limitaciones](AUDIT_CHECKED_REPLAY.md).

### Rendimiento en bóvedas grandes

En un servidor persistente, `VEC_LARGE_CACHE=1` permite ampliar la caché
sin dejar de comprobar firmas en cada apertura. Para reducir escaneos en
Linux también existe `VEC_FS_EVENTS=1`. Consulta los [límites de detección
de cambios externos](PRODUCTION.md#optional-file-events) y la
[comparación de CPU, memoria y latencia](AUDIT_BOTTLENECKS.md).
