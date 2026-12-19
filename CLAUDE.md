# Instrucciones para Claude Code

Lee primero la guía del proyecto, que vale para cualquier agente:

@AGENTS.md

## Equipo de modelos (Claude Code)

En las sesiones de Claude Code, el trabajo se reparte entre tres modelos:

- **Opus** (la sesión principal) **piensa**: entiende la petición, planifica, reparte el trabajo y revisa el resultado.
- **Haiku** (subagente `lector`, en `.claude/agents/lector.md`) **lee el proyecto**: úsalo para explorar, localizar código
  y comprobar cambios, en vez de leer archivos grandes desde la sesión principal. Lanza varios en paralelo si las preguntas son independientes.
- **Sonnet** (subagente `programador`, en `.claude/agents/programador.md`) **escribe el código**: delega en él los cambios con
  instrucciones autocontenidas (archivos, cambios exactos, cómo comprobarlo). Si son varias partes en archivos distintos, varios en paralelo.

Flujo: explorar con `lector` → planificar → implementar con `programador` → revisar (Opus) → rama y pull request.
Para cambios muy pequeños (una línea, un texto) no hace falta delegar.
