import datetime as dt

import pytest

from app.services.spaced_repetition import (
    MIN_EASE_FACTOR,
    next_due_date,
    quality_from_correct,
    sm2_soft_fail,
    sm2_update,
)


def test_quality_from_correct_maps_to_pass_and_fail():
    assert quality_from_correct(True) >= 3
    assert quality_from_correct(False) < 3


def test_standard_interval_progression_1_6_then_multiplied():
    ef, interval, reps = 2.5, 0, 0

    ef, interval, reps = sm2_update(ef, interval, reps, quality=5)
    assert (interval, reps) == (1, 1)

    ef, interval, reps = sm2_update(ef, interval, reps, quality=5)
    assert (interval, reps) == (6, 2)

    # SM-2 multiplies by the ease factor *before* this review updates it.
    prev_interval, prev_ef = interval, ef
    ef, interval, reps = sm2_update(ef, interval, reps, quality=5)
    assert reps == 3
    assert interval == round(prev_interval * prev_ef)


def test_failure_resets_repetitions_and_interval():
    ef, interval, reps = sm2_update(2.5, 30, 5, quality=2)
    assert (interval, reps) == (1, 0)
    assert ef < 2.5


def test_perfect_answer_increases_ease_factor():
    ef, _, _ = sm2_update(2.5, 6, 2, quality=5)
    assert ef == pytest.approx(2.6)


def test_ease_factor_never_drops_below_minimum():
    ef = 1.35
    for _ in range(10):
        ef, _, _ = sm2_update(ef, 1, 0, quality=0)
    assert ef == MIN_EASE_FACTOR


def test_soft_fail_halves_interval_and_keeps_repetitions():
    ef, interval, reps = sm2_soft_fail(2.5, 20, 4)
    assert interval == 10
    assert reps == 4
    assert ef == pytest.approx(2.35)


def test_soft_fail_respects_minimums():
    ef, interval, _ = sm2_soft_fail(MIN_EASE_FACTOR, 1, 2)
    assert interval == 1
    assert ef == MIN_EASE_FACTOR


def test_next_due_date_adds_interval():
    today = dt.date(2026, 1, 30)
    assert next_due_date(6, today) == dt.date(2026, 2, 5)
