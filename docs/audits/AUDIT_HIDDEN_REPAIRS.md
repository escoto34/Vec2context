# Reparación de funciones con pruebas ocultas

Seis tareas compartidas, cuatro condiciones por tarea, tres modelos locales.
Los fallos son mutaciones manuales. Los contratos se redactaron a partir de
dos funciones de Click 8.5.1, dos de HTTPX 0.29.0 y dos de Vec2context en
475557a. El código de las bibliotecas instaladas se mantuvo intacto.

## Reproducción

Desde la raíz en CachyOS, con Python 3.12, Bubblewrap y los modelos ya instalados
en Ollama, ejecutar los siguientes comandos. Cada llamada imprime JSON por línea.
El [archivo de resultados](../../benchmarks/audit-hidden-repairs.json) conserva
las puntuaciones y los contadores sin código generado ni conversaciones.

```bash
uv sync --locked --extra dense
export VEC_HOME="$(mktemp -d)"
.venv/bin/python -m benchmarks.hidden_repairs --controls
.venv/bin/python -m benchmarks.hidden_repairs
.venv/bin/python -m benchmarks.hidden_repairs hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M
.venv/bin/python -m benchmarks.hidden_repairs hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M
.venv/bin/python -m benchmarks.hidden_repairs gemma4:e4b
```

Se pidió una función completa para cada sustituto defectuoso. El mensaje común
incluye la intención y la implementación errónea. Vacío omite el historial.
Reciente conserva las dos últimas notas, sobre publicación y registros.
Completo conserva esas notas y los seis contratos. F selecciona hasta dos
notas por nombre de función con el índice de Vec2context. El orden de las
variantes se permuta con semilla 17. Cada turno es independiente con temperatura
cero, ventana de 4096 y hasta 160 tokens de generación.

El evaluador compara resultados serializados como JSON. Por ello una tupla y
una lista equivalentes cuentan igual. Las entradas de prueba se pasan al
proceso aislado después de la generación. El modelo carece de herramientas
y de acceso a los valores esperados. Se exige pasar los grupos básico y de
bordes completos. Las seis implementaciones originales pasaron las 45
comprobaciones combinadas y todos los sustitutos defectuosos fallaron al
menos una. Cinco defectos sobrevivirían si se usaran solo los ejemplos básicos.

## Recuperación sin generación

Las semillas 17 y 83 cambian el orden de las notas. En ambos órdenes el
contrato correcto apareció entre los dos primeros para 6/6 nombres y 5/6
peticiones naturales. La consulta "Normalize a command name." perdió la
regla de `_posixify`. Las llamadas generativas usan el nombre disponible
en la firma. La muestra no mide identificación automática de la función.

## Resultados por condición

Cada fila suma los tokens comunicados por Ollama en seis intentos. El tiempo
mediano mide la solicitud al modelo, incluye posibles cargas en frío y excluye
la recuperación y el evaluador. Hubo pruebas concurrentes en el equipo.

| Modelo | Historial | Resueltas | Entrada | Salida | Tokens totales por éxito | Mediana ms | Cortes por límite |
|---|---|---:|---:|---:|---:|---:|---:|
| Qwen 3B | Vacío | 0/6 | 275 | 92 | — | 579.0 | 0 |
| Qwen 3B | Reciente | 0/6 | 359 | 92 | — | 587.5 | 0 |
| Qwen 3B | Completo | 1/6 | 1283 | 106 | 1389.0 | 638.5 | 0 |
| Qwen 3B | F | 2/6 | 429 | 135 | 282.0 | 927.0 | 0 |
| MiniCPM 2B | Vacío | 0/6 | 319 | 135 | — | 546.0 | 0 |
| MiniCPM 2B | Reciente | 0/6 | 403 | 94 | — | 435.0 | 0 |
| MiniCPM 2B | Completo | 2/6 | 1357 | 136 | 746.5 | 584.5 | 0 |
| MiniCPM 2B | F | 2/6 | 478 | 216 | 347.0 | 848.5 | 0 |
| Gemma 4 E4B | Vacío | 0/6 | 309 | 144 | — | 3768.5 | 0 |
| Gemma 4 E4B | Reciente | 0/6 | 405 | 248 | — | 8400.0 | 0 |
| Gemma 4 E4B | Completo | 2/6 | 1407 | 323 | 865.0 | 10769.5 | 0 |
| Gemma 4 E4B | F | 5/6 | 476 | 292 | 153.6 | 8586.5 | 0 |

## Interpretación

Frente al historial completo, F ganó cinco comparaciones pareadas y perdió
una de las 18. Qwen ganó en `default_reserve`. MiniCPM ganó en `_posixify`
y perdió en `default_reserve`. Gemma ganó en `_posixify`, `_split_opt` y
`unquote`. F redujo los tokens de entrada en los tres modelos. La latencia
mediana aumentó en Qwen y MiniCPM. Ninguno resolvió `_clean_inline`, aunque
F presentó el contrato en todos los casos. Los datos agregados por grupo de
pruebas no permiten atribuir el error a una línea concreta.

La comparación con historial completo es la más informativa porque conserva
todos los requisitos. En vacío y reciente faltan detalles necesarios para
reconstruir la intención. Solo hay seis problemas y una generación por
combinación. La evaluación no demuestra superioridad general de un modelo
ni cubre parches multiarchivo, herramientas o continuidad entre sesiones.
No se cambian los valores predeterminados de producción.
