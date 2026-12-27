# Selección de implementaciones por pruebas locales (Lab)

Un host Python puede consultar hasta ocho notas candidatas de nivel 2 para
una misma tarea. Se utiliza la primera que quepa y supere todas las pruebas
del **contrato anterior**. El orden lo fija el host. La selección no modifica
las notas, su validación, la CLI ni las herramientas MCP. Para desactivar la
función basta omitir la llamada.

```python
from vec2context.checked_replay import select_checked

def reference(ids, run_isolated, free_bytes):
    result = select_checked(
        ids,
        required=frozenset({"unit", "integration"}),
        check=run_isolated,
        remaining_bytes=free_bytes,
    )
    return result.content if result else None
```

El host proporciona un ejecutor de confianza. Recibe el texto completo y
devuelve un diccionario con exactamente los grupos declarados. Cada valor
debe ser el booleano verdadero. Una excepción interrumpe el proceso. Ante
un fallo de infraestructura el host debe continuar sin referencia o propagar
el error. Nunca ejecute texto recuperado dentro del proceso del host. Use
un entorno aislado con límites de recursos, sin red, secretos ni montajes
del proyecto. El [piloto local](../benchmarks/checked_replay.py) usa Bubblewrap
y compara las salidas con las respuestas esperadas fuera del proceso aislado.

## Límites de confianza

- Los identificadores, el orden, el contrato y el ejecutor proceden del host.
  Las notas, la respuesta del modelo y sus supuestos informes de pruebas
  no tienen autoridad para configurarlos. Los mismos datos de entrada en
  otro proyecto pueden corresponder a otro contrato.
- Reserve antes el espacio de reglas L0, requisitos actuales, respuesta y
  formato. El límite cubre los bytes UTF-8 del cuerpo sin truncarlo. Vuelva a
  contabilizar el mensaje completo con el contador del cliente.
- El host elige el proyecto antes de la llamada. Ejecute fuera del bloqueo
  de la bóveda, sin cambiar las variables del proceso entre hilos.
  El selector descarta notas con ámbito semántico, conflictos detectados,
  hipótesis, versiones retiradas, anclas inválidas o vigencia incompatible.
  Se permiten inferencias y notas sin ancla si el host las incluye y pasan
  las pruebas. Un ancla comprueba correspondencia con una fuente concreta.
- El selector lee Markdown y libera el bloqueo antes de probar. Al aceptar
  comprueba otra vez proyecto, vigencia, ancla, versión y contenido de la
  nota. Los contadores de uso no alteran la identidad. La respuesta representa
  la instantánea de esa segunda lectura. No garantiza vigencia posterior.
- No hay caché de veredictos ni captura de sesiones. Cada llamada repite
  la verificación. Solo se comprueba el comportamiento cubierto por el
  ejecutor. Una nota puede incluir instrucciones maliciosas aunque el código
  pase las pruebas. Trátela como dato no confiable, separado de las
  instrucciones y del contrato vigente. Valide la adaptación por separado.

La ruta no busca automáticamente candidatos, no autoriza escribir archivos
ni promueve respuestas generadas a hechos. Consulte la
[evaluación y el coste de apertura](audits/AUDIT_CHECKED_REPLAY.md) antes de usarla.
