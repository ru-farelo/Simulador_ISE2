"""Tests de scripts/fetch_public_corpus.py sin red: la descarga se sustituye."""

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import fetch_public_corpus as fpc  # noqa: E402

CONTENT = b"%PDF- contenido de prueba"


def make_source(content: bytes = CONTENT) -> fpc.Source:
    return fpc.Source(
        filename="doc.pdf",
        url="https://example.invalid/doc.pdf",
        sha256=hashlib.sha256(content).hexdigest(),
        size=len(content),
        license="CC BY-NC-SA 4.0",
        attribution="Prueba",
    )


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        return None

    def iter_bytes(self):
        yield self.body


@pytest.fixture
def serve(monkeypatch):
    """Hace que httpx.stream devuelva `body` y cuenta las descargas."""
    calls = []

    def install(body: bytes):
        def fake_stream(method, url, **kwargs):
            calls.append(url)
            return FakeResponse(body)

        monkeypatch.setattr(fpc.httpx, "stream", fake_stream)
        return calls

    return install


def test_downloads_and_verifies_a_missing_file(tmp_path, serve):
    calls = serve(CONTENT)

    report = fpc.fetch_all(tmp_path, [make_source()])

    assert (tmp_path / "doc.pdf").read_bytes() == CONTENT
    assert calls == ["https://example.invalid/doc.pdf"]
    assert report[0].startswith("DESCARGADO")


def test_skips_a_file_that_is_already_up_to_date(tmp_path, serve):
    (tmp_path / "doc.pdf").write_bytes(CONTENT)
    calls = serve(b"no deberia descargarse")

    report = fpc.fetch_all(tmp_path, [make_source()])

    assert calls == []
    assert report[0].startswith("OK (ya estaba)")


def test_changed_source_is_rejected_and_leaves_no_file(tmp_path, serve):
    serve(b"%PDF- otra version del libro")

    with pytest.raises(ValueError, match="SHA-256 no coincide"):
        fpc.fetch_all(tmp_path, [make_source()])

    assert list(tmp_path.iterdir()) == []


def test_corrupt_local_copy_is_downloaded_again(tmp_path, serve):
    (tmp_path / "doc.pdf").write_bytes(b"%PDF- truncado")
    calls = serve(CONTENT)

    fpc.fetch_all(tmp_path, [make_source()])

    assert calls == ["https://example.invalid/doc.pdf"]
    assert (tmp_path / "doc.pdf").read_bytes() == CONTENT


def test_every_declared_source_has_license_and_attribution():
    for source in fpc.SOURCES:
        assert source.license and source.attribution
        assert len(source.sha256) == 64
        assert source.url.startswith("https://")
