# Cobertura de evidencia y parada tras una ampliación

**Decisión.** Mantener los dos controles en Lab, apagados. La ganancia se
concentra en una familia sintética. El piloto no mide sesiones de programación,
ni demuestra que un modelo pequeño alcance a uno mayor.

[Inventario de 102 propuestas](../REVIEW_SYNTHESIS.md) · [Resultados](../../benchmarks/audit-coverage.json) · [Configuración](../ADAPTIVE_CONTEXT.md#cobertura-y-parada-después-de-ampliar-evidencia-lab)

## Qué se comparó

El control es la recuperación progresiva de `362fb98`. Se activaron cobertura
y parada por separado y juntas. Se rotó el orden de las variantes y se mantuvo
el mismo presupuesto por caso. La recuperación no recibe las etiquetas esperadas.
El control comparte bóveda con las otras variantes en cada caso, con seguimiento
de usos desactivado. La caché compartida impide comparar tiempos con una apertura
en frío. Los tiempos del JSON miden recuperación, sin inferencia.

### 100 tareas de coding_lab con el registro real de herramientas

En las cuatro variantes hubo 88/100 recuperaciones de ambos hechos, recall 0,94,
precisión 0,855, 20/20 controles L0 con cuerpo o resumen, abstención en 8/10
consultas negativas, 1,15 búsquedas y 217,14 tokens estimados de filas por tarea.
La métrica L0 verifica presencia, no integridad del texto. Son los mismos casos
de desarrollo de evaluaciones anteriores. La igualdad en este conjunto no prueba
que los controles sean inocuos en otras distribuciones.

En esta ejecución el p95 de recuperación fue 49,48 ms en control, 50,09 con
cobertura, 48,57 con parada y 50,66 con ambas. No hay evidencia de aceleración
general. En `benchmarks.run` las seis estrategias mantuvieron calidad y tokens.
El p95 subió en C, D y F y bajó en A, B y E. Una sola ejecución por versión,
con otras cargas locales, no permite atribuir esas diferencias al cambio.

### Piloto generativo local

Cada celda muestra aciertos exactos sobre 16 preguntas aritméticas. Se usaron
cuatro valores por familia, semillas 2026–2029, temperatura cero, contexto 4096,
salida máxima de 32 tokens y JSON idéntico para la presentación. El transporte
de recuperación fue simulado con respuestas acotadas. Ollama ejecutó las 192
inferencias reales. Se comparó el texto sin espacios exteriores con el entero
esperado, sin extraer números de explicaciones.

| Modelo | Control | Cobertura | Parada revisada | Ambas | Tokens entrada/salida control → ambas |
|---|---:|---:|---:|---:|---:|
| Gemma 4 E4B | 12 | 14 | 12 | 14 | 1867/47 → 1865/48 |
| Qwen2.5 Supercoder 3B Q5_K_M | 4 | 6 | 4 | 6 | 1870/66 → 1868/60 |
| MiniCPM5 2B Q4_K_M | 4 | 5 | 4 | 5 | 2006/84 → 2006/80 |

MiniCPM alcanzó el límite de salida una vez en cada variante. El recuento
de tokens procede de Ollama. No se desglosaron caché, energía ni coste.
Los cuatro valores por familia comparten plantilla. No son réplicas
independientes de tareas reales.

- **Nota autosuficiente.** La parada revisada sigue buscando. Aceptamos ese
  coste porque la primera respuesta no demuestra que no haya excepciones.
- **Hechos separados bajo presión.** La cobertura entregó ambos hechos en
  4/4 frente a 2/4. De aquí proceden todas las ganancias generativas.
- **Excepción oculta.** Las cuatro variantes entregaron ambas notas en 2/4.
  Una excepción puede reutilizar exactamente el vocabulario de la regla.
- **Relación explícita.** La parada revisada redujo de tres a dos llamadas
  (incluida la lectura por ID) sin perder ninguna de las cuatro parejas.

### Variante rechazada

En una fase previa de 48 inferencias con Gemma, detenerse al encontrar todos
los términos en una sola nota redujo el resultado de 8/12 a 6/12 sin cobertura.
En las excepciones bajó de 2/4 a 0/4. El banco conserva esa condición para
reproducir el fallo en las tres plantillas originales. El host no la ofrece.
El piloto revisado reutiliza esos ejemplos y añade las relaciones. Hace falta
un conjunto independiente para promover cualquiera de las dos opciones.

## Corrección independiente del selector de árbol

El acumulador izquierdo omitía las primeras `min_leaf - 1` etiquetas. Se incluyen
antes de comparar cortes. Se calcula la suma de cuadrados una vez por nodo y
se copian las particiones únicamente al elegir el corte ganador. El ordenamiento
por atributo sigue costando O(n log n). Las pruebas comparan con búsqueda
exhaustiva para mínimos 1, 2 y 4 y etiquetas invertidas y continuas.

En cProfile, con 512 filas, 8 atributos uniformes de Random(142), etiqueta
igual a la condición primer atributo mayor que 0,5, profundidad 3, mínimo 4
y prior 0,5, las llamadas a sum bajaron de 4045 a 5. Es una medida del trabajo
del constructor, no de latencia de una sesión. Este árbol no eligió las variantes
del piloto.

## Reproducción

Tras `uv sync --locked --extra dense`, usar una bóveda temporal privada.
Los comandos con modelo requieren esas etiquetas ya instaladas en Ollama local.

```sh
export VEC_HOME="$(mktemp -d)"
.venv/bin/python -m benchmarks.run
.venv/bin/python -m benchmarks.progressive_eval
.venv/bin/python -m benchmarks.coverage_eval
.venv/bin/python -m benchmarks.coverage_eval --lexical --model gemma4:e4b
.venv/bin/python -m benchmarks.coverage_eval --model gemma4:e4b
.venv/bin/python -m benchmarks.coverage_eval --model hf.co/escoto34/qwen2.5-supercoder-3b-Instruct:Q5_K_M
.venv/bin/python -m benchmarks.coverage_eval --model hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M
```
