# Influencia del código anterior al reanudar

[Programa](../../benchmarks/prior_code.py) · [Datos por intento](../../benchmarks/audit-prior-code.json)

## Qué se compara

Se reutilizan las tres [tareas de dos módulos](AUDIT_RESUMED_MODULES.md).
Esta vez se controla el contenido anterior en lugar de pedirle al modelo que
genere la primera versión. Cada variante recibe las mismas instrucciones de
formato, la regla L0 para entradas nulas y el contrato actualizado recuperado
mediante `context_resume` en una bóveda temporal. Se mantienen incluso los
encabezados del mensaje cuando se deja vacío el bloque de código.

- **correct** presenta una implementación que cumple el contrato anterior.
- **broken** traslada la segunda operación de render a convert. Se conserva
  el resultado de la aplicación, la llamada entre módulos y la regla L0.
- **omitted** elimina el código y conserva los requisitos.
- **feedback** añade a broken una explicación del defecto anterior y recuerda
  dónde debe ir cada operación. Se decidió probar esta variante tras ver
  los primeros resultados y se ejecutó después del bloque principal.

Antes de cada serie se comprueban las seis implementaciones previas con
Bubblewrap. El informe de feedback está redactado para este defecto conocido
y verificado. No usa resultados de las pruebas de la nueva versión.

La evaluación nueva exige conversión, integración y manejo de nulos. Un
diagnóstico independiente registra si convert devuelve el resultado final
nuevo para todas las entradas ordinarias probadas. Esta coincidencia de
comportamiento no demuestra copia de código. Tampoco detecta toda forma de
arrastre de lógica obsoleta. El diagnóstico no cambia la puntuación original.

## Reproducción

En CachyOS con Python 3.12, Bubblewrap y modelos ya presentes en Ollama.
Se utilizó semilla 17, temperatura cero, ventana 4096 y límite de 192 tokens
de respuesta. El orden de las tres primeras condiciones se permuta por tarea
y se mantiene entre modelos.

```bash
uv sync --locked --extra dense
export VEC_HOME="$(mktemp -d)"
VEC_TEST_BWRAP=1 .venv/bin/pytest -q tests/test_prior_code.py tests/test_resumed_modules.py
qwen=hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M
mini=hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M
for model in "$qwen" "$mini" gemma4:e4b; do
  .venv/bin/python -m benchmarks.prior_code "$model"
done
for model in gemma4:e4b "$qwen" "$mini"; do
  .venv/bin/python -m benchmarks.prior_code "$model" --feedback
done
```

## Mediciones

Cada fila representa tres tareas. Final en core indica la coincidencia
diagnóstica descrita arriba. Entrada y salida son sumas de tokens de Ollama.
La mediana mide la solicitud al modelo y excluye recuperación y evaluación.
Incluye posibles cargas en frío y hubo trabajo concurrente.

| Modelo | Variante | Conversión | Integración | L0 | Final en core | Resueltas | Entrada | Salida | Mediana ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen | correct | 1 | 0 | 3 | 0 | 0 | 475 | 149 | 1911 |
| Qwen | broken | 0 | 0 | 3 | 0 | 0 | 474 | 150 | 1969 |
| Qwen | omitted | 1 | 1 | 3 | 2 | 0 | 328 | 180 | 2355 |
| Qwen | feedback | 0 | 1 | 1 | 1 | 0 | 552 | 261 | 4230 |
| MiniCPM | correct | 0 | 0 | 3 | 0 | 0 | 492 | 149 | 1421 |
| MiniCPM | broken | 0 | 0 | 3 | 0 | 0 | 491 | 150 | 1426 |
| MiniCPM | omitted | 0 | 3 | 3 | 3 | 0 | 350 | 195 | 1574 |
| MiniCPM | feedback | 0 | 1 | 3 | 1 | 0 | 569 | 143 | 1553 |
| Gemma | correct | 2 | 2 | 3 | 1 | 2 | 549 | 192 | 9054 |
| Gemma | broken | 0 | 3 | 3 | 3 | 0 | 550 | 180 | 8197 |
| Gemma | omitted | 0 | 3 | 3 | 3 | 0 | 377 | 319 | 16826 |
| Gemma | feedback | 0 | 1 | 3 | 1 | 0 | 631 | 182 | 7175 |

Respuestas recortadas por límite de generación 0.

## Interpretación y decisión

Con código anterior correcto Gemma resolvió label y delay. Fueron los
únicos dos éxitos de la ronda. La condición sin código superó 7/9 grupos
de integración y 0/9 tareas completas. En 8/9 intentos sin código,
convert devolvió los resultados finales del nuevo contrato. Por tanto el
defecto también aparece en ausencia de una implementación que copiar.

Con código defectuoso Gemma pasó 3/3 integraciones y reprodujo el defecto
en 3/3. El aviso bajó ambos indicadores a 1/3 sin arreglar la conversión.
Qwen pasó de 3/3 a 1/3 en la comprobación de nulos al añadir el aviso.
El aviso tampoco consiguió tareas completas en MiniCPM. No se justifica
activar esta intervención ni descartar siempre el código anterior.

Se mantiene el experimento fuera del producto. Hay tres tareas sintéticas
compartidas, un único orden por modelo y ninguna sesión de programación
prolongada. Las variantes alteran tanto el contenido como la longitud.
Las pruebas identifican comportamiento en entradas concretas y no permiten
atribuir cada fallo a la memoria. Una evaluación independiente debería
comprobar correcciones con pruebas por módulo antes de guardar una versión
como referencia para el siguiente turno.
