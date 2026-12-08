"""Tests de `redact_url`: la URL de la base de datos nunca sale con la contraseña."""

from pathlib import Path

import pytest

from app.core.config import redact_url

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def test_password_is_hidden_and_the_rest_is_kept():
    url = "postgresql+psycopg2://ise2:s3cr3t-pass@db.example.com:5432/ise2_vectors?sslmode=require"

    redacted = redact_url(url)

    assert "s3cr3t-pass" not in redacted
    assert redacted == "postgresql+psycopg2://ise2:***@db.example.com:5432/ise2_vectors?sslmode=require"


def test_url_encoded_password_is_hidden():
    # Una contraseña con caracteres especiales va codificada en la URL (%40 = @).
    redacted = redact_url("postgresql://user:p%40ss%2Fword@host/db")

    assert "p%40ss" not in redacted
    assert "p@ss" not in redacted
    assert redacted == "postgresql://user:***@host/db"


def test_url_without_password_is_unchanged():
    assert redact_url("sqlite:///./app/data/app.db") == "sqlite:///./app/data/app.db"


@pytest.mark.parametrize("bad", ["", "not a url", "user:secret@host"])
def test_unparseable_url_returns_nothing_of_it(bad):
    redacted = redact_url(bad)

    assert redacted == "<URL de base de datos no válida>"
    assert "secret" not in redacted


def test_no_script_prints_the_raw_vector_db_url():
    # Guarda de regresión: ningún script vuelve a interpolar la URL sin enmascarar.
    offenders = [p.name for p in SCRIPTS.glob("*.py") if "{settings.vector_db_url}" in p.read_text(encoding="utf-8")]

    assert offenders == []
