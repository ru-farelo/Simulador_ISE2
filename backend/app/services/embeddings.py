from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from app.core.config import get_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

settings = get_settings()


@lru_cache
def get_embedding_model() -> SentenceTransformer:
    # Import diferido: sentence-transformers arrastra torch y tarda segundos en
    # cargar. Así solo se paga cuando de verdad se calculan embeddings, y los
    # módulos que dependen de este se pueden importar sin él (p. ej. en el CI).
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(settings.embedding_model)


def embed_texts(texts: list[str]) -> list[list[float]]:
    model = get_embedding_model()
    return model.encode(texts, normalize_embeddings=True).tolist()


def embed_query(query: str) -> list[float]:
    return embed_texts([query])[0]
