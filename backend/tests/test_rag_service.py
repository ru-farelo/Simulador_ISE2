"""Tests del RAG (rag_service y embeddings) sin pgvector ni modelo de embeddings.

`embed_query` y `VectorSessionLocal` se sustituyen por dobles: el modelo falso
devuelve un vector fijo y la sesión falsa devuelve filas preparadas y guarda la
consulta SQL para inspeccionarla. El log de búsquedas va a una SQLite en memoria.
"""

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models import db_models
from app.services import embeddings, rag_service

FAKE_VECTOR = [0.1, 0.2, 0.3]

# --- dobles y fixtures --------------------------------------------------------


class FakeVectorSession:
    """Sustituye a la sesión de pgvector: devuelve `rows` o lanza `error`."""

    def __init__(self, rows=None, error=None):
        self.rows = rows or []
        self.error = error
        self.statements = []
        self.closed = False

    def execute(self, stmt):
        self.statements.append(stmt)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(all=lambda: self.rows)

    def close(self):
        self.closed = True


def row(source, chunk_index, content, distance):
    return SimpleNamespace(source=source, chunk_index=chunk_index, content=content, distance=distance)


@pytest.fixture
def fake_embed(monkeypatch):
    calls = []

    def embed(query):
        calls.append(query)
        return FAKE_VECTOR

    monkeypatch.setattr(rag_service, "embed_query", embed)
    return calls


@pytest.fixture
def vector_db(monkeypatch):
    """Instala una sesión falsa; el test puede rellenar `rows` o `error` antes de llamar."""
    session = FakeVectorSession()
    opened = []

    def factory():
        opened.append(session)
        return session

    monkeypatch.setattr(rag_service, "VectorSessionLocal", factory)
    session.opened = opened
    return session


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


# --- retrieve -------------------------------------------------------------------


@pytest.mark.parametrize("query", ["", "   ", "\n\t"], ids=["empty", "spaces", "whitespace"])
def test_retrieve_blank_query_returns_nothing_without_embedding(fake_embed, vector_db, query):
    assert rag_service.retrieve(query) == []
    assert fake_embed == []
    assert vector_db.opened == []


def test_retrieve_maps_rows_to_chunks_with_similarity_score(fake_embed, vector_db):
    vector_db.rows = [
        row("grammar.pdf", 3, "Modal perfects express past deduction.", 0.12345),
        row("vocab.pdf", 0, "Ultimately means in the end.", 0.5),
    ]

    result = rag_service.retrieve("modal perfects", top_k=2)

    assert fake_embed == ["modal perfects"]
    assert result == [
        {
            "source": "grammar.pdf",
            "chunk_index": 3,
            "content": "Modal perfects express past deduction.",
            "score": 0.8765,
        },
        {"source": "vocab.pdf", "chunk_index": 0, "content": "Ultimately means in the end.", "score": 0.5},
    ]
    assert vector_db.closed


def test_retrieve_orders_by_cosine_distance_and_limits_to_top_k(fake_embed, vector_db):
    rag_service.retrieve("cleft sentences", top_k=5)

    # Se compila con el dialecto de Postgres sin conectar: comprueba la forma
    # de la consulta, no sus resultados.
    compiled = vector_db.statements[0].compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert "<=>" in sql  # operador de distancia coseno de pgvector
    assert "ORDER BY distance" in sql
    assert "LIMIT" in sql
    assert 5 in compiled.params.values()


def test_retrieve_embedding_failure_fails_open_without_opening_db(monkeypatch, vector_db):
    def broken_embed(query):
        raise OSError("model not downloaded")

    monkeypatch.setattr(rag_service, "embed_query", broken_embed)

    assert rag_service.retrieve("anything") == []
    assert vector_db.opened == []


def test_retrieve_vector_db_failure_fails_open_and_closes_session(fake_embed, vector_db):
    vector_db.error = ConnectionError("could not connect to server")

    assert rag_service.retrieve("anything") == []
    assert vector_db.closed


def test_retrieve_with_nothing_ingested_returns_empty_list(fake_embed, vector_db):
    assert rag_service.retrieve("anything") == []
    assert vector_db.closed


# --- format_context_block ---------------------------------------------------------


def test_format_context_block_without_chunks_is_empty():
    # Así el prompt no lleva una cabecera sin contenido.
    assert rag_service.format_context_block([]) == ""


def test_format_context_block_lists_chunks_in_order_under_header():
    chunks = [
        {"source": "a.pdf", "content": "First excerpt."},
        {"source": "b.pdf", "content": "Second excerpt."},
    ]

    lines = rag_service.format_context_block(chunks).split("\n")

    assert lines[0].startswith("Relevant excerpts from reference material")
    assert lines[1:] == ["- [a.pdf] First excerpt.", "- [b.pdf] Second excerpt."]


def test_format_context_block_truncates_each_chunk_to_600_chars():
    block = rag_service.format_context_block([{"source": "long.pdf", "content": "x" * 1000}])

    assert block.split("\n")[1] == "- [long.pdf] " + "x" * 600


# --- log_retrieval --------------------------------------------------------------


def test_log_retrieval_persists_query_results_and_origin(db):
    results = [{"source": "a.pdf", "chunk_index": 0, "content": "c", "score": 0.9}]

    rag_service.log_retrieval(db, "gerunds after prepositions", results, used_in="speaking_grading")

    [log] = db.execute(select(db_models.RagRetrievalLog)).scalars().all()
    assert (log.query_text, log.used_in, log.results) == ("gerunds after prepositions", "speaking_grading", results)


# --- embeddings -------------------------------------------------------------------


class FakeVector:
    """Imita el np.ndarray que FastEmbed devuelve por cada texto."""

    def __init__(self, data):
        self.data = data

    def tolist(self):
        return self.data


class FakeModel:
    def __init__(self):
        self.calls = []

    def embed(self, texts):
        self.calls.append(texts)
        # FastEmbed devuelve un generador, no una lista.
        return (FakeVector([float(i)] * 3) for i, _ in enumerate(texts))


@pytest.fixture
def fake_model(monkeypatch):
    model = FakeModel()
    monkeypatch.setattr(embeddings, "get_embedding_model", lambda: model)
    return model


def test_embed_texts_returns_one_plain_list_per_text(fake_model):
    result = embeddings.embed_texts(["one", "two"])

    assert result == [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]
    assert fake_model.calls == [["one", "two"]]


def test_embed_query_returns_the_single_vector(fake_model):
    assert embeddings.embed_query("hello") == [0.0, 0.0, 0.0]
    assert fake_model.calls == [["hello"]]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("all-MiniLM-L6-v2", "sentence-transformers/all-MiniLM-L6-v2"),
        ("sentence-transformers/all-MiniLM-L6-v2", "sentence-transformers/all-MiniLM-L6-v2"),
        ("BAAI/bge-small-en-v1.5", "BAAI/bge-small-en-v1.5"),
    ],
)
def test_fastembed_model_name_accepts_short_and_full_names(name, expected):
    assert embeddings.fastembed_model_name(name) == expected
