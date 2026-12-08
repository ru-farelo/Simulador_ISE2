from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from app.core.config import get_settings

if TYPE_CHECKING:
    from fastembed import TextEmbedding

settings = get_settings()


def fastembed_model_name(name: str) -> str:
    """FastEmbed identifica los modelos por su repo completo en Hugging Face.

    Acepta también el nombre corto que usaba sentence-transformers
    (`all-MiniLM-L6-v2`), para que los `.env` existentes sigan valiendo.
    """
    return name if "/" in name else f"sentence-transformers/{name}"


@lru_cache
def get_embedding_model() -> TextEmbedding:
    # Import diferido: cargar onnxruntime y el modelo cuesta RAM y segundos. Así
    # solo se paga cuando de verdad se calculan embeddings, y los módulos que
    # dependen de este se pueden importar sin él (p. ej. en el CI).
    from fastembed import TextEmbedding

    return TextEmbedding(fastembed_model_name(settings.embedding_model))


def embed_texts(texts: list[str]) -> list[list[float]]:
    # Para all-MiniLM-L6-v2, FastEmbed ya aplica mean pooling y normaliza
    # (norma 1), igual que sentence-transformers con normalize_embeddings=True.
    model = get_embedding_model()
    return [vector.tolist() for vector in model.embed(texts)]


def embed_query(query: str) -> list[float]:
    return embed_texts([query])[0]
