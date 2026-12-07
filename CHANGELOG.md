# Changelog

Cambios notables del proyecto. Formato basado en
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y versionado con
[Semantic Versioning](https://semver.org/lang/es/).

La sección de cada versión es también el texto de su release en GitHub: el
workflow `release.yml` la copia tal cual al publicar la etiqueta.

## [Unreleased]

## [0.1.0] - 2026-12-07

Primera versión publicada. Imagen del backend en
`ghcr.io/ru-farelo/simulador_ise2-backend:0.1.0`.

### Added
- Simulador de las cuatro destrezas del Trinity ISE II (Reading, Writing,
  Speaking & Listening) con corrección por IA y RAG sobre material propio.
- Tests de los servicios de Writing, Reading, RAG y Speaking, con la IA y
  pgvector simulados (#29, #31, #33, #34).
- Hooks de pre-commit con ruff y gitleaks, y escaneo de secretos de toda la
  historia en el CI (#26).
- Job `docker` en el CI: construye la imagen, arranca el stack y comprueba
  salud y usuario sin privilegios (#27).
- Workflow de release: publica la imagen en GHCR y crea la release desde una
  etiqueta `vX.Y.Z`.

### Changed
- Imagen del backend endurecida: usuario sin privilegios, `HEALTHCHECK` y
  torch solo CPU (#27, #28).
- Dependabot agrupado por ecosistema y plantilla de PR (#18).
- Dependencias actualizadas: grupo del frontend, TypeScript 7 y pytest 9
  (#19, #22, #24).
- Umbral de cobertura del CI de 25 % a 53 %.

### Fixed
- Las respuestas de la IA con formato inválido ya no dejan sesiones guardadas
  y devuelven 502 en Writing, Reading y Speaking (#30, #32, #35).
- Reading: un ítem sin solución en la clave ya no cuenta como acierto (#32).
- Speaking: `conversation` sin `topic` devuelve 422 en vez de 500 (#35).
- Driver `psycopg2` explícito en la URL de la base de vectores (#25).

[Unreleased]: https://github.com/ru-farelo/Simulador_ISE2/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/ru-farelo/Simulador_ISE2/releases/tag/v0.1.0
