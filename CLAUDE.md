# Simulador_ISE2

Simulador local del examen Trinity ISE II (B2) con corrección por IA y RAG sobre
material propio. Backend FastAPI + frontend Vite/React/TypeScript. Detalles de
funcionalidades y arranque en `README.md`.

## Estructura

- `backend/app/routers/`: endpoints HTTP, delgados.
- `backend/app/services/`: lógica de negocio, RAG y llamadas a Claude.
- `backend/app/models/`: esquemas Pydantic y modelos SQLAlchemy.
- `backend/app/core/`: config y conexiones (SQLite y pgvector).
- `backend/tests/`: tests unitarios (pytest).
- `frontend/`: Vite + React + TypeScript + Tailwind.
- `context/`: material personal del candidato. **Nunca se commitea** (ver `.gitignore`).

## Comandos

Backend (desde `backend/`, Python 3.12):

```bash
pip install -r requirements-ci.txt          # lo mínimo para lint y tests
ruff check app scripts tests                # lint
pytest -v --cov=app                         # tests con cobertura
uvicorn app.main:app --reload --port 8000   # arrancar (requiere requirements.txt y .env)
```

Frontend (desde `frontend/`, Node 22):

```bash
npm ci               # instalar desde el lockfile
npm run lint         # oxlint
npm run build        # tsc -b + vite build (type-check incluido)
npm run dev          # servidor de desarrollo en :5173
```

Pre-commit (desde la raíz; una vez por clon):

```bash
pip install pre-commit && pre-commit install   # activa los hooks en cada commit
pre-commit run --all-files                     # pasarlos a mano sobre todo el repo
```

Hooks en `.pre-commit-config.yaml`: ruff (misma versión que el CI), gitleaks
(secretos) y comprobaciones básicas (fin de fichero, espacios, YAML, ficheros
grandes). Si subes la versión de ruff o gitleaks, súbela también en el CI.

## Antes de dar algo por terminado

Ejecuta en local los mismos comandos que el CI (`.github/workflows/ci.yml`):
lint y tests del backend; lint y build del frontend; `pre-commit run --all-files`.
El job `secrets` del CI escanea toda la historia con gitleaks. No se da un cambio
por bueno con el CI en rojo.

## Reglas de trabajo

- **Nada directo a `main`.** Todo cambio va en una rama y se mergea por pull request
  con el CI en verde. Ramas con prefijo: `feat/`, `fix/`, `chore/`, `docs/`.
- **Cambios en `.github/workflows/`**: se prueban en una rama/PR antes de mergear
  (el workflow tiene `workflow_dispatch` para lanzarlo a mano).
- **Dependencias con versión fijada.** Backend: `requirements.txt` (producción) y
  `requirements-ci.txt` (CI). Frontend: `package-lock.json`. Dependabot propone
  las actualizaciones semanales; se revisan como cualquier PR.
- **Los tests nunca llaman a la API real de Anthropic ni a pgvector.** Se mockean.
  El CI no instala torch, spaCy ni sentence-transformers a propósito.
- **Cobertura:** el umbral de `--cov-fail-under` en el CI es el suelo actual. Al
  añadir tests, súbelo; nunca lo bajes para hacer pasar un PR.
- **Secretos:** `ANTHROPIC_API_KEY` solo en `backend/.env` (ignorado por git).
  Nunca en el frontend, en el código ni en los workflows.
- **Autoría de commits y PR.** No menciones a Claude ni uses `Co-Authored-By`,
  `Claude-Session` ni "Generated with" en commits, PR ni ficheros del repo: el
  autor es el usuario.

## Convenciones de código

- Python: `ruff` con `line-length = 120`, reglas `E, F, W, I, B, UP` (config en
  `backend/pyproject.toml`). Los routers solo orquestan; la lógica va en `services/`.
- TypeScript: `oxlint` y `tsc` estricto; el build debe pasar sin errores de tipos.
- Mensajes de commit en español o inglés, cortos y en imperativo.

## Pendiente (deuda conocida)

- `ruff format` reformatearía unos 20 ficheros del backend. Se hará en una PR
  aparte, solo de formato, y entonces se añade `ruff format --check` al CI.
- Cobertura ~53 %: los servicios de Writing, Reading, RAG y Speaking tienen
  tests; los routers no (`fastapi` no está en `requirements-ci.txt`).
- Speaking: una corrección malformada de la IA deja una sesión guardada y da
  500; un turno malformado da 500 en vez de 502; `conversation` sin `topic`
  da `KeyError` (tests `xfail` en `tests/test_speaking_service.py`).
- Speaking: una sesión sin partes o con todas las transcripciones vacías se
  corrige y se guarda igualmente.
- RAG: si fallan el embedding o pgvector, `retrieve` devuelve `[]` sin dejar
  log; la corrección sigue sin contexto y nadie se entera.
- Writing y Speaking: una puntuación de la IA fuera de 0-100 se guarda tal cual
  (tests `test_correct_*_out_of_range_score_is_stored_as_is`).
- Activar *branch protection* en `main` (Settings → Branches) exigiendo los jobs
  `backend` y `frontend`.
