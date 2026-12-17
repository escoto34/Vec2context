# Cambios

## Sin publicar (Adaptive Lab y Google Antigravity)

- Integración nativa con Google Antigravity: adaptador `antigravity` en `vec2context-hook` (`SessionStart`, `PreInvocation`, `PostToolUse`, `Stop`), detección de capacidades por cliente, aislamiento opcional por subagente (`VEC_SUBAGENT_ISOLATE=1`), plantillas de configuración y plugin en `examples/` y guía en [ANTIGRAVITY.md](ANTIGRAVITY.md).
- Módulo experimental de representaciones (`vec2context.representation`, `VEC_CONTEXT_FORMAT`): `json`, `compact_markdown`, `natural_text`, `kv`, `toon`, `declarative` y `code_specialized` con ordenación por dependencias y preservación de procedencia.
- Recuperación progresiva acotada (`vec2context.progressive`, `VEC_PROGRESSIVE_RETRIEVAL`): extracción de identificadores, expansión de relaciones/cuerpos sin expulsar restricciones L0, prevención de ciclos, resolución temporal y abstención.
- Orquestador de probabilidad de éxito (`vec2context.success_orchestrator`, `VEC_SUCCESS_SELECTOR`): reglas deterministas, regresión logística, árbol de decisión, gradient boosting, contextual bandit (LinUCB) y frontera de Pareto multiobjetivo con fallback determinista por incertidumbre.
- Auditoría experimental en [AUDIT_ADAPTIVE.md](AUDIT_ADAPTIVE.md) y métricas en [benchmarks/audit-adaptive.json](benchmarks/audit-adaptive.json).

## 0.3.0

- Diario privado para reanudar lotes Markdown, validación de copias y exportación incremental.
- Copias bajo demanda, seguimiento de uso reversible y reconciliación opcional por eventos de Linux.
- Anclas por commit local, reserva basada en salida y perfiles según el límite de herramientas del cliente.
- Lab incorpora expansión de intención, MMR, fragmentación de código, rutas temáticas y medición INT4.
- Pilotos locales reproducibles y medidas de escala en [la auditoría](AUDIT_PRODUCTION.md).

- Perfiles MCP con modo de sólo lectura del servidor y bloqueo de checkpoints en hooks.
- Copias con límite de 64 MiB, validación de IDs únicos y autorización vinculada al contenido.
- Persistencia de renombrados con fsync de directorio y rechazo de autorizaciones con fecha futura.
- CI construye e instala la rueda en un entorno limpio, además de las pruebas nativas.

## 0.2.0

Comparación de valores de configuración en español e inglés, con controles de entorno y unidades. E5 cubre el documento completo mediante ventanas solapadas y agrupa resultados por memoria. Migración automática del índice SQLite. Se mantiene el límite de 6000 caracteres por nota. Los adaptadores personalizados de VectorStore deben admitir desplazamientos y devolver un resultado por ID con similitud máxima, desplazamiento ganador e indicador de múltiples ventanas.

## 0.1.0

Primera entrega local para Linux con servidor MCP STDIO, CLI, bóveda Markdown versionada y búsqueda híbrida SQLite. Incluye E5 opcional, hooks por proyecto, tres skills y evaluación reproducible. Las pruebas de cliente verifican conexión y descubrimiento. La evaluación no cubre inferencia generativa, ARM64 ni compactación nativa.
