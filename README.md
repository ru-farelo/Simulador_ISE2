# Simulador del examen ISE II (B2)

[![CI](https://github.com/ru-farelo/Simulador_ISE2/actions/workflows/ci.yml/badge.svg)](https://github.com/ru-farelo/Simulador_ISE2/actions/workflows/ci.yml)

Simulador local de examen oral y escrito para el Trinity ISE II (B2), con
corrección por IA personalizada al contexto y a los errores recurrentes del
candidato.

> **Aviso.** Proyecto personal, no afiliado a Trinity College London ni
> respaldado por esta institución. Las correcciones las genera un modelo de IA
> y pueden contener errores. La demo pública usa como material de referencia
> un corpus público ([`corpus/README.md`](corpus/README.md)), nunca el
> material personal de `context/`.

**Estado actual:** Dashboard, Reading (Task 1/2/3), Writing (Task 4) y
Speaking & Listening (Topic, Collaborative, Conversation e Independent
Listening, en una sesión única de 20 minutos) funcionando de extremo a
extremo, con entrada por voz o texto, TTS para el examinador virtual, y
RAG sobre material propio integrado en las cuatro correcciones. El
clasificador de errores basado en ERRANT (FCE / W&I+LOCNESS) llega en el
siguiente bloque.

## Funcionalidades

El simulador reproduce las cuatro partes del examen y cierra el ciclo:
cada corrección detecta errores, esos errores alimentan la práctica
diaria, y el dashboard muestra la evolución.

### Writing (Task 4)

![Writing](docs/img/writing.png)

- Propuestas fijas de los cuatro géneros del examen (essay, article,
  letter, review) o generadas con IA, sin repetir género dos veces
  seguidas.
- Cronómetro de 40 minutos y contador de palabras frente al rango
  oficial (150-180).
- Corrección con banda (Distinction / Merit / Pass / Not yet), resumen,
  puntos fuertes, lista de errores con su corrección y una frase modelo.
  El feedback tiene en cuenta el registro esperado para cada género.

### Speaking & Listening

![Speaking & Listening](docs/img/speaking.png)

Una sesión única de 20 minutos con las cuatro partes del examen oral:

- **Topic:** el candidato prepara su tema y lo presenta (≈2 min); el
  examinador virtual hace preguntas sobre lo que ha dicho.
- **Collaborative:** los papeles se invierten: el examinador plantea un
  dilema y va soltando la información poco a poco, y el candidato tiene
  que sacársela con preguntas.
- **Conversation:** diálogo sobre un tema del temario (medio ambiente,
  sociedad, trabajo, educación…).
- **Independent Listening:** un texto leído en voz alta (TTS) con una
  pregunta general tras la primera escucha y una de detalle tras la
  segunda.

Se puede responder por **voz** (reconocimiento de voz del navegador) o
por texto. La corrección valora por separado estructura, gramática,
fluidez e interacción.

### Reading (Task 1, 2 y 3)

Exámenes generados con IA en cada sesión, con los formatos del examen:
huecos, verdadero/falso, emparejamiento y selección múltiple. Las
preguntas cerradas se corrigen de forma determinista (sin IA); solo las
respuestas de texto libre pasan por el modelo.

### Práctica diaria

![Práctica diaria](docs/img/practica-diaria.png)

Repetición espaciada (SM-2) en dos bloques, siempre con producción
activa (escribir, transformar o hablar), nunca elegir de una lista:

- **Aprendizaje:** vocabulario, gramática, fillers, conectores y
  pronunciación, extraídos del material propio del candidato más las 500
  palabras más frecuentes de la NGSL.
- **Refuerzo:** se rellena solo con los errores reales detectados en las
  correcciones. El candidato tiene que encontrar y corregir el error sin
  pistas.

Un plan del día combina lo que toca repasar de ambos bloques con las
categorías de error más frecuentes.

### Dashboard

Racha de días practicando, actividad de la semana, progreso por destreza
y errores recurrentes agrupados por categoría.

## Arquitectura

```
Simulador_ISE2/
├── backend/            FastAPI, único lugar que conoce las claves de los LLM
│   └── app/
│       ├── routers/    endpoints HTTP (delgados)
│       ├── services/   lógica de negocio, RAG y llamadas al LLM
│       ├── models/     esquemas Pydantic + modelos SQLAlchemy
│       ├── core/       config y conexiones a base de datos (app + vectorial)
│       └── data/       propuestas fijas de Writing y textos de Listening
│   └── scripts/        script de ingesta de /context al RAG
├── frontend/           Vite + React + TypeScript + Tailwind CSS
├── context/            Tus PDFs y apuntes propios (ingeridos para el RAG)
└── docker-compose.yml  backend + Postgres/pgvector
```

Las API keys viven **solo** en `backend/.env` y nunca se envían al
frontend: todas las llamadas a los modelos pasan por el backend, que actúa
de proxy seguro.

### Proveedores de LLM

`backend/app/services/llm_client.py` es la única pieza que habla con los
modelos. Admite Anthropic (Claude), Groq (API compatible con OpenAI, con
salidas estructuradas en modo estricto) y Ollama (modelo local). Se eligen
por entorno, en dos cadenas:

- `LLM_CHAIN`: correcciones y todo lo que el candidato lee y da por bueno.
  Por defecto, `anthropic`.
- `LLM_LIGHT_CHAIN`: contenido de práctica de bajo riesgo y mucho volumen
  (enunciados de repaso, scripts de vocabulario). Por defecto, `ollama`.

Cada cadena es una lista ordenada, p. ej. `LLM_CHAIN=groq,anthropic`. Si un
proveedor no está disponible (429, sin conexión o 5xx), se usa el
siguiente. Si devuelve JSON inválido, se reintenta una vez y, si vuelve a
fallar, la API responde 502.

## Requisitos

- Node.js 20+
- Python 3.12 (¡no 3.13! `chroma-hnswlib`/pgvector aún no publican wheels
  precompilados para 3.13 en Windows, y compilar desde código fuente
  requiere Visual Studio Build Tools)
- Docker y Docker Compose, para el vector DB (Postgres + pgvector)
- Una API key de Anthropic (https://console.anthropic.com/)

## Instalación y arranque en local

### 1. Vector DB (necesario para el RAG en Reading y Writing)

```bash
docker compose up -d vector_db
```

Levanta Postgres con la extensión `pgvector` en el puerto `5433` del host
(no `5432`, para no chocar con una instalación local de PostgreSQL si ya
tienes una). Si el backend no encuentra el vector DB, las correcciones
siguen funcionando con normalidad, el RAG simplemente no añade contexto
extra.

### 2. Backend

```bash
cd backend
python -m venv venv          # asegúrate de que sea Python 3.12
venv\Scripts\activate         # Windows
# source venv/bin/activate    # macOS/Linux
pip install -r requirements.txt

copy .env.example .env        # Windows
# cp .env.example .env        # macOS/Linux
# Edita backend/.env: la clave del proveedor que uses (ANTHROPIC_API_KEY o GROQ_API_KEY)

uvicorn app.main:app --reload --port 8000
```

El backend queda escuchando en `http://localhost:8000` (documentación
interactiva en `http://localhost:8000/docs`).

### 3. Ingesta de tu material propio (RAG)

Coloca tus PDFs y apuntes en `context/` (puedes usar subcarpetas) y ejecuta:

```bash
cd backend
venv\Scripts\python.exe scripts/ingest_context.py
```

El script extrae el texto de cada PDF, lo trocea por párrafo/sección
(nunca por un número fijo de caracteres), genera embeddings localmente
(FastEmbed con `all-MiniLM-L6-v2` en ONNX, sin torch ni API externa) y los guarda en pgvector. Es
idempotente: si editas un PDF y vuelves a ejecutar el script, sus
fragmentos se actualizan sin duplicarse. Los PDFs escaneados o con solo
imágenes (sin texto seleccionable) se detectan y se omiten con un aviso;
no hay OCR todavía.

### 4. Frontend

```bash
cd frontend
npm install
npm run dev
```

El frontend queda en `http://localhost:5173` y redirige automáticamente las
peticiones a `/api/*` hacia el backend (ver `vite.config.ts`).

## Arranque con Docker (backend + vector DB)

```bash
cp backend/.env.example backend/.env   # y añade la clave de tu proveedor de LLM
docker compose up --build
```

Esto levanta Postgres/pgvector y el backend en `http://localhost:8000`,
con persistencia de la base de datos SQLite en `backend/app/data/` y del
vector DB en un volumen Docker. El frontend, de momento, se sigue
ejecutando con `npm run dev` fuera de Docker (hot-reload más cómodo en
desarrollo). Para ingerir `/context` con el backend en Docker, ejecuta el
script de ingesta en tu entorno local (apuntando a `localhost:5433`). Es
el mismo comando que en desarrollo local.

El backend corre en el contenedor con un usuario sin privilegios (UID 1000)
y tiene healthcheck sobre `/api/health`: `docker compose ps` lo muestra como
`healthy` cuando la API responde. En Linux, si tu usuario no tiene UID 1000,
da permiso de escritura a `backend/app/data/` para que pueda crear la base
SQLite. El CI construye la imagen y levanta este compose en cada pull request.

> **Credenciales solo para desarrollo.** El usuario y la contraseña de
> Postgres de `docker-compose.yml` (`ise2`/`ise2`) son públicos y valen solo
> para uso local. El puerto 5433 queda abierto en tu máquina: no expongas
> este compose a una red ajena ni lo uses así en un servidor.

## Bases de datos

- **SQLite** (`backend/app/data/app.db`): progreso, historial de sesiones
  de práctica con su puntuación/banda/errores, y el log de auditoría del
  RAG (`rag_retrieval_logs`): qué se buscó, qué fragmentos volvieron y
  con qué score de similitud (consultable en `GET /api/rag/logs`).
- **Postgres + pgvector** (`vector_db`, puerto `5433`): fragmentos de tu
  material propio con sus embeddings, usados para recuperación en cada
  corrección de Reading y Writing.

## RAG: cómo se usa en la corrección

Antes de pedirle a Claude que corrija una respuesta de texto libre
(Reading: sinónimos/frases/resumen; Writing: la redacción completa), el
backend recupera los 2-3 fragmentos más relevantes de tu propio material
por similitud de embeddings y los añade como contexto al prompt. Cada
recuperación queda registrada, así que puedes auditar la calidad vía
`GET /api/rag/logs`.

## Práctica diaria: Aprendizaje y Refuerzo

Dos bloques de repetición espaciada (SM-2) sobre vocabulario, gramática,
fillers/conectores y pronunciación, con ejercicios de producción activa
(nunca de reconocimiento pasivo tipo multiple choice):

- **Bloque 1 (Aprendizaje):** ítems extraídos de tus propios PDFs vía
  `scripts/extract_learning_items.py`, más una categoría "general" de
  vocabulario de alta frecuencia (ver cita más abajo). Las tarjetas
  nuevas se presentan primero como flashcard clásica (término +
  definición + ejemplo, "la sabía" / "no la sabía"); a partir del segundo
  repaso pasan a producción activa (hueco para escribir, transformación
  de frases, etc.).
- **Bloque 2 (Refuerzo):** se puebla solo, a partir de los errores reales
  que Claude detecta en tus sesiones de Reading/Writing/Speaking
  (`practice_sessions.errors`): frases con el error para detectar y
  corregir tú mismo, sin pista.

### Cita: New General Service List (NGSL)

El vocabulario general de alta frecuencia (categoría `general`) usa las
500 palabras más frecuentes de la **New General Service List (NGSL)**:

> Browne, C., Culligan, B., & Phillips, J. *The New General Service
> List*. https://www.newgeneralservicelist.com/
> Licencia: [Creative Commons Attribution-ShareAlike 4.0 International
> (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/)

La lista de palabras (solo los headwords, sin definiciones de terceros)
vive en `backend/app/data/ngsl_words.py`; las definiciones y frases de
ejemplo que se guardan en `learning_items` las genera Claude
específicamente para este proyecto, no proceden de la NGSL.

## Variables de entorno (`backend/.env`)

Ver `backend/.env.example` para la lista completa y su descripción. Nunca
subas `backend/.env` a git, ya está en `.gitignore`.

## Resumen de arranque

```bash
# 1. Vector DB (Postgres/pgvector vía Docker)
docker compose up -d vector_db

# 2. Backend
cd backend
venv\Scripts\activate
uvicorn app.main:app --reload --port 8000

# 3. Frontend
cd frontend
npm run dev
```

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest
ruff check app scripts tests
```

Cubren el troceado de documentos del RAG (`chunking.py`), el algoritmo de
repetición espaciada (`spaced_repetition.py`), las bandas de puntuación y
la capa de proveedores de LLM (sin llamadas reales: esquemas válidos en
el modo estricto de Groq, paso al siguiente proveedor ante 429, sin conexión
o 5xx, reintento ante JSON inválido y respuestas cortadas), el servicio de Writing (enunciados, recuento de
palabras, corrección con banda y qué se guarda en la base de datos, con la
IA y el RAG simulados), el de Reading (puntuación local de los ejercicios
cerrados, corrección de los huecos por la IA, que el examen público no
lleve las soluciones y qué se guarda) y el RAG (búsqueda por distancia
coseno, que siga funcionando sin contexto si fallan el modelo o pgvector,
el bloque de contexto del prompt y el registro de búsquedas), sin pgvector
ni modelo de embeddings reales, y el de Speaking (cuándo cierra el
examinador cada tarea, la transcripción guardada turno a turno y su enlace
con la nota final).

GitHub Actions ejecuta en cada push y pull request el lint y los tests
del backend, el lint, el type-check y el build del frontend, y un escaneo
de secretos con [gitleaks](https://github.com/gitleaks/gitleaks) sobre toda
la historia del repositorio.

### Pre-commit

Para pasar las mismas comprobaciones en local antes de cada commit (ruff,
gitleaks y comprobaciones básicas de ficheros), desde la raíz del repo:

```bash
pip install pre-commit
pre-commit install            # se ejecuta solo en cada git commit
pre-commit run --all-files    # o a mano, sobre todo el repo
```

El hook de gitleaks se compila con Go; pre-commit lo descarga solo la
primera vez si no lo tienes instalado.

## Releases

Versionado [semántico](https://semver.org/lang/es/) (`MAYOR.MENOR.PARCHE`):
el parche sube con arreglos, el menor con funciones compatibles y el mayor
con cambios que rompen algo. Mientras la versión empiece por `0.`, el
proyecto está en desarrollo inicial. Los cambios de cada versión están en
[`CHANGELOG.md`](CHANGELOG.md).

La imagen del backend se publica en GitHub Container Registry:

```bash
docker pull ghcr.io/ru-farelo/simulador_ise2-backend:0.1.0
```

Para publicar una versión nueva:

1. En una PR, sube la versión en `backend/pyproject.toml`,
   `backend/app/__init__.py` y `frontend/package.json` (un test falla si no
   coinciden), y mueve lo de `[Unreleased]` del CHANGELOG a una sección
   `[X.Y.Z]` con fecha.
2. Fusiona la PR y etiqueta el commit de `main`:

   ```bash
   git switch main && git pull --ff-only
   git tag -a vX.Y.Z -m "vX.Y.Z"
   git push origin vX.Y.Z
   ```

3. El workflow `Release` comprueba que la etiqueta, las tres versiones y el
   CHANGELOG coinciden y que el commit está en `main`, pasa el CI completo,
   publica la imagen (`X.Y.Z`, `X.Y` y `latest`) y crea la release con la
   sección del CHANGELOG.

## Limitaciones y próximos pasos

- El clasificador de errores basado en ERRANT (FCE / W&I+LOCNESS) todavía
  no está implementado; los errores recurrentes los detecta el modelo.
- La ingesta de PDFs no hace OCR: los escaneados sin texto seleccionable
  se omiten.
- Los exámenes de Reading se generan con el modelo en cada sesión: la
  calidad y la dificultad B2 dependen del prompt y no están validadas
  contra papers oficiales.
- Los tests automatizados cubren la lógica pura y el cliente de Claude,
  pero todavía no los endpoints de extremo a extremo.
- No hay autenticación: está pensado para ejecutarse en local y para un
  único usuario.

## Licencia

MIT. Ver [LICENSE](LICENSE).
