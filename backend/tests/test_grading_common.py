import pytest

from app.services.grading_common import band_from_score


@pytest.mark.parametrize(
    ("score", "band"),
    [
        (100, "Distinction"),
        (85, "Distinction"),
        (84.9, "Merit"),
        (70, "Merit"),
        (69.9, "Pass"),
        (50, "Pass"),
        (49.9, "Not yet"),
        (0, "Not yet"),
    ],
)
def test_band_boundaries(score, band):
    assert band_from_score(score) == band
