"""Descarga el corpus público de la demo en `corpus/` (fuera de git).

La demo pública no usa `context/` (material personal). Usa estas fuentes,
con licencia que permite el uso no comercial con atribución. Cada fichero
se comprueba con su SHA-256: si la fuente cambia, el script falla en vez de
ingerir algo distinto de lo revisado.

Desde backend/:
    venv/Scripts/python.exe scripts/fetch_public_corpus.py
"""

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

CORPUS_DIR = Path(__file__).resolve().parents[2] / "corpus"


@dataclass(frozen=True)
class Source:
    filename: str
    url: str
    sha256: str
    size: int
    license: str
    attribution: str


SOURCES = [
    Source(
        filename="openstax-writing-guide.pdf",
        url="https://assets.openstax.org/oscms-prodcms/media/documents/WritingGuide-WEB.pdf",
        sha256="86ef566965110032b651122c8e466a607157613302a5a283bd1f221727e590ab",
        size=63_546_834,
        license="CC BY-NC-SA 4.0",
        attribution="Writing Guide with Handbook, OpenStax (Rice University). Access for free at openstax.org.",
    ),
]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def is_up_to_date(path: Path, source: Source) -> bool:
    return path.is_file() and path.stat().st_size == source.size and sha256_of(path) == source.sha256


def download(source: Source, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with httpx.stream("GET", source.url, follow_redirects=True, timeout=60.0) as response:
        response.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in response.iter_bytes():
                fh.write(chunk)
    if sha256_of(tmp) != source.sha256:
        tmp.unlink()
        raise ValueError(f"{source.filename}: el SHA-256 no coincide; la fuente ha cambiado y hay que revisarla.")
    tmp.replace(dest)


def fetch_all(corpus_dir: Path = CORPUS_DIR, sources: list[Source] = SOURCES) -> list[str]:
    corpus_dir.mkdir(parents=True, exist_ok=True)
    report = []
    for source in sources:
        dest = corpus_dir / source.filename
        if is_up_to_date(dest, source):
            report.append(f"OK (ya estaba)  {source.filename}")
            continue
        download(source, dest)
        report.append(f"DESCARGADO      {source.filename}  [{source.license}]")
    return report


if __name__ == "__main__":
    try:
        for line in fetch_all():
            print(line)
    except (httpx.HTTPError, ValueError) as exc:
        print(f"ERROR: {exc}")
        sys.exit(1)
