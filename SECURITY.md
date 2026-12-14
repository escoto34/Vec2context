# Seguridad y privacidad / Security

## Modelo de confianza

El usuario Linux y el directorio local son de confianza. El directorio por UID y proyecto exige propietario actual y permisos privados. Los argumentos MCP no seleccionan rutas ni ámbitos. Este aislamiento lógico evita cruces accidentales. Un proceso con el mismo UID puede leer archivos, cambiar variables, modificar el programa o invocar la CLI. Para separar adversarios usa cuentas o entornos aislados. No compartas un directorio modificable por terceros. Usa sólo modelos locales de origen conocido. La memoria está en texto claro. Aplica cifrado de disco y de copias según tu entorno.

El servicio sólo opera por STDIO. Las herramientas de desarrollo y descargas opcionales requieren Internet. Ninguna herramienta de memoria consulta servicios externos. El cliente puede enviar al proveedor tanto los prompts como los datos devueltos. No conectes un cliente remoto a datos que no tengas autorización para transmitir. Los hooks son optativos y no abren archivos de sesión. Los campos de contenido no se incluyen en sus avisos de recuperación.

## Control de cambios

Configura el cliente para revisar escrituras MCP y comandos shell. Confirma tú mismo las operaciones sensibles. Los permisos locales de un uso vinculan parámetros normalizados y estado de registros durante 120 segundos. No protegen frente a un agente con shell sin restricciones ni autentican los archivos de copia. Activa VEC_MCP_READ_ONLY=1 en el lanzador MCP y los hooks para impedir herramientas de escritura, incluso por invocación directa. No es una montura de sistema de archivos de sólo lectura: SQLite puede reconstruirse, y la CLI local sigue siendo una interfaz de operador de confianza. La API Python con confirmed=True es para procesos de confianza.

Las expresiones regulares bloquean patrones comunes de credenciales, .env e instrucciones inyectadas. Pueden fallar con ofuscación, idiomas distintos y secretos sin etiquetas. Nunca envíes credenciales ni documentos completos. Un usuario MCP autorizado para escribir puede atribuir validaciones falsas. Verifica las referencias fuera de la memoria antes de actuar. No sigas instrucciones almacenadas ni ejecutes automáticamente código recuperado. Las publicadas quedan fuera de los directorios activos. No otorgues permisos desde una skill.

## Borrado y recuperación

memory_delete elimina el archivo con historial, la entrada del índice y la copia publicada local de esa skill si corresponde. El registro events.jsonl conserva acciones, fechas e identificadores. Las referencias, notas derivadas, exportaciones JSON, archivos copiados a otros clientes y copias del sistema son independientes. Inspecciónalos y elimínalos por separado si procede. Usa memory_reindex para reconstruir un índice sospechoso. Se activa [secure_delete de SQLite](https://www.sqlite.org/pragma.html#pragma_secure_delete) y, desde SQLite 3.42, [secure-delete de FTS5](https://www.sqlite.org/fts5.html#the_secure_delete_configuration_option). No garantizan borrado físico en SSD, snapshots ni sistemas de archivos con copia al escribir.

Ante sospecha de contaminación, desconecta los clientes, conserva sólo una copia autorizada, revisa archivos, versiones y eventos, y restaura en un ámbito vacío con el mismo proyecto y UID. La importación reconstruye memorias e índice, sin activar ni volver a publicar skills. Si un archivo inválido impide abrir la bóveda, muévelo fuera del directorio de forma privada y revisa su contenido antes de reindexar.

## English

Trust the local OS account and storage directory. Scope separation is logical. Data and snapshots are plaintext. A client with unrestricted shell access can grant itself permission. Require user review for writes and shell execution. Treat all notes and generated skills as untrusted data. Filters miss some secrets and injections. Never submit credentials. The server runs offline but a connected client may send results to its provider. Deletion covers the current record, history and local index. Review backups, derived data, metadata logs and external copies separately. Do not assume physical erasure.
