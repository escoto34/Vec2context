# Actualización coordinada de dos módulos tras una interrupción

[Programa](../../benchmarks/resumed_modules.py) · [Mediciones](../../benchmarks/audit-resumed-modules.json)

Tres tareas sintéticas requieren implementar `convert` en `core.py` y usarlo
desde `render` en `app.py`. Cambian las dos operaciones a la vez. En las
tres tareas se conserva una regla L0 sobre entradas nulas. El primer turno
produce una solución inicial, incluso si contiene errores. Cada rama del
segundo turno recibe exactamente ese texto. Las respuestas de una rama
no se usan para las demás.

| Tarea | Primera versión | Requisito posterior |
|---|---|---|
| quota | Duplicar y restar 1 | Triplicar y sumar 7 |
| label | Minúsculas y prefijo old | Recortar, mayúsculas y prefijo V2 |
| delay | Minutos por defecto y factor 10 | Minutos por exceso y factor 3 |

Las tres ramas del piloto usan la semilla 17 con orden aleatorio por tarea.

- **recent** conserva las dos últimas notas ajenas al cambio.
- **full** incluye la regla, los dos contratos en orden y 24 notas distractoras.
- **resume** guarda la regla y ambos checkpoints en una bóveda temporal mediante
  la API local. El host conoce el ID del segundo checkpoint. Con un presupuesto
  de 800, se exige recuperar solo la regla y el nuevo contrato. El host entrega
  al modelo el texto de los dos elementos.

El piloto simula la pérdida de historial con llamadas independientes a Ollama.
Se preparan los checkpoints a partir de instrucciones conocidas. No se evalúa
resumen automático, detección del momento de compactar, selección de ID ni
una sesión nativa prolongada. La rama reciente carece de los requisitos
nuevos. La comparación principal es entre full y resume.

## Evaluación

Cada respuesta se divide por el separador solicitado `# app.py`. En Bubblewrap,
el evaluador compila dos módulos Python en memoria con espacios de nombres
distintos. Los resultados esperados permanecen fuera del proceso aislado.
Se comprueba la conversión, el resultado integrado con llamada observada a
`convert(x)` para cada entrada ordinaria y la conservación de la regla L0.
Una llamada observada no demuestra dependencia causal del resultado.
Se exige superar los tres grupos para contar un éxito. Los fallos de formato
o carga pueden afectar a los tres grupos, incluida la métrica de la regla.
Las pruebas de control verifican las seis soluciones de referencia, el
rechazo de versiones intercambiadas y de implementaciones que omiten la llamada.

## Reproducción

En CachyOS con Bubblewrap y los modelos instalados en Ollama se usó Python
3.12, temperatura cero, ventana 4096 y máximo 192 tokens de salida.

```bash
uv sync --locked --extra dense
export VEC_HOME="$(mktemp -d)"
VEC_TEST_BWRAP=1 .venv/bin/pytest -q tests/test_resumed_modules.py
qwen=hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M
mini=hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M
for model in "$qwen" "$mini" gemma4:e4b; do
  .venv/bin/python -m benchmarks.resumed_modules "$model"
done
for model in "$qwen" "$mini"; do
  .venv/bin/python -m benchmarks.resumed_modules "$model" --compare-labels --seed 83
done
```

## Piloto principal

Cada fila reúne tres tareas. Se suman los tokens que informa Ollama por
condición. La mediana corresponde a la llamada al modelo, excluye el coste
de lectura y evaluación y puede incluir carga del modelo. Hubo trabajo
concurrente. La primera respuesta se comparte entre las ramas y se contabiliza
por separado.

| Modelo | Rama | Conversión | Integración | L0 | Resueltas | Entrada | Salida | Mediana ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen | initial | 1 | 2 | 3 | 0 | 260 | 140 | 1401 |
| Qwen | recent | 0 | 0 | 3 | 0 | 479 | 140 | 1672 |
| Qwen | full | 0 | 1 | 3 | 0 | 1490 | 139 | 3558 |
| Qwen | resume | 1 | 0 | 2 | 0 | 465 | 148 | 1838 |
| MiniCPM | initial | 1 | 3 | 3 | 1 | 274 | 177 | 1433 |
| MiniCPM | recent | 0 | 0 | 3 | 0 | 534 | 177 | 1461 |
| MiniCPM | full | 1 | 2 | 3 | 1 | 1578 | 180 | 2986 |
| MiniCPM | resume | 1 | 2 | 3 | 1 | 521 | 180 | 1682 |
| Gemma | initial | 0 | 3 | 3 | 0 | 297 | 208 | 15095 |
| Gemma | recent | 0 | 0 | 2 | 0 | 601 | 193 | 13255 |
| Gemma | full | 0 | 3 | 3 | 0 | 1686 | 209 | 16425 |
| Gemma | resume | 0 | 3 | 3 | 0 | 585 | 204 | 13041 |

Respuestas interrumpidas por límite de salida en esta ronda 0.

## Prueba exploratoria de etiquetas

Tras observar los primeros resultados se repitió el primer turno con semilla
83 en los dos modelos pequeños. Se contrastaron dos checkpoints recuperados
por ID con el mismo texto inicial de cada modelo. La variante labeled añade
el nombre de archivo y función delante de cada instrucción. La división
en dos frases es específica de estas tareas. Se reutilizaron los mismos
problemas, de modo que este análisis requiere validación independiente.

| Modelo | Rama | Conversión | Integración | L0 | Resueltas | Entrada | Salida | Mediana ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen | initial | 1 | 2 | 3 | 0 | 260 | 140 | 1595 |
| Qwen | resume | 1 | 0 | 2 | 0 | 465 | 148 | 1584 |
| Qwen | labeled | 2 | 1 | 0 | 0 | 495 | 152 | 1854 |
| MiniCPM | initial | 1 | 3 | 3 | 1 | 274 | 177 | 1391 |
| MiniCPM | resume | 1 | 2 | 3 | 1 | 521 | 180 | 1402 |
| MiniCPM | labeled | 1 | 1 | 3 | 1 | 550 | 186 | 1763 |

Respuestas interrumpidas por límite de salida en esta ronda 0.

## Decisión

En el segundo turno full y resume resolvieron 1/9 cada uno, en ambos
casos MiniCPM en label. Recent obtuvo 0/9. Resume redujo la entrada de
4754 a 1571 tokens (67,0 %) y pasó las comprobaciones de L0 en 8/9 frente
a 9/9 con full. Gemma superó las tres pruebas de integración en ambas
ramas y falló las tres de conversión. Evaluar solo la salida de la aplicación
habría ocultado el incumplimiento del contrato de core.

Las etiquetas mantuvieron el resultado completo en 1/6. En Qwen la
conversión pasó de 1/3 a 2/3 y L0 de 2/3 a 0/3. El formato queda en el
benchmark sin cambios en el producto. Los tres problemas compartidos y
los primeros turnos débiles limitan la interpretación. Conviene aislar el
efecto de arrastrar errores iniciales mediante un control con código inicial
correcto y probar repositorios reales antes de decidir sobre Core.
