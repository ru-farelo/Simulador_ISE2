"""Tests de reading_service con la IA y el RAG simulados.

Los ejercicios cerrados (emparejar, verdadero/falso, multiselección) se puntúan
en local; los de texto libre los corrige la IA. Aquí `structured_completion` y
`retrieve` se sustituyen por dobles y la base de datos es una SQLite en memoria.

El examen de prueba es pequeño a propósito: 6 ítems por tarea, 18 en total.
"""

import copy

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models import db_models
from app.models.reading_exam import (
    MatchingExerciseInternal,
    MultiSelectExerciseInternal,
    ReadingExamSubmission,
    TrueFalseExerciseInternal,
)
from app.services import reading_service
from app.services.anthropic_client import AIServiceError

EXAM_ID = "generated-test0001"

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


def lab(id_, text=None):
    return {"id": id_, "text": text or f"text {id_}"}


def exam_tasks():
    """Las tres tareas tal como las devolvería la IA (sin id ni source)."""
    return {
        "task1": {
            "title": "City gardens",
            "paragraphs": [lab("1"), lab("2")],
            "exercise_a": {
                "instructions": "Match each paragraph to a title.",
                "items": [lab("1"), lab("2")],
                "options": [lab("A", "Roots"), lab("B", "Growth"), lab("C", "Distractor")],
                "allow_repeat_options": False,
                "correct": {"1": "A", "2": "B"},
            },
            "exercise_b": {
                "instructions": "Find a word that means...",
                "items": [lab("b1", "very big")],
                "accepted_answers": {"b1": ["huge"]},
            },
            "exercise_c": {
                "instructions": "True or false?",
                "statements": [lab("s1"), lab("s2")],
                "correct": {"s1": True, "s2": False},
            },
            "exercise_d": {
                "instructions": "Complete the sentences.",
                "items": [lab("d1", "Gardens need ___.")],
                "accepted_answers": {"d1": ["water", "rain"]},
            },
        },
        "task2": {
            "title": "Remote work",
            "texts": [lab("A"), lab("B")],
            "exercise_a": {
                "instructions": "Which text...?",
                "items": [lab("q1")],
                "options": [lab("A"), lab("B")],
                "allow_repeat_options": True,
                "correct": {"q1": "A"},
            },
            "exercise_b": {
                "instructions": "Choose the 2 true statements.",
                "options": [lab("a"), lab("b"), lab("c"), lab("d")],
                "select_count": 2,
                "correct": ["a", "b"],
            },
            "exercise_c": {
                "instructions": "Complete the notes.",
                "items": [lab("c1", "Main benefit: ___")],
                "accepted_answers": {"c1": ["flexibility"]},
            },
        },
        "task3": {
            "title": "Healthy sleep",
            "texts": [lab("A"), lab("B")],
            "exercise_1_5": {
                "instructions": "Which text...?",
                "items": [lab("1"), lab("2")],
                "options": [lab("A"), lab("B")],
                "allow_repeat_options": True,
                "correct": {"1": "A", "2": "B"},
            },
            "exercise_6_10": {
                "instructions": "Choose the 2 true statements.",
                "options": [lab("a"), lab("b"), lab("c"), lab("d")],
                "select_count": 2,
                "correct": ["a", "c"],
            },
        },
    }


def exam_payload():
    return {"id": EXAM_ID, "source": "generated", **exam_tasks()}


def perfect_submission(**overrides):
    """Envío con todos los ejercicios cerrados bien; se puede sobrescribir por tarea."""
    data = {
        "exam_id": EXAM_ID,
        "task1": {
            "exercise_a": {"1": "A", "2": "B"},
            "exercise_b": {"b1": "huge"},
            "exercise_c": {"s1": True, "s2": False},
            "exercise_d": {"d1": "water"},
        },
        "task2": {"exercise_a": {"q1": "A"}, "exercise_b": ["a", "b"], "exercise_c": {"c1": "flexibility"}},
        "task3": {"exercise_1_5": {"1": "A", "2": "B"}, "exercise_6_10": ["a", "c"]},
        "duration_seconds": 1800,
    }
    data.update(overrides)
    return ReadingExamSubmission(**data)


def gapfill_grading(**overrides):
    """Respuesta válida de la IA para submit_gapfill_grading: los 3 huecos bien."""
    result = {
        "item_feedback": [
            {"unique_id": "task1.b:b1", "is_correct": True, "comment": "Exact match."},
            {"unique_id": "task1.d:d1", "is_correct": True, "comment": "Correct."},
            {"unique_id": "task2.c:c1", "is_correct": True, "comment": "Correct."},
        ],
        "errors": [],
        "overall_comment": "Solid reading overall.",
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
def stored_exam(db):
    db.add(db_models.GeneratedReadingExam(id=EXAM_ID, payload=exam_payload()))
    db.commit()


@pytest.fixture
def no_rag(monkeypatch):
    monkeypatch.setattr(reading_service, "retrieve", lambda query, top_k=3: [])


def saved_sessions(db):
    return db.execute(select(db_models.PracticeSession)).scalars().all()


def matching_exercise():
    return MatchingExerciseInternal(**exam_tasks()["task1"]["exercise_a"])


def multi_select_exercise():
    return MultiSelectExerciseInternal(**exam_tasks()["task2"]["exercise_b"])


# --- _grade_matching ------------------------------------------------------------


@pytest.mark.parametrize(
    ("answers", "expected_correct"),
    [
        ({"1": "A", "2": "B"}, 2),
        ({"1": "B", "2": "A"}, 0),
        # Un ítem sin responder cuenta como fallo.
        ({"1": "A"}, 1),
        ({}, 0),
    ],
    ids=["all-right", "all-wrong", "one-unanswered", "blank"],
)
def test_grade_matching_counts_correct_items(answers, expected_correct):
    result = reading_service._grade_matching("T1 A", matching_exercise(), answers)

    assert (result.correct_count, result.total_count) == (expected_correct, 2)


def test_grade_matching_expected_shows_option_text_not_id():
    result = reading_service._grade_matching("T1 A", matching_exercise(), {"1": "C"})

    assert [i.expected for i in result.items] == ["Roots", "Growth"]
    assert [i.correct for i in result.items] == [False, False]


@pytest.mark.xfail(strict=True, reason="Bug: ítem sin solución y sin respuesta cuenta como acierto (None == None)")
def test_grade_matching_item_missing_from_answer_key_is_not_free_point():
    data = exam_tasks()["task1"]["exercise_a"]
    data["correct"] = {"1": "A"}  # la IA olvidó la solución del párrafo 2
    exercise = MatchingExerciseInternal(**data)

    result = reading_service._grade_matching("T1 A", exercise, {"1": "A"})

    assert result.correct_count == 1


# --- _grade_true_false ----------------------------------------------------------


def test_grade_true_false_marks_each_statement():
    exercise = TrueFalseExerciseInternal(**exam_tasks()["task1"]["exercise_c"])

    result = reading_service._grade_true_false("T1 C", exercise, {"s1": True, "s2": True})

    assert result.correct_count == 1
    assert [(i.correct, i.expected) for i in result.items] == [(True, "True"), (False, "False")]


# --- _grade_multi_select --------------------------------------------------------


@pytest.mark.parametrize(
    ("selected", "expected_correct"),
    [
        (["a", "b"], 4),
        # Cada opción puntúa por separado: dejar bien sin marcar también suma.
        ([], 2),
        (["a", "b", "c", "d"], 2),
        # Un id que no existe se ignora.
        (["a", "b", "zz"], 4),
    ],
    ids=["exact", "none-selected", "all-selected", "unknown-id"],
)
def test_grade_multi_select_scores_each_option(selected, expected_correct):
    result = reading_service._grade_multi_select("T2 B", multi_select_exercise(), selected)

    assert (result.correct_count, result.total_count) == (expected_correct, 4)


def test_grade_multi_select_expected_says_select_or_leave():
    result = reading_service._grade_multi_select("T2 B", multi_select_exercise(), [])

    assert [i.expected for i in result.items] == ["select", "select", "leave unselected", "leave unselected"]


# --- generate_exam --------------------------------------------------------------


def test_generate_exam_persists_answer_key_and_returns_public_exam(monkeypatch, db):
    fake = FakeAI(result=exam_tasks())
    monkeypatch.setattr(reading_service, "structured_completion", fake)

    public = reading_service.generate_exam(db)

    assert public.id.startswith("generated-")
    assert len(public.id) == len("generated-") + 8
    assert public.source == "generated"
    assert fake.calls[0]["tool_name"] == "submit_exam"
    [row] = db.execute(select(db_models.GeneratedReadingExam)).scalars().all()
    assert row.id == public.id
    assert row.payload["task1"]["exercise_a"]["correct"] == {"1": "A", "2": "B"}


def test_generate_exam_public_version_hides_answers(monkeypatch, db):
    # Lo que llega al navegador nunca debe llevar las soluciones.
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=exam_tasks()))

    public_json = reading_service.generate_exam(db).model_dump_json()

    assert '"correct"' not in public_json
    assert '"accepted_answers"' not in public_json


def test_generate_exam_malformed_result_saves_nothing(monkeypatch, db):
    bad = exam_tasks()
    del bad["task3"]
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=bad))

    with pytest.raises((ValidationError, AIServiceError)):
        reading_service.generate_exam(db)

    assert db.execute(select(db_models.GeneratedReadingExam)).scalars().all() == []


@pytest.mark.xfail(strict=True, reason="Bug: examen malformado -> ValidationError (500), no AIServiceError (502)")
def test_generate_exam_malformed_result_raises_ai_service_error(monkeypatch, db):
    bad = exam_tasks()
    del bad["task3"]
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=bad))

    with pytest.raises(AIServiceError):
        reading_service.generate_exam(db)


# --- grade_submission -----------------------------------------------------------


def test_grade_submission_unknown_exam_raises_value_error_without_calling_ai(monkeypatch, db, no_rag):
    fake = FakeAI(result=gapfill_grading())
    monkeypatch.setattr(reading_service, "structured_completion", fake)

    with pytest.raises(ValueError, match="Unknown or expired exam id"):
        reading_service.grade_submission(db, perfect_submission(exam_id="generated-nope"))

    assert fake.calls == []


def test_grade_submission_scores_tasks_and_overall(monkeypatch, db, stored_exam, no_rag):
    # La IA marca mal el hueco de la tarea 2: 17 de 18 ítems.
    feedback = gapfill_grading()["item_feedback"]
    feedback[2] = {"unique_id": "task2.c:c1", "is_correct": False, "comment": "Different meaning."}
    fake = FakeAI(result=gapfill_grading(item_feedback=feedback))
    monkeypatch.setattr(reading_service, "structured_completion", fake)

    result = reading_service.grade_submission(db, perfect_submission())

    assert [(t.correct_count, t.total_count) for t in result.tasks] == [(6, 6), (5, 6), (6, 6)]
    assert result.overall_score == 94.4
    assert result.band == "Distinction"
    assert result.summary == "Solid reading overall."
    assert result.tasks[1].exercises[2].items[0].comment == "Different meaning."


def test_grade_submission_saves_practice_session(monkeypatch, db, stored_exam, no_rag):
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=gapfill_grading()))

    result = reading_service.grade_submission(db, perfect_submission())

    [row] = saved_sessions(db)
    assert row.id == result.session_id
    assert (row.skill, row.sub_type) == ("reading", EXAM_ID)
    assert (row.score, row.band, row.duration_seconds) == (100.0, "Distinction", 1800)
    assert len(row.raw_response["tasks"]) == 3


def test_grade_submission_band_from_closed_exercises(monkeypatch, db, stored_exam, no_rag):
    # Todo mal en local y la IA marca los 3 huecos mal: 4 de 18 (los "leave
    # unselected" de las multiselecciones vacías) -> 22.2, "Not yet".
    failed = [dict(f, is_correct=False) for f in gapfill_grading()["item_feedback"]]
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=gapfill_grading(item_feedback=failed)))
    blank = perfect_submission(
        task1={"exercise_a": {}, "exercise_b": {}, "exercise_c": {}, "exercise_d": {}},
        task2={"exercise_a": {}, "exercise_b": [], "exercise_c": {}},
        task3={"exercise_1_5": {}, "exercise_6_10": []},
    )

    result = reading_service.grade_submission(db, blank)

    assert result.overall_score == 22.2
    assert result.band == "Not yet"


def test_grade_submission_prompt_lists_gapfill_items(monkeypatch, db, stored_exam, no_rag):
    fake = FakeAI(result=gapfill_grading())
    monkeypatch.setattr(reading_service, "structured_completion", fake)
    submission = perfect_submission(
        task1={"exercise_a": {}, "exercise_b": {"b1": "enormous"}, "exercise_c": {}, "exercise_d": {}},
    )

    reading_service.grade_submission(db, submission)

    call = fake.calls[0]
    assert call["tool_name"] == "submit_gapfill_grading"
    content = call["user_content"]
    assert "[task1.b:b1] Task 1 – B (vocabulary)" in content
    assert "Reference answer(s): water, rain" in content
    assert "Candidate's answer: enormous" in content
    # El hueco d1 no se respondió.
    assert "Candidate's answer: (left blank)" in content
    assert "Relevant excerpts" not in content


def test_grade_submission_with_rag_results_logs_and_adds_context(monkeypatch, db, stored_exam):
    chunks = [{"source": "notes.pdf", "chunk_index": 0, "content": "Skim first, then scan.", "score": 0.8}]
    monkeypatch.setattr(reading_service, "retrieve", lambda query, top_k=3: chunks)
    fake = FakeAI(result=gapfill_grading())
    monkeypatch.setattr(reading_service, "structured_completion", fake)

    reading_service.grade_submission(db, perfect_submission())

    assert "- [notes.pdf] Skim first, then scan." in fake.calls[0]["user_content"]
    [log] = db.execute(select(db_models.RagRetrievalLog)).scalars().all()
    assert log.used_in == "reading_grading"
    assert log.query_text == "City gardens Remote work Healthy sleep B2 vocabulary grammar"


def test_grade_submission_item_missing_from_ai_feedback_counts_as_wrong(monkeypatch, db, stored_exam, no_rag):
    partial = gapfill_grading()["item_feedback"][:2]  # falta task2.c:c1
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=gapfill_grading(item_feedback=partial)))

    result = reading_service.grade_submission(db, perfect_submission())

    [item] = result.tasks[1].exercises[2].items
    assert (item.correct, item.comment) == (False, "Not graded.")
    assert result.tasks[1].correct_count == 5


def test_grade_submission_maps_ai_errors(monkeypatch, db, stored_exam, no_rag):
    error = {
        "category": "Spelling",
        "excerpt": "flexibilty",
        "correction": "flexibility",
        "explanation": "Missing 'i'.",
    }
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=gapfill_grading(errors=[error])))

    result = reading_service.grade_submission(db, perfect_submission())

    assert result.errors[0].correction == "flexibility"
    assert saved_sessions(db)[0].errors == [error]


def test_grade_submission_ai_failure_propagates_and_saves_nothing(monkeypatch, db, stored_exam, no_rag):
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(error=AIServiceError("boom")))

    with pytest.raises(AIServiceError):
        reading_service.grade_submission(db, perfect_submission())

    assert saved_sessions(db) == []


def _without(result, key):
    return {k: v for k, v in result.items() if k != key}


MALFORMED_GRADINGS = [
    _without(gapfill_grading(), "item_feedback"),
    gapfill_grading(item_feedback=[{"unique_id": "task1.b:b1", "comment": "no verdict"}]),
    gapfill_grading(errors=[{"category": "Grammar", "excerpt": "x", "correction": "y"}]),
]
MALFORMED_IDS = ["missing-item-feedback", "feedback-without-is-correct", "error-without-explanation"]


@pytest.mark.parametrize("bad_result", MALFORMED_GRADINGS, ids=MALFORMED_IDS)
def test_grade_submission_malformed_ai_result_saves_nothing(monkeypatch, db, stored_exam, no_rag, bad_result):
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=copy.deepcopy(bad_result)))

    with pytest.raises((KeyError, ValidationError, AIServiceError)):
        reading_service.grade_submission(db, perfect_submission())

    assert saved_sessions(db) == []


@pytest.mark.xfail(
    strict=True,
    reason="Bug: sale KeyError/ValidationError; ValidationError hereda de ValueError y el router da 404, no 502",
)
@pytest.mark.parametrize("bad_result", MALFORMED_GRADINGS, ids=MALFORMED_IDS)
def test_grade_submission_malformed_ai_result_raises_ai_service_error(
    monkeypatch, db, stored_exam, no_rag, bad_result
):
    monkeypatch.setattr(reading_service, "structured_completion", FakeAI(result=copy.deepcopy(bad_result)))

    with pytest.raises(AIServiceError):
        reading_service.grade_submission(db, perfect_submission())
