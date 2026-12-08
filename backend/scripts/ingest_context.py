"""Ingest every PDF under CONTEXT_DIR (or --dir) into the pgvector store.

Run from backend/:
    venv/Scripts/python.exe scripts/ingest_context.py
    venv/Scripts/python.exe scripts/ingest_context.py --dir ../corpus    # public demo corpus
    venv/Scripts/python.exe scripts/ingest_context.py --dir ../corpus --dry-run

Idempotent: re-running deletes and recreates the chunks for any file whose
content changed (keyed by relative path), so editing a PDF and re-running
just refreshes it rather than duplicating rows.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pypdf import PdfReader  # noqa: E402
from sqlalchemy import delete  # noqa: E402

from app.core.config import get_settings, redact_url  # noqa: E402
from app.core.vector_db import VectorSessionLocal, init_vector_db  # noqa: E402
from app.models.vector_models import ContextChunk  # noqa: E402
from app.services.chunking import chunk_paragraphs  # noqa: E402
from app.services.embeddings import embed_texts  # noqa: E402

MIN_EXTRACTED_CHARS = 50  # below this, treat the PDF as unreadable (e.g. a scanned image)


def extract_text(pdf_path: Path) -> str:
    reader = PdfReader(str(pdf_path))
    pages = [page.extract_text() or "" for page in reader.pages]
    return "\n\n".join(pages)


def ingest_file(pdf_path: Path, context_root: Path, db) -> tuple[str, int]:
    relative = pdf_path.relative_to(context_root).as_posix()
    text = extract_text(pdf_path)

    if len(text.strip()) < MIN_EXTRACTED_CHARS:
        return relative, -1  # signal: skipped, likely a scanned/handwritten PDF

    chunks = chunk_paragraphs(text)
    if not chunks:
        return relative, 0

    embeddings = embed_texts(chunks)

    db.execute(delete(ContextChunk).where(ContextChunk.source == relative))
    for idx, (chunk_text, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
        db.add(ContextChunk(source=relative, chunk_index=idx, content=chunk_text, embedding=embedding))
    db.commit()
    return relative, len(chunks)


def dry_run(context_root: Path) -> None:
    """Extract and chunk without embeddings or database: what would be ingested."""
    total = 0
    for pdf_path in sorted(context_root.rglob("*.pdf")):
        text = extract_text(pdf_path)
        relative = pdf_path.relative_to(context_root).as_posix()
        if len(text.strip()) < MIN_EXTRACTED_CHARS:
            print(f"  SKIP  {relative}")
            continue
        chunks = chunk_paragraphs(text)
        total += len(chunks)
        print(f"  {len(chunks):>5} chunks  {len(text):>9} chars  {relative}")
    print(f"\nDry run: {total} chunk(s) in total. Nothing was written.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", help="folder with the PDFs (default: CONTEXT_DIR)")
    parser.add_argument("--dry-run", action="store_true", help="extract and chunk only")
    args = parser.parse_args()

    settings = get_settings()
    context_root = Path(args.dir or settings.context_dir).resolve()
    if not context_root.is_dir():
        print(f"Folder not found: {context_root}")
        return

    if args.dry_run:
        dry_run(context_root)
        return

    print(f"Initialising vector DB ({redact_url(settings.vector_db_url)})...")
    init_vector_db()

    pdf_files = sorted(context_root.rglob("*.pdf"))
    print(f"Found {len(pdf_files)} PDF(s) under {context_root}\n")

    db = VectorSessionLocal()
    processed, skipped, total_chunks = 0, 0, 0
    try:
        for pdf_path in pdf_files:
            relative, count = ingest_file(pdf_path, context_root, db)
            if count == -1:
                print(f"  SKIP  (no extractable text — likely scanned/handwritten): {relative}")
                skipped += 1
            else:
                print(f"  OK    {count:>3} chunks  {relative}")
                processed += 1
                total_chunks += count
    finally:
        db.close()

    print(f"\nDone. {processed} file(s) ingested, {total_chunks} chunk(s) total, {skipped} file(s) skipped.")


if __name__ == "__main__":
    main()
