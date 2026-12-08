# Traspaso: dónde lo dejamos

Se sobrescribe al cerrar cada sesión. Lo primero que lee un chat nuevo, junto con `CLAUDE.md`. Las decisiones y su porqué están en `decisiones.md`.

**Última actualización:** 2026-12-08

## Qué es
Simulador local del Trinity ISE II (B2) con corrección por IA y RAG sobre material propio. FastAPI + React, Docker Compose con pgvector.

## Estado
Plan "nivel producción" de 6 pasos, completo (PR #18-#37, todas fusionadas, CI en verde en `main` 0209520):
- Higiene del repo, Dependabot agrupado, plantilla de PR, regla de autoría.
- pre-commit (ruff, gitleaks) y job `secrets` con gitleaks sobre toda la historia.
- Job `docker`: build, arranque con `--wait`, health y usuario no root. Imagen con torch solo CPU.
- Tests de Writing, Reading, RAG y Speaking (124 + 2 de versión). Cobertura mínima 53 %.
- 7 fallos corregidos: IA malformada → 502 sin guardar nada; ítems sin clave; conversation sin topic → 422.
- Release `v0.1.0` publicada: GitHub Release + `ghcr.io/ru-farelo/simulador_ise2-backend` (0.1.0, 0.1, latest), pública.
- Actions en versiones Node 24 (#37).

## Siguiente paso
Activar branch protection en `main` exigiendo `backend`, `frontend`, `secrets` y `docker` (lo hace el usuario).

## Abierto
- PR de Dependabot #20 (grupo backend): antes, cambiar `VECTOR_DB_URL` del `.env` a `postgresql+psycopg2://`.
- #21 (anthropic 2.17): probar con una API key real en `.env`.
- #23 (pypdf 7): probar la ingesta con un PDF real de `context/` (lo hace el usuario).

## Pendientes (máximo 10)
- Nota de la IA fuera de 0-100 se guarda tal cual (Writing y Speaking).
- Speaking: una sesión vacía se corrige y se guarda igual.
- RAG: si fallan pgvector o el modelo, no deja log.
- Sin tests de routers: `fastapi` no está en `requirements-ci.txt`.
- 4 warnings de lint en el frontend (Reading, Writing, Speaking).
- `ruff format` pendiente en una PR solo de formato.
- `scripts/ingest_context.py:61` imprime `VECTOR_DB_URL` con la contraseña.
- CLAUDE.md: prefijos de rama (`test/`, `ci/`) e idioma de commits desalineados con la práctica.
- Documentar `requirements-dev.txt`; valorar fijar actions por SHA.
- Borrar la rama local `backup/main-antes-limpieza` y las ramas locales ya fusionadas.
