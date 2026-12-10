import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.core.config import get_settings
from app.core.db import init_db
from app.core.vector_db import init_vector_db
from app.routers import dashboard, learning, listening, planner, rag, reading, reinforcement, speaking, writing
from app.services import llm_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    try:
        init_vector_db()
    except Exception as exc:  # noqa: BLE001 — RAG is optional, never block the API on it
        logger.warning("Vector DB unavailable, RAG will be disabled: %s", exc)
    yield


app = FastAPI(title="ISE II Practice API", version=__version__, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(dashboard.router)
app.include_router(reading.router)
app.include_router(writing.router)
app.include_router(speaking.router)
app.include_router(listening.router)
app.include_router(rag.router)
app.include_router(learning.router)
app.include_router(reinforcement.router)
app.include_router(planner.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/about")
def about() -> dict[str, str]:
    """Lo que la interfaz necesita para el aviso de IA: qué modelo corrige."""
    return {"version": __version__, "ai_model": llm_client.describe()}
