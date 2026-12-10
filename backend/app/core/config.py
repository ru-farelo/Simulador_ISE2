from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def redact_url(url: str) -> str:
    """Devuelve la URL de una base de datos con la contraseña oculta, para logs.

    Si la URL no se puede interpretar, no se devuelve nada de ella: podría
    contener la contraseña en un formato que no sabemos separar.
    """
    try:
        return make_url(url).render_as_string(hide_password=True)
    except (ArgumentError, ValueError):
        return "<URL de base de datos no válida>"


class Settings(BaseSettings):
    """Runtime configuration, sourced from environment / .env.

    Never hardcode secrets here — API keys must always come from the
    environment and must never be sent to the frontend.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Cadenas de proveedores de LLM (ver app/services/llm_client.py).
    # "main": correcciones y todo lo que el candidato lee y da por bueno.
    # "light": contenido de práctica de bajo riesgo y mucho volumen.
    llm_chain: str = "anthropic"
    llm_light_chain: str = "ollama"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    # gpt-oss razona antes de responder: esfuerzo (low, medium, high) y tokens
    # extra para ese razonamiento, aparte de los de la respuesta.
    groq_reasoning_effort: str = "low"
    groq_reasoning_budget: int = 2048
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    cors_origins: str = "http://localhost:5173"
    database_path: str = "./app/data/app.db"
    vector_db_url: str = "postgresql+psycopg2://ise2:ise2@localhost:5432/ise2_vectors"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    context_dir: str = "../context"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def database_url(self) -> str:
        path = Path(self.database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path.as_posix()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
