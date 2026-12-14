# Auditoría por función — Vec2context fase 8

Alcance: todos los módulos Python del paquete `vec2context` reconstruidos de `main` (47d1d66…) y parche fase 7. Los tres archivos centrales reproducen hashes Git de fase 7; los otros archivos originales se reconstruyeron del contenido recuperado. Esta revisión no afirma haber ejecutado todos los scripts auxiliares ni probado un LLM real. Cada fila evalúa una función o método; las cuatro firmas de protocolo no son implementaciones. Las funciones anidadas de `serve` y `read_page` se describen con sus contenedores.

## `__init__.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `safe` (L10) | Conservar: frontera de errores acotados; la captura genérica evita filtrar datos, pero dificulta diagnóstico. Añadir logging privado sólo opt-in en una futura versión. |
| `serve` (L38) | Modificada: superficie de herramientas elegida por el lanzador, dispatch restringido y esquemas cacheados. Funciones anidadas tools/handle no regeneran Pydantic ni permiten nombres ocultos. |
| `main` (L61) | Conservar: CLI completa para usuario/host, valida JSON antes de ejecutar; lectura stdin sin límite global pendiente de revisión si se expone a datos no confiables. |

## `api.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `reply` (L175) | Conservar: máximo 25 items y contrato validado; materializa la lista completa antes de cortarla, conviene islice si futuras llamadas producen listas grandes. |
| `card` (L181) | Conservar: proyección constante de metadatos; no lee el cuerpo. |
| `environment` (L187) | Conservar: acceso O(1) a entorno de claim. |
| `overlap` (L191) | Conservar: guardia conservadora de entorno no especificado. |
| `_DuplicateMatcher.__init__` (L198) | Conservar: normaliza y tokeniza la nota entrante una vez. |
| `_DuplicateMatcher.matches` (L203) | Conservar: salida temprana y Jaccard sin materializar unión; similitud léxica no es equivalencia semántica. |
| `same` (L213) | Conservar: wrapper de compatibilidad para comparar dos notas; no usar en un bucle si puede reutilizar el matcher. |
| `groups` (L217) | Mantener: O(N × etiquetas); si el corpus crece, cachear postings y limitar clasificación por usos, midiendo invalidación. |
| `revise` (L233) | Mantener: preserva historial y versiones; la reescritura crece con el historial. Una migración a revisiones separadas exige durabilidad y pruebas de grants. |
| `create` (L250) | Conservar: crea registro y auditoría; dos escrituras no son una transacción global. |
| `require` (L266) | Conservar: autorización explícita, no delegar al modelo. |
| `check_skill` (L271) | Mantener: procedencia y dos fuentes; recorre grupos, valida estructura pero no comportamiento. Sólo avanzado. |
| `save_checkpoint` (L292) | Conservar: ID determinista, fsync del directorio, conflicto ante contenido distinto. Escanea bóveda; todavía puede fallar por corrupción de otros Markdown. |
| `resume_checkpoint` (L314) | Mantener: reserva checkpoint y reglas L0, comunica omisiones. O(N + L log L) para reglas críticas; no promete recuperación completa con presupuesto mínimo. |
| `read_page` (L347) | Nueva: búsqueda binaria de mayor prefijo que cabe, versión obligatoria al continuar, offsets Unicode; O(log L) serializaciones de prefijos, longitud máxima 6000. Evita un cuerpo fuera de presupuesto. |
| `execute` (L382) | Modificada: usa vista de registros en vez de copiar lista; lectura paginada, procedencia opcional y acceso sin indexación. Ver desglose por herramienta más abajo. |
| `_call` (L702) | Modificada: presupuesto cero sin bóveda, operaciones de metadatos sin índice cuando no hay grant pendiente; SQLite se reconcilia en próxima operación indexada. |
| `_scope_key` (L764) | Conservar: identifica ámbito y sesión; resolve por llamada puede medirse si domina consultas minúsculas. |
| `call` (L770) | Mantener: bloqueo global para contabilidad, chequeo de telemetría y validación. Validaciones repetidas de lecturas activas y E/S de telemetría siguen siendo candidatos a profiling; no debilitar contabilidad. |

## `budget.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `default_reserve` (L45) | Nueva: min(4096, capacidad//4); distingue límite de ventana de capacidad de razonamiento. |
| `encoded` (L50) | Conservar: JSON UTF-8 determinista. No equivale a tokenización del proveedor. |
| `cost` (L54) | Conservar: proxy conservador por bytes y overhead fijo. No cubre todas las transformaciones del cliente. |
| `BudgetManager.active` (L74) | Conservar O(1): distingue no configurado. |
| `BudgetManager.remaining` (L78) | Conservar O(1): no hay presupuesto negativo. |
| `BudgetManager.action` (L82) | Conservar O(1): tramos de ocupación; la decisión de compactar pertenece al host. |
| `BudgetManager.sync` (L92) | Modificada: reserva adaptativa; rebase es control confiable, oculto al modelo por defecto. Una medición incorrecta sigue siendo posible desde un host mal configurado. |
| `BudgetManager.observe` (L121) | Modificada: reserva adaptativa para ventanas pequeñas; nunca reduce ocupación de una sesión por muestra pasiva. |
| `BudgetManager.state` (L140) | Conservar: snapshot validado O(1); su coste se contabiliza en llamada de control. |
| `BudgetManager.item_budget` (L147) | Conservar: límite conservador, cabezal de protocolo y modo económico. Para ventanas extremadamente pequeñas, no recuperar es correcto. |
| `BudgetManager.fit` (L158) | Modificada: serialización incremental O(K), hashes sólo con deduplicación, conserva avisos críticos y rechaza reanudación truncada. El presupuesto real depende del host. |
| `BudgetManager.charge` (L202) | Conservar: coste y revisión monotónicos; no puede contabilizar herramientas externas. |
| `BudgetManager.failure` (L206) | Conservar: reserva ante error no controlado; aproximación deliberada. |

## `budget_client.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `BudgetClient.__init__` (L14) | Modificada: reserva automática si se omite; conserva estado de checkpoint explícito. |
| `BudgetClient.synchronize` (L21) | Conservar: consulta revisión y sincroniza al mismo proceso; host debe serializar y proporcionar medición actual. |
| `BudgetClient.before_compaction` (L34) | Modificada: checkpoint idempotente, no memory_store genérico; no captura transcripciones. |
| `BudgetClient.after_compaction` (L47) | Modificada: sólo confirma si hay checkpoint pendiente y un éxito; evita repetir rebase. Para recuperación de ACK perdido usar CompactionCoordinator. |

## `claude_compaction.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `ClaudeCompaction.__init__` (L11) | Modificada: añade identidad de operación. |
| `ClaudeCompaction._bind_plan` (L19) | Nueva: reinicia pre/post/sample sólo al cambiar el identificador de operación. |
| `ClaudeCompaction.hook` (L29) | Modificada: enlace al plan y filtro de sesión; no solicita doble compactación. |
| `ClaudeCompaction.usage` (L45) | Modificada: muestra ligada al plan posterior al evento; contrato de eventos vivos y ordenados. |
| `ClaudeCompaction.finish` (L55) | Modificada: exige estado válido, muestra fresca y coincidencia del host; no confirma dos veces. |

## `codex_compaction.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `CodexCompaction.__init__` (L11) | Modificada: guarda identidad del plan. |
| `CodexCompaction._bind_plan` (L22) | Nueva: reinicia turn/item/flags/sample al cambiar plan. |
| `CodexCompaction.start` (L33) | Modificada: vincula plan y envía solicitud una sola vez; exige hilo inactivo. |
| `CodexCompaction.event` (L38) | Modificada: estado por operación, filtra hilo, turno e item. Depende del transporte ordenado del host. |
| `CodexCompaction.finish` (L70) | Modificada: sólo terminal válido y muestra confirmada; evita rebase duplicado. |

## `compaction.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `CompactionCoordinator.__init__` (L26) | Conservar: una máquina de estados por sesión. |
| `CompactionCoordinator.prepare` (L30) | Modificada: rechaza reutilizar ID de plan terminal; persiste checkpoint antes de compactar. |
| `CompactionCoordinator.request` (L47) | Conservar: separa petición de éxito; timeout pasa a incierto, no reintenta automáticamente. |
| `CompactionCoordinator.finish` (L58) | Conservar: confirma reducción real antes del rebase; reintento de resume separado. |
| `CompactionCoordinator.reconcile` (L86) | Conservar: consulta ID de operación para recuperar ACK perdido; no adivina ni reejecuta rebase. |
| `CompactionCoordinator.resume` (L96) | Conservar: verifica checkpoint completo y avisos L0; fit ahora preserva avisos. Futuro: códigos estructurados en lugar de analizar texto. |
| `CompactionCoordinator._require` (L106) | Conservar: transición explícita O(1). |

## `conflicts.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `_words` (L55) | Conservar: normalización bilingüe y alias; O(L). |
| `claim` (L61) | Mantener: comparación de reglas deterministas, omite ambigüedad y negaciones. Falsos negativos semánticos siguen posibles; modelos grandes revisan evidencia. |

## `dedup.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `normalized` (L11) | Conservar: casefold y espacios; O(L). |
| `prefix` (L15) | Conservar: prefijo exacto bajo umbral Jaccard; ordenamiento O(T log T). |
| `features` (L31) | Conservar: características cacheables, hash exacto y política. No confundir similitud con verdad. |
| `CandidateIndex.__init__` (L44) | Mantener: reconstruye postings O(N + prefijos) cada escritura indexada; persistencia incremental sólo tras demostrar beneficio y correcta invalidación. |
| `CandidateIndex.candidates` (L63) | Conservar: unión de postings y filtro por longitud, orden estable; comprobación Jaccard exacta posterior. |

## `experimental_routing.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `search_routed` (L10) | Experimental: recorta candidatos con dos coincidencias temáticas; fallback global si no hay hits. Puede perder hechos sin etiquetas aunque haya hits; no activar por defecto. |

## `experimental_vectors.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `drop_shared` (L18) | Conservar: invalida grafo global bajo lock. |
| `quantize` (L24) | Experimental: escala dinámica int8, no preserva exactitud al redondear; benchmark por corpus. |
| `HNSWVectors.__init__` (L36) | Mantener: carga CatBoost/NumPy sólo a petición, configuración mínima y modo RAM; validar versiones nativas. |
| `HNSWVectors._ensure_generation` (L56) | Conservar: token de generación transaccional; triggers añaden coste por escritura; medir en índices grandes. |
| `HNSWVectors._invalidate` (L68) | Conservar: invalida caché local y compartida; conservador también en borrados no-op. |
| `HNSWVectors.put` (L73) | Conservar: invalida antes de mutar SQLite. |
| `HNSWVectors.delete` (L77) | Conservar: invalida antes de eliminar para no resucitar memorias. |
| `HNSWVectors.clear` (L81) | Conservar: limpieza y borrado autoritativo. |
| `HNSWVectors._graph` (L85) | Experimental: grafo limitado por payload, materializa matriz + copias; RAM real incluye grafo. Construcción costosa y cachea un nivel. |
| `HNSWVectors.nearest` (L136) | Experimental: ANN más reranking exacto de candidatos; fallback transacción/insuficiencia. No garantiza recall global. |

## `hooks.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `_operate` (L12) | Conservar: usa API local y mismo alcance del lanzador. |
| `_context` (L18) | Conservar: sólo IDs y niveles en contexto elevado; no incluir cuerpo/fragmentos no confiables. |
| `_shared` (L42) | Modificada: checkpoint idempotente por sesión, presupuesto compacto y auditorías caras omitidas si perfil no puede resolverlas; Stop/PostToolUse configurable. |
| `codex` (L100) | Conservar: avisos Pre/PostCompact, no captura transcripciones ni fuerza compactación. |
| `claude` (L108) | Conservar: recordatorio PreCompact y delegación; no ejecuta comandos recuperados. |
| `_scope_ok` (L116) | Conservar: ruta local resuelta, evita seleccionar alcance desde evento; requiere confianza en lanzador. |
| `main` (L127) | Conservar: input máximo 64KiB y fallos cerrados sin reproducir prompt. |

## `profiles.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `ToolSurface.__init__` (L67) | Nueva: inventario 5/12/22, controla exposición de telemetría; configuración externa al modelo. |
| `ToolSurface.output_schema` (L86) | Nueva: esquema compacto por operación; reutiliza schema completo en otros perfiles, copia para evitar mutación. |
| `ToolSurface.catalog` (L106) | Nueva: genera una vez y devuelve copia; coste de descubrimiento medido. |
| `ToolSurface.invoke` (L113) | Nueva: enforce allowlist también al invocar; valida parámetros compactos, completa defaults y llama API normal, no otorga permisos. |

## `retrieval.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `tokens` (L20) | Conservar: aproximación por bytes/3; precisa etiquetado y tokenizador del host para resultados reales. |
| `terms` (L32) | Mantener: Unicode, stopwords ES/EN; O(L). Caching indiscriminado podría retener texto privado; no añadir sin prueba. |
| `_normalized_match_start` (L40) | Mantener: mapa Unicode O(L) sólo cuando regex literal falla; si hay coincidencias posteriores sin tilde, puede no seleccionar la primera semántica. |
| `_near_duplicate` (L52) | Conservar: Jaccard sin unión temporal, aplica sólo a tarjetas ya aceptadas. |
| `_hash_embedding` (L57) | Conservar: hash firmado con conteo de trigramas y palabras de una letra; no equivale a semántica aprendida. |
| `_model` (L78) | Conservar: carga ONNX/tokenizer diferida y cache de un modelo; no se pudo ejecutar E5. |
| `_model_stamp` (L92) | Conservar: huella de archivos incluyendo ctime e inodo; dos stat por llamada, posible amortización en lotes. |
| `_load` (L97) | Conservar: valida huella antes de reutilizar modelo. |
| `_window_ranges` (L101) | Mantener: rangos de 256 con solape 32, bisect para límites Markdown; offsets reales E5 sin validar. |
| `_windows` (L120) | Mantener: una tokenización, ventanas progresivas; nota muy larga aún se tokeniza íntegra. Requiere prueba nativa E5. |
| `_mean_pool` (L141) | Conservar: suma sólo tokens válidos, valida normas y finitud; inferencia real pendiente. |
| `_embed` (L156) | Mantener: lotes densos y máscara; agrupar por longitud podría reducir padding a coste de ordenar, probar E5 primero. |
| `VectorStore.put` (L179) | Contrato: implementación delegada; escritura transaccional. |
| `VectorStore.delete` (L180) | Contrato: implementación delegada; retiro de todas ventanas. |
| `VectorStore.clear` (L181) | Contrato: implementación delegada; reconstrucción del derivado. |
| `VectorStore.nearest` (L182) | Contrato: vecinos únicos por nota; filtrado allowed sólo SQLite/derivados. |
| `SQLiteVectors.__init__` (L188) | Conservar: carga extensión por conexión y savepoint migratorio; no usar extensión falsa en producción. |
| `SQLiteVectors._ensure_schema` (L206) | Conservar: migración reversible; índice level potencial si consultas filtradas grandes. |
| `SQLiteVectors.put` (L219) | Conservar: reemplazo por clave+offset, una escritura por ventana; executemany futuro si benchmark justifica. |
| `SQLiteVectors.delete` (L225) | Conservar: borra todas las ventanas de nota. |
| `SQLiteVectors.clear` (L228) | Conservar: reconstrucción de índice derivado. |
| `SQLiteVectors.nearest` (L231) | Mantener: O(V×D) exacto, agrupación antes de límite. OR de nivel puede impedir índice; medir SQL nativo y plan de ejecución. |
| `Index.__init__` (L245) | Conservar: huella backend, tablas FTS/metadata y secure-delete; no alterar políticas de borrado. |
| `Index.clear` (L275) | Conservar: retira tarjetas, FTS y vectores. |
| `Index.delete` (L280) | Mantener: optimize en SQLite antiguo garantiza purga lógica observada; agrupar borrados podría reducir latencia pero probar seguridad primero. |
| `Index.put` (L290) | Conservar: delegación a lotes de uno. |
| `Index.put_many` (L293) | Conservar: digest con límites de campos, saltar embeddings sin cambios, generador de lotes. Aún acumula docs pendientes O(N) durante rebuild. |
| `Index._card` (L344) | Conservar: lectura puntual por ID; relaciones acotadas a dos. |
| `Index.search` (L352) | Mantener: FTS5 + RRF + coseno, pool y presupuesto acotados. No alterar pesos sin corpus independiente; enrutamiento/ANN experimentales. |

## `store.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `stamp` (L66) | Conservar: UTC para versiones y auditoría. |
| `digest` (L70) | Conservar: SHA-256 para identidad y manifest, O(bytes). |
| `dump` (L74) | Conservar: JSON canónico para grants/digests; no cambiar formato silenciosamente. |
| `screen` (L86) | Conservar: filtro heurístico NFKC/ASCII; no es garantía contra secretos/inyección, tratar texto como datos. |
| `atomic` (L109) | Conservar: temporal, fsync y replace. fsync directorio sólo checkpoint; atomicidad de varios archivos pendiente. |
| `_signature` (L138) | Conservar: dev/inodo/tamaño/mtime/ctime para caché local. |
| `_take_snapshot` (L145) | Conservar: préstamo de un ámbito bajo mutex, descarta si cambia ámbito. |
| `_publish_snapshot` (L154) | Conservar: publica sólo al final del éxito, RAM acotada por archivos fuente. |
| `Vault.__init__` (L161) | Conservar: UID/ámbito y permisos 0700; no permite elegir ámbito vía MCP. |
| `Vault.verify` (L179) | Mantener: scope y screen; serializa modelo entero. Reducir duplicado de model_dump sin debilitar tests de cache. |
| `Vault.save` (L185) | Mantener: Markdown autoridad y dirty tracking; reescribe todo historial en lectura que actualiza usos. Sólo primera página ahora incrementa usos. |
| `Vault.audit` (L195) | Conservar: O_APPEND, no seguir symlink, rechazo de especiales; log crece y requiere política de mantenimiento del usuario. |
| `Vault.remove` (L203) | Conservar: elimina Markdown e invalida nota, reconciliación retira derivado. |
| `Vault.open` (L211) | Mantener: flock, lectura autoritativa y sync; metadatos ya pueden omitir índice. Aún O(N) stat por apertura, incluso para un ID. |
| `Vault._load_notes` (L281) | Mantener: scandir y validación; deep copy evita contaminar caché, O(N+historial). Mejorar con registros inmutables sólo tras prueba de mutabilidad y seguridad. |
| `Vault.duplicate_index_ready` (L332) | Conservar: no paga construcción de postings en cold CLI ni scopes que exceden cache. |
| `Vault.duplicate_features` (L338) | Conservar: cache de features asociado a firma de nota; invalidación por save/remove. |
| `Vault.sync` (L348) | Conservar: full manifest inicial + dirty final, hashes cacheados. Cuello O(N) inicial; manifest persistente incremental futuro debe preservar ediciones manuales. |

## `telemetry.py`

| Función | Auditoría, decisión y pendiente |
|---|---|
| `_count` (L24) | Conservar: acepta int exacto no bool ni negativos. |
| `_sample` (L30) | Conservar: limita capacidad y saturación, no inventa ocupación. |
| `claude_sample` (L37) | Conservar: usa datos de última API y cache; docs actuales confirman significado de totales; cero tras compactación no libera presupuesto por sí solo. |
| `codex_sample` (L57) | Conservar: usa última medición, no coste acumulado; comprobar esquema real del cliente. |
| `settings` (L75) | Conservar: requiere archivo y sesión explícitos, no elige proyecto desde contenido. |
| `_private_parent` (L85) | Conservar: exige ruta absoluta y propietario/directorio privado; no aislamiento frente a mismo UID. |
| `publish` (L94) | Conservar: escribe sólo datos numéricos y sesión de forma atómica; coste fsync por evento. |
| `read` (L107) | Conservar: validación de tipo, tamaño, sesión y TTL; stale suspende recuperación, puede ser demasiado conservador sin rebase del host. |
| `main` (L132) | Conservar: input acotado, invalida muestra propia malformada; ignora eventos de otras sesiones. |

## Desglose adicional de execute por herramienta

| Operación | Decisión |
|---|---|
| `context_resume` | Ruta Markdown; exactitud del ID y presupuesto; no confundir handle con cuerpo. |
| `memory_stats / memory_reindex` | Conservar acceso a Index y huella; rebuild explícito no debe depender de cache. |
| `memory_store` | Filtra duplicado, conflicto y valor; aún apertura O(N); compacto evita campos que el LLM no debe inventar. |
| `memory_update` | Versión + confirmación; reemplazo completo y historial; no automatizar conflictos. |
| `memory_delete` | Confirmación, purga de derivado y skill local; exportaciones independientes. |
| `memory_evidence` | Ahora no requiere SQLite para recuperar revisión; sigue sujeto al presupuesto activo. |
| `memory_get` | Ahora paginable y sin SQLite cuando no hay grant; versión evita mezclar cambios. |
| `context_retrieve / memory_search` | Sin cambios al ranking por defecto; procedencia opcional y perfil compacto con 4 tarjetas. |
| `memory_conflicts / memory_consolidate (lista)` | Sin índice vectorial, O(N) heurístico; hook compacto omite ejecución repetida. |
| `memory_consolidate (fusión)` | Valida ambas revisiones y autorización; dos archivos no son transacción atómica. Requiere diseño de journal recuperable, no aprobar a ciegas. |
| `memory_export / memory_import` | Confirmación y destino vacío; carga snapshot completo, no autenticado. Validar límites, duplicados de ID y atomicidad multiarchivo en una fase de seguridad. |
| `skill_discover / skill_list` | Sin índice; clasificación por usos y filtro de fuentes; sólo avanzado para descubrimiento. |
| `skill_generate` | Borrador hipótesis, dos fuentes independientes; no publica automáticamente. |
| `skill_validate / skill_approve` | Validación estructural no prueba comportamiento; validación sin índice, publicación confirmada y privada. |
| `context_checkpoint / context_budget_sync / context_budget_status / context_estimate_tokens` | Interceptadas en call/_call, no ramas de execute. El modelo no controla rebase por defecto; token estimate sigue aproximado. |

## Prioridades pendientes y razones

1. Ejecutar los tres contratos STDIO con MCP real, Ruff, sqlite-vec nativo y E5. No se puede sustituir por resultados simulados.
2. Benchmark independiente de modelos pequeños y grandes: mismo conjunto de tareas, llamadas válidas, decisiones incorrectas, exactitud, abstención, tokens reales y latencia. La cantidad de parámetros no determina la ventana.
3. Validar recall y latencia con datos externos para HNSW, INT8 y routing; no hacerlos predeterminados.
4. Reducir O(N) del acceso a Markdown con manifiesto persistente fiable; medir primero costes de seguridad, uso de RAM, invalidación y reconstrucción.
5. Transacciones multiarchivo, importaciones duplicadas, límites de historial y auditoría; requieren contrato de recuperación de fallos y migración de formato.
6. Integración host real: medición confirmada del contexto, no confiar en telemetría inventada ni dar controles de rebase a un modelo. Compacción sigue responsabilidad del cliente.

**Inventario:** 141 funciones/métodos declarados, incluyendo cuatro firmas de protocolo. No se cuentan automáticamente los tests, benchmarks o funciones anidadas como funciones de producto.

## Actualización 0.3.0

Inventario AST del paquete con funciones anidadas y métodos. La cobertura por módulo combina líneas y ramas del proceso pytest con extras. La ejecución en subprocesos, incluida la CLI y parte de MCP, queda fuera del contador. Una función sin cobertura registrada puede haberse ejecutado allí. El análisis estructural no certifica corrección semántica. La revisión histórica por función mantiene sus números de línea originales.

| Módulo | Clases | Funciones | Cobertura % | Sin líneas ejecutadas según coverage |
|---|---:|---:|---:|---|
| `__init__.py` | 0 | 5 | 25.8 | `serve`, `serve.tools`, `serve.handle`, `main` |
| api.py | 15 | 25 | 92.2 | — |
| budget.py | 3 | 14 | 96.6 | — |
| budget_client.py | 1 | 4 | 91.5 | — |
| claude_compaction.py | 1 | 5 | 86.4 | — |
| codex_compaction.py | 1 | 5 | 81.5 | — |
| compaction.py | 2 | 7 | 86.6 | — |
| conflicts.py | 0 | 2 | 88.5 | — |
| dedup.py | 2 | 5 | 97.1 | — |
| events.py | 1 | 3 | 94.9 | — |
| evidence_policy.py | 1 | 21 | 74.6 | `main` |
| experimental_routing.py | 0 | 1 | 78.6 | — |
| experimental_vectors.py | 1 | 12 | 88.2 | `HNSWVectors.clear` |
| hooks.py | 0 | 7 | 65.5 | `_scope_ok`, `main` |
| host_context.py | 2 | 8 | 88.9 | — |
| journal.py | 0 | 7 | 89.9 | — |
| policy_config.py | 0 | 3 | 88.6 | — |
| preventive.py | 1 | 3 | 92.4 | — |
| profiles.py | 6 | 4 | 96.0 | — |
| relations.py | 0 | 2 | 77.4 | — |
| retrieval.py | 3 | 32 | 95.3 | — |
| store.py | 8 | 33 | 94.4 | — |
| telemetry.py | 1 | 10 | 68.6 | `main` |

En vec2context se encontraron 49 clases y 218 funciones.


En benchmarks se encontraron 1 clase y 86 funciones.


En examples se encontraron 0 clases y 4 funciones.

El límite de stdin pendiente en fase 8 quedó implementado en 2 MiB. La CLI rechaza claves duplicadas y anidación que excede la capacidad del parser. El diario valida primero todos los registros y sus destinos. El tiempo es proporcional al tamaño del lote y los archivos afectados. Se conserva en RAM un mapa por ID y un conjunto por publicación. La captura de eventos es proporcional a la cola pendiente entre reconciliaciones. La copia diferida reduce duplicación de objetos en lecturas y exige conservar la separación entre vistas internas y documentos mutables. Véase la [auditoría de producción](AUDIT_PRODUCTION.md) para mediciones y límites.
