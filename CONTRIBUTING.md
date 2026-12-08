# Cómo trabajar en este repo

Funcionalidades y arranque en `README.md`. Estado actual en `docs/traspaso.md` y decisiones con su porqué en `docs/decisiones.md`.

## Estructura

- `backend/app/routers/`: endpoints HTTP, delgados.
- `backend/app/services/`: lógica de negocio, RAG y llamadas al LLM.
- `backend/app/models/`: esquemas Pydantic y modelos SQLAlchemy.
- `backend/app/core/`: config y conexiones (SQLite y pgvector).
- `backend/tests/`: tests unitarios (pytest).
- `frontend/`: Vite + React + TypeScript + Tailwind.
- `context/`: material personal de estudio. **Nunca se commitea** (ver `.gitignore`).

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

Hooks en `.pre-commit-config.yaml`: ruff (misma versión que el CI), gitleaks (secretos) y comprobaciones básicas (fin de fichero, espacios, YAML, ficheros grandes). Si subes la versión de ruff o gitleaks, súbela también en el CI.

## Antes de abrir una PR

Ejecuta en local lo mismo que el CI (`.github/workflows/ci.yml`): lint y tests del backend, lint y build del frontend, y `pre-commit run --all-files`. El job `secrets` escanea toda la historia con gitleaks. Un cambio con el CI en rojo no se fusiona.

## Reglas

- **Nada directo a `main`.** `main` está protegida: todo cambio va en una rama y se fusiona por PR con `backend`, `frontend`, `secrets` y `docker` en verde.
- **Ramas:** `feat/`, `fix/`, `chore/`, `docs/`, `test/` y `ci/`. Una rama por issue y PR con `Closes #N`.
- **Commits:** Conventional Commits en inglés, en imperativo y cortos (`feat: add provider layer`), un cambio lógico por commit.
- **PR:** siguen `.github/pull_request_template.md`.
- **Cambios en `.github/workflows/`:** se prueban en su PR antes de fusionar (el CI tiene `workflow_dispatch`).
- **Dependencias con versión fijada.** Backend: `requirements.txt` (producción), `requirements-ci.txt` (CI) y `requirements-dev.txt`. Frontend: `package-lock.json`. Dependabot propone actualizaciones semanales; se revisan como cualquier PR.
- **Los tests nunca llaman a la API real del LLM ni a pgvector.** Se mockean. El CI no instala torch, spaCy ni sentence-transformers a propósito.
- **Cobertura:** el `--cov-fail-under` del CI es el suelo actual. Al añadir tests se sube; nunca se baja para que pase una PR.
- **Secretos:** las API keys solo en `backend/.env` (ignorado por git). Nunca en el frontend, en el código ni en los workflows.

## Convenciones de código

- Python: `ruff` con `line-length = 120` y reglas `E, F, W, I, B, UP` (config en `backend/pyproject.toml`). Los routers solo orquestan; la lógica va en `services/`.
- TypeScript: `oxlint` y `tsc` estricto; el build pasa sin errores de tipos.
