"""Tests de speaking_service con la IA y el RAG simulados.

Nunca se llama a la API de Anthropic ni a pgvector: `structured_completion` y
`retrieve` se sustituyen por dobles, y las transcripciones y sesiones se guardan
en una SQLite en memoria para comprobar qué queda registrado.
"""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models import db_models
from app.models.speaking import (
    ConversationTurn,
    SpeakingCorrectionRequest,
    SpeakingPart,
    SpeakingTurnRequest,
)
from app.services import speaking_service
from app.services.anthropic_client import AIServiceError

# --- dobles y constructores -----------------------------------------------------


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


def turn(role, text):
    return ConversationTurn(role=role, text=text)


def history(candidate_turns, candidate_first=False):
    """Historial alterno con `candidate_turns` turnos del candidato."""
    turns = []
    for i in range(candidate_turns):
        if not candidate_first or i > 0:
            turns.append(turn("examiner", f"Question {i}?"))
        turns.append(turn("candidate", f"Answer {i}."))
    return turns


def turn_request(turns=None, context=None, conversation_id="conv-1"):
    return SpeakingTurnRequest(history=turns or [], context=context or {}, conversation_id=conversation_id)


def examiner_reply(**overrides):
    result = {"examiner_text": "That's interesting. Why do you think so?", "task_complete": False}
    result.update(overrides)
    return result


def correction(**overrides):
    """Respuesta válida de la IA para submit_speaking_correction."""
    result = {
        "score": 75,
        "summary": "Fluent and engaged performance.",
        "structure_comment": "Clear structure in the topic talk.",
        "grammar_comment": "Mostly accurate.",
        "fluency_comment": "Natural pace.",
        "interaction_comment": "Asked good probing questions.",
        "errors": [
            {
                "category": "Modal perfects",
                "excerpt": "I must went",
                "correction": "I must have gone",
                "explanation": "Modal perfect = modal + have + past participle.",
            }
        ],
    }
    result.update(overrides)
    return result


def correction_request(parts=None, duration_seconds=1200):
    if parts is None:
        parts = [
            SpeakingPart(
                task_name="topic",
                transcript=[turn("candidate", "My topic is remote work."), turn("examiner", "Why?")],
                conversation_id="conv-topic",
            ),
            SpeakingPart(
                task_name="conversation",
                transcript=[turn("examiner", "Do you travel?"), turn("candidate", "Yes, a lot.")],
                conversation_id="conv-conv",
            ),
        ]
    return SpeakingCorrectionRequest(parts=parts, duration_seconds=duration_seconds)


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
    monkeypatch.setattr(speaking_service, "retrieve", lambda query, top_k=3: [])


def saved_sessions(db):
    return db.execute(select(db_models.PracticeSession)).scalars().all()


def stored_turns(db, conversation_id=None):
    stmt = select(db_models.SpeakingTranscriptTurn).order_by(db_models.SpeakingTranscriptTurn.turn_index)
    if conversation_id is not None:
        stmt = stmt.where(db_models.SpeakingTranscriptTurn.conversation_id == conversation_id)
    return db.execute(stmt).scalars().all()


# --- helpers --------------------------------------------------------------------


def test_pick_conversation_topic_returns_a_known_topic():
    assert speaking_service.pick_conversation_topic() in speaking_service.CONVERSATION_TOPICS


def test_format_history_empty():
    assert speaking_service._format_history([]) == "(the conversation has not started yet)"


def test_format_history_labels_each_turn():
    turns = [turn("examiner", "Hi!"), turn("candidate", "Hello.")]

    assert speaking_service._format_history(turns) == "EXAMINER: Hi!\nCANDIDATE: Hello."


# --- get_examiner_turn ----------------------------------------------------------


@pytest.mark.parametrize(
    ("task_name", "candidate_turns", "candidate_first", "counted", "must_close"),
    [
        # En "topic" el monólogo inicial del candidato no cuenta como respuesta.
        ("topic", 0, True, 0, False),
        ("topic", 3, True, 2, False),
        ("topic", 4, True, 3, True),
        ("conversation", 3, False, 3, False),
        ("conversation", 4, False, 4, True),
        # Pasarse del límite también cierra.
        ("collaborative", 5, False, 5, True),
    ],
    ids=["topic-start", "topic-2", "topic-limit", "conversation-3", "conversation-limit", "collaborative-over"],
)
def test_examiner_turn_stop_instruction_follows_followup_count(
    monkeypatch, db, task_name, candidate_turns, candidate_first, counted, must_close
):
    fake = FakeAI(result=examiner_reply())
    monkeypatch.setattr(speaking_service, "structured_completion", fake)
    context = {"topic": "travel"} if task_name == "conversation" else {}

    speaking_service.get_examiner_turn(
        db, task_name, turn_request(history(candidate_turns, candidate_first), context=context)
    )

    content = fake.calls[0]["user_content"]
    assert f"answered {counted}" in content
    assert ("You MUST set task_complete=true" in content) is must_close
    assert ("Continue with task_complete=false" in content) is not must_close


def test_examiner_turn_conversation_puts_topic_in_system_prompt(monkeypatch, db):
    fake = FakeAI(result=examiner_reply())
    monkeypatch.setattr(speaking_service, "structured_completion", fake)

    speaking_service.get_examiner_turn(db, "conversation", turn_request(context={"topic": "health"}))

    assert "on the topic of 'health'" in fake.calls[0]["system"]
    assert fake.calls[0]["tool_name"] == "submit_turn"
    assert "(the conversation has not started yet)" in fake.calls[0]["user_content"]


@pytest.mark.parametrize(("notes", "expected_in_prompt"), [("Pros and cons of AI", True), (None, False)])
def test_examiner_turn_topic_includes_prep_notes_only_when_given(monkeypatch, db, notes, expected_in_prompt):
    fake = FakeAI(result=examiner_reply())
    monkeypatch.setattr(speaking_service, "structured_completion", fake)
    context = {"notes": notes} if notes else {}

    speaking_service.get_examiner_turn(db, "topic", turn_request(history(1, candidate_first=True), context=context))

    assert ("Candidate's prep notes" in fake.calls[0]["user_content"]) is expected_in_prompt


def test_examiner_turn_persists_history_plus_reply_in_order(monkeypatch, db):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result=examiner_reply()))
    turns = [turn("candidate", "My talk."), turn("examiner", "Tell me more."), turn("candidate", "Sure.")]

    response = speaking_service.get_examiner_turn(db, "topic", turn_request(turns))

    rows = stored_turns(db, "conv-1")
    assert [(r.turn_index, r.speaker, r.text) for r in rows] == [
        (0, "candidate", "My talk."),
        (1, "examiner", "Tell me more."),
        (2, "candidate", "Sure."),
        (3, "examiner", response.examiner_text),
    ]
    assert {r.task_name for r in rows} == {"topic"}
    assert all(r.session_id is None for r in rows)


def test_examiner_turn_persistence_is_idempotent_per_conversation(monkeypatch, db):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result=examiner_reply()))
    speaking_service.get_examiner_turn(db, "collaborative", turn_request(conversation_id="other"))
    first = history(1)

    speaking_service.get_examiner_turn(db, "collaborative", turn_request(first))
    second = first + [turn("examiner", "x")] + history(1)  # 5 turnos

    speaking_service.get_examiner_turn(db, "collaborative", turn_request(second))

    # Cada llamada reemplaza lo guardado: 5 turnos + respuesta, sin duplicar los 2 primeros.
    assert [r.turn_index for r in stored_turns(db, "conv-1")] == [0, 1, 2, 3, 4, 5]
    assert len(stored_turns(db, "other")) == 1


def test_examiner_turn_ai_failure_propagates_and_persists_nothing(monkeypatch, db):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(error=AIServiceError("boom")))

    with pytest.raises(AIServiceError):
        speaking_service.get_examiner_turn(db, "topic", turn_request(history(1, candidate_first=True)))

    assert stored_turns(db) == []


def test_examiner_turn_malformed_ai_result_raises_ai_service_error(monkeypatch, db):
    # Falta task_complete. El router convierte AIServiceError en 502.
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result={"examiner_text": "Hi"}))

    with pytest.raises(AIServiceError, match="formato inválido"):
        speaking_service.get_examiner_turn(db, "topic", turn_request())

    assert stored_turns(db) == []


@pytest.mark.parametrize("context", [{}, {"topic": ""}, {"notes": "x"}], ids=["empty", "blank-topic", "no-topic"])
def test_examiner_turn_conversation_without_topic_raises_value_error(monkeypatch, db, context):
    # El router traduce ValueError a 422: es un error del cliente, no de la IA.
    fake = FakeAI(result=examiner_reply())
    monkeypatch.setattr(speaking_service, "structured_completion", fake)

    with pytest.raises(ValueError, match="topic"):
        speaking_service.get_examiner_turn(db, "conversation", turn_request(context=context))

    assert fake.calls == []
    assert stored_turns(db) == []


def test_examiner_turn_conversation_topic_with_braces_is_inserted_verbatim(monkeypatch, db):
    # Antes se hacía .format(**context); ahora solo se inserta el tema.
    fake = FakeAI(result=examiner_reply())
    monkeypatch.setattr(speaking_service, "structured_completion", fake)

    speaking_service.get_examiner_turn(db, "conversation", turn_request(context={"topic": "{weird} topic"}))

    assert "on the topic of '{weird} topic'" in fake.calls[0]["system"]


# --- correct_session ------------------------------------------------------------


def test_correct_session_maps_ai_result(monkeypatch, db, no_rag):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result=correction(score=75)))

    result = speaking_service.correct_session(db, correction_request())

    assert (result.score, result.band) == (75, "Merit")
    assert result.summary == "Fluent and engaged performance."
    assert result.interaction_comment == "Asked good probing questions."
    assert result.errors[0].correction == "I must have gone"


def test_correct_session_saves_practice_session(monkeypatch, db, no_rag):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result=correction()))

    result = speaking_service.correct_session(db, correction_request())

    [row] = saved_sessions(db)
    assert row.id == result.session_id
    assert (row.skill, row.sub_type) == ("speaking", "topic,conversation")
    assert (row.score, row.band, row.duration_seconds) == (75, "Merit", 1200)


def test_correct_session_prompt_names_parts_and_skips_empty_transcripts(monkeypatch, db, no_rag):
    fake = FakeAI(result=correction())
    monkeypatch.setattr(speaking_service, "structured_completion", fake)
    parts = [
        SpeakingPart(task_name="topic", transcript=[turn("candidate", "My talk.")]),
        SpeakingPart(task_name="listening", transcript=[]),
    ]

    speaking_service.correct_session(db, correction_request(parts))

    content = fake.calls[0]["user_content"]
    assert fake.calls[0]["tool_name"] == "submit_speaking_correction"
    assert content.startswith("Parts included in this session: Topic discussion, Independent Listening.")
    assert "=== Topic discussion ===\nCANDIDATE: My talk." in content
    assert "=== Independent Listening ===" not in content
    assert "Relevant excerpts" not in content


def test_correct_session_links_persisted_transcripts_to_session(monkeypatch, db, no_rag):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result=correction()))
    speaking_service._persist_transcript(db, "conv-topic", "topic", history(1, candidate_first=True))
    speaking_service._persist_transcript(db, "conv-conv", "conversation", history(2))
    speaking_service._persist_transcript(db, "abandoned", "collaborative", history(1))

    result = speaking_service.correct_session(db, correction_request())

    assert {r.session_id for r in stored_turns(db, "conv-topic")} == {result.session_id}
    assert {r.session_id for r in stored_turns(db, "conv-conv")} == {result.session_id}
    assert {r.session_id for r in stored_turns(db, "abandoned")} == {None}


def test_correct_session_with_rag_results_logs_and_adds_context(monkeypatch, db):
    chunks = [{"source": "speaking.pdf", "chunk_index": 0, "content": "Use connectors.", "score": 0.7}]
    monkeypatch.setattr(speaking_service, "retrieve", lambda query, top_k=3: chunks)
    fake = FakeAI(result=correction())
    monkeypatch.setattr(speaking_service, "structured_completion", fake)

    speaking_service.correct_session(db, correction_request())

    assert "- [speaking.pdf] Use connectors." in fake.calls[0]["user_content"]
    [log] = db.execute(select(db_models.RagRetrievalLog)).scalars().all()
    assert log.used_in == "speaking_grading"
    assert log.query_text == "Speaking Topic discussion Conversation task B2 fluency grammar interaction"


def test_correct_session_without_rag_results_logs_nothing(monkeypatch, db, no_rag):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result=correction()))

    speaking_service.correct_session(db, correction_request())

    assert db.execute(select(db_models.RagRetrievalLog)).scalars().all() == []


def test_correct_session_ai_failure_saves_nothing_and_links_nothing(monkeypatch, db, no_rag):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(error=AIServiceError("boom")))
    speaking_service._persist_transcript(db, "conv-topic", "topic", history(1, candidate_first=True))

    with pytest.raises(AIServiceError):
        speaking_service.correct_session(db, correction_request())

    assert saved_sessions(db) == []
    assert {r.session_id for r in stored_turns(db)} == {None}


@pytest.mark.parametrize(
    "bad_result",
    [
        # Falta "score".
        {k: v for k, v in correction().items() if k != "score"},
        # Falta un comentario.
        {k: v for k, v in correction().items() if k != "fluency_comment"},
        # Error sin "explanation": antes la sesión ya estaba guardada cuando fallaba.
        correction(errors=[{"category": "Grammar", "excerpt": "x", "correction": "y"}]),
    ],
    ids=["missing-score", "missing-comment", "error-without-explanation"],
)
def test_correct_session_malformed_ai_result_raises_and_saves_nothing(monkeypatch, db, no_rag, bad_result):
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result=bad_result))
    speaking_service._persist_transcript(db, "conv-topic", "topic", history(1, candidate_first=True))

    with pytest.raises(AIServiceError, match="formato inválido"):
        speaking_service.correct_session(db, correction_request())

    assert saved_sessions(db) == []
    assert {r.session_id for r in stored_turns(db)} == {None}


def test_correct_session_empty_session_is_still_graded_and_saved(monkeypatch, db, no_rag):
    # Documenta el comportamiento actual: sin partes también se llama a la IA y
    # se guarda una nota. Pendiente de decidir si debe rechazarse.
    fake = FakeAI(result=correction())
    monkeypatch.setattr(speaking_service, "structured_completion", fake)

    speaking_service.correct_session(db, correction_request(parts=[]))

    assert len(fake.calls) == 1
    assert saved_sessions(db)[0].sub_type == ""


def test_correct_session_out_of_range_score_is_stored_as_is(monkeypatch, db, no_rag):
    # Documenta el comportamiento actual: el esquema pide 0-100, pero no se
    # valida al recibirlo. Un 105 se guarda tal cual, con banda Distinction.
    monkeypatch.setattr(speaking_service, "structured_completion", FakeAI(result=correction(score=105)))

    result = speaking_service.correct_session(db, correction_request())

    assert result.band == "Distinction"
    assert saved_sessions(db)[0].score == 105
