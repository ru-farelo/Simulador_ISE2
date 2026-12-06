"""Tests de writing_service con la IA y el RAG simulados.

Nunca se llama a la API de Anthropic ni a pgvector: `structured_completion` y
`retrieve` se sustituyen por dobles, y las sesiones se guardan en una SQLite en
memoria para comprobar qué queda registrado.
"""

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.data.writing_prompts import FIXED_PROMPTS
from app.models import db_models
from app.models.writing import WritingSubmission
from app.services import writing_service
from app.services.anthropic_client import AIServiceError

# --- dobles y fixtures --------------------------------------------------------


class FakeAI:
    """Sustituye a structured_completion: devuelve `result` o lanza `error`, y
    guarda los argumentos de cada llamada para poder inspeccionarlos."""

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


def correction(**overrides):
    """Respuesta válida de la IA para submit_correction; se puede sobrescribir."""
    result = {
        "score": 72,
        "summary": "Clear article with a good structure.",
        "strengths": ["Good paragraphing", "Engaging opening"],
        "errors": [
            {
                "category": "Present Perfect vs Past Simple",
                "excerpt": "I have seen him yesterday",
                "correction": "I saw him yesterday",
                "explanation": "Finished time expressions take the Past Simple.",
            }
        ],
        "model_sentence": {
            "original": "She is very good.",
            "rewritten": "She is outstanding.",
            "explanation": "A stronger adjective replaces 'very good'.",
        },
    }
    result.update(overrides)
    return result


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


@pytest.fixture
def no_rag(monkeypatch):
    monkeypatch.setattr(writing_service, "retrieve", lambda query, top_k=3: [])


@pytest.fixture
def submission():
    return WritingSubmission(
        prompt_id="fixed-admired-figure",
        genre="article",
        title="Someone I admire",
        instructions="Write an article about a person you admire.",
        text="My grandmother is the person I admire most because she never gives up.",
        duration_seconds=600,
    )


def saved_sessions(db):
    return db.execute(select(db_models.PracticeSession)).scalars().all()


# --- get_fixed_prompt -----------------------------------------------------------


def test_fixed_prompt_by_id_returns_that_prompt():
    prompt = writing_service.get_fixed_prompt("fixed-admired-figure")

    assert prompt.id == "fixed-admired-figure"
    assert prompt.genre == "article"
    assert prompt.source == "fixed"


def test_fixed_prompt_unknown_id_raises_value_error():
    with pytest.raises(ValueError, match="Unknown prompt id"):
        writing_service.get_fixed_prompt("does-not-exist")


def test_fixed_prompt_without_id_returns_one_of_the_fixed_prompts():
    prompt = writing_service.get_fixed_prompt()

    assert prompt.id in {p["id"] for p in FIXED_PROMPTS}


# --- generate_prompt ------------------------------------------------------------


def test_generate_prompt_builds_prompt_from_tool_result(monkeypatch):
    fake = FakeAI(result={"genre": "review", "title": "A film I loved", "instructions": "Write a review."})
    monkeypatch.setattr(writing_service, "structured_completion", fake)

    prompt = writing_service.generate_prompt()

    assert prompt.source == "generated"
    assert prompt.id.startswith("generated-")
    assert len(prompt.id) == len("generated-") + 8
    assert (prompt.genre, prompt.title) == ("review", "A film I loved")
    assert fake.calls[0]["tool_name"] == "submit_prompt"


@pytest.mark.xfail(
    strict=True,
    raises=ValidationError,
    reason="Bug conocido: un género fuera de la lista no se convierte en AIServiceError (el router da 500, no 502).",
)
def test_generate_prompt_with_invalid_genre_raises_ai_service_error(monkeypatch):
    fake = FakeAI(result={"genre": "poem", "title": "Rain", "instructions": "Write a poem."})
    monkeypatch.setattr(writing_service, "structured_completion", fake)

    with pytest.raises(AIServiceError):
        writing_service.generate_prompt()


# --- _word_count ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("one two three", 3),
        ("  one   two\n\nthree\tfour  ", 4),
        ("", 0),
        ("   \n\t ", 0),
        # La puntuación suelta cuenta como palabra: así funciona hoy.
        ("Hello — world", 3),
    ],
)
def test_word_count(text, expected):
    assert writing_service._word_count(text) == expected


# --- correct_submission ---------------------------------------------------------


def test_correct_submission_maps_ai_result(monkeypatch, db, no_rag, submission):
    monkeypatch.setattr(writing_service, "structured_completion", FakeAI(result=correction(score=72)))

    result = writing_service.correct_submission(db, submission)

    assert result.band == "Merit"
    assert result.word_count == 13
    assert result.summary == "Clear article with a good structure."
    assert result.strengths == ["Good paragraphing", "Engaging opening"]
    assert result.errors[0].correction == "I saw him yesterday"
    assert result.model_sentence.rewritten == "She is outstanding."


def test_correct_submission_saves_practice_session(monkeypatch, db, no_rag, submission):
    monkeypatch.setattr(writing_service, "structured_completion", FakeAI(result=correction(score=72)))

    result = writing_service.correct_submission(db, submission)

    [row] = saved_sessions(db)
    assert row.id == result.session_id
    assert row.skill == "writing"
    assert row.sub_type == "article:fixed-admired-figure"
    assert (row.score, row.band, row.duration_seconds) == (72, "Merit", 600)
    assert row.errors[0]["category"] == "Present Perfect vs Past Simple"


def test_correct_submission_prompt_includes_register_word_count_and_text(monkeypatch, db, no_rag, submission):
    fake = FakeAI(result=correction())
    monkeypatch.setattr(writing_service, "structured_completion", fake)

    writing_service.correct_submission(db, submission)

    call = fake.calls[0]
    assert call["tool_name"] == "submit_correction"
    assert writing_service.GENRE_REGISTER_NOTE["article"] in call["user_content"]
    assert "Candidate's word count: 13." in call["user_content"]
    assert submission.text in call["user_content"]


def test_correct_submission_without_rag_results_adds_no_context(monkeypatch, db, no_rag, submission):
    fake = FakeAI(result=correction())
    monkeypatch.setattr(writing_service, "structured_completion", fake)

    writing_service.correct_submission(db, submission)

    assert "Relevant excerpts" not in fake.calls[0]["user_content"]
    assert db.execute(select(db_models.RagRetrievalLog)).scalars().all() == []


def test_correct_submission_with_rag_results_logs_and_adds_context(monkeypatch, db, submission):
    chunks = [{"source": "notes.pdf", "chunk_index": 0, "content": "Use a catchy title for articles.", "score": 0.9}]
    monkeypatch.setattr(writing_service, "retrieve", lambda query, top_k=3: chunks)
    fake = FakeAI(result=correction())
    monkeypatch.setattr(writing_service, "structured_completion", fake)

    writing_service.correct_submission(db, submission)

    assert "[notes.pdf] Use a catchy title for articles." in fake.calls[0]["user_content"]
    [log] = db.execute(select(db_models.RagRetrievalLog)).scalars().all()
    assert log.used_in == "writing_grading"
    assert log.query_text == "Someone I admire article writing"


def test_correct_submission_accepts_clean_text_without_errors(monkeypatch, db, no_rag, submission):
    monkeypatch.setattr(writing_service, "structured_completion", FakeAI(result=correction(score=90, errors=[])))

    result = writing_service.correct_submission(db, submission)

    assert result.errors == []
    assert result.band == "Distinction"


def test_correct_submission_ai_failure_propagates_and_saves_nothing(monkeypatch, db, no_rag, submission):
    monkeypatch.setattr(writing_service, "structured_completion", FakeAI(error=AIServiceError("boom")))

    with pytest.raises(AIServiceError):
        writing_service.correct_submission(db, submission)

    assert saved_sessions(db) == []


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="Bug conocido: la sesión se guarda antes de validar la respuesta de la IA.",
)
def test_correct_submission_malformed_error_item_saves_nothing(monkeypatch, db, no_rag, submission):
    bad_error = {"category": "Grammar", "excerpt": "x", "correction": "y"}  # falta "explanation"
    monkeypatch.setattr(writing_service, "structured_completion", FakeAI(result=correction(errors=[bad_error])))

    # Hoy lanza ValidationError; al arreglarlo debería ser AIServiceError (y
    # entonces hay que cambiar Exception por AIServiceError y quitar el xfail).
    with pytest.raises(Exception):  # noqa: B017
        writing_service.correct_submission(db, submission)

    assert saved_sessions(db) == []  # hoy falla: la sesión ya quedó guardada


def test_correct_submission_out_of_range_score_is_stored_as_is(monkeypatch, db, no_rag, submission):
    # Documenta el comportamiento actual: el esquema pide 0-100, pero no se
    # valida al recibirlo. Un 105 se guarda tal cual, con banda Distinction.
    monkeypatch.setattr(writing_service, "structured_completion", FakeAI(result=correction(score=105)))

    result = writing_service.correct_submission(db, submission)

    assert result.band == "Distinction"
    assert saved_sessions(db)[0].score == 105
