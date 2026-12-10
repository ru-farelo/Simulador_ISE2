# Traspaso: dónde lo dejamos

Estado del proyecto y siguiente paso. Las decisiones y su porqué están en `decisiones.md`; el plan, en `plan-v0.2.md`; cómo trabajar en el repo, en `CONTRIBUTING.md`.

**Última actualización:** 2026-12-10

## Qué es
Simulador del Trinity ISE II (B2) con corrección por IA y RAG. FastAPI + React, Docker Compose con pgvector. Objetivo de la v0.2: demo pública gratuita como proyecto de portfolio de AI Engineer.

## Estado
- `v0.1.0` publicada (GitHub Release + imagen en GHCR). `main` protegida: PR y CI obligatorios (backend, frontend, secrets, docker).
- Plan v0.2, **M1 (despliegue) en curso**. Hechos, en este orden:
  - P5 (#60): `ingest_context.py` ya no imprime la contraseña de la base de datos.
  - P6 (#61): corpus público (OpenStax, CC BY-NC-SA 4.0, hash fijado) y aviso de IA y de no afiliación en todas las pantallas.
  - P3 (#62): embeddings con FastEmbed (ONNX), sin torch. Imagen 2,39 GB → 753 MB; pico de RAM 529 → 242 MB.
  - P1 (#63): capa propia de proveedores de LLM (Anthropic, Groq, Ollama) con cadenas `LLM_CHAIN` y `LLM_LIGHT_CHAIN` y fallback ante falta de disponibilidad.
- `main` en `def7363`, CI en verde. 203 tests, cobertura mínima 69 %.

## Siguiente paso
P2 (#41): modo demo con límites (por IP, tope diario, caché). Antes, decidir si entra la propuesta de RGPD, porque cambia P2: guardar un hash de la IP y no la IP, plazo de borrado y nota de privacidad.

Después, P4 (#43): despliegue en Render + Neon. Requiere crear antes las cuentas de Groq, Neon y Render (manual).

## Abierto
- Propuestas para cubrir habilidades que piden las ofertas, sin decidir: (1) RGPD en P2 y P9, (2) servidor MCP como P18 opcional, (3) tests de calidad de datos en P7, (4) Cloud Run como segunda nube.
- Primera llamada real a Groq (P4): comprobar si el modo estricto acepta `minimum`/`maximum` en `score` y si sobra o falta el margen de razonamiento de gpt-oss.
- Ollama no está instalado en el portátil: la cadena ligera por defecto (`ollama`) falla en local. Instalarlo o poner `LLM_LIGHT_CHAIN` a otro proveedor.
- Dependabot #21 (anthropic 2.17) y #23 (pypdf 7): probar con clave real y con la ingesta del corpus antes de fusionar.
- Ramas fusionadas por borrar (local y remoto): `fix/redact-db-url`, `feat/ai-notice-public-corpus`, `feat/fastembed-no-torch`, `feat/llm-provider-layer`, y la del experimento `chore/spike-pydantic-ai-size`.

## Pendientes
- Nota de la IA fuera de 0-100 se guarda tal cual (Writing y Speaking).
- Speaking: una sesión vacía se corrige y se guarda igual.
- RAG: si fallan pgvector o el modelo, `retrieve` devuelve `[]` sin dejar log.
- Sin tests de routers: `fastapi` no está en `requirements-ci.txt`.
- 4 warnings de lint en el frontend (Reading, Writing, Speaking).
- `ruff format` pendiente en una PR solo de formato.
- CHANGELOG: añadir lo de M1 en `[Unreleased]` al cerrar el hito.
