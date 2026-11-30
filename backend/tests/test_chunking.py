from app.services.chunking import chunk_paragraphs


def test_empty_text_returns_no_chunks():
    assert chunk_paragraphs("") == []
    assert chunk_paragraphs("\n\n   \n\n") == []


def test_short_paragraphs_are_merged_up_to_max_chars():
    paras = ["a" * 300, "b" * 300, "c" * 300]
    chunks = chunk_paragraphs("\n\n".join(paras), min_chars=200, max_chars=900)
    # The first two fit together (300 + 2 + 300 <= 900); the third doesn't.
    assert chunks == [paras[0] + "\n\n" + paras[1], paras[2]]


def test_no_chunk_exceeds_max_chars_when_paragraphs_fit():
    paras = [("word " * 40).strip() for _ in range(10)]
    chunks = chunk_paragraphs("\n\n".join(paras), min_chars=50, max_chars=500)
    assert all(len(c) <= 500 for c in chunks)


def test_long_paragraph_is_split_on_sentence_boundaries():
    sentence = "This is a sentence that ends cleanly."
    paragraph = " ".join([sentence] * 40)
    chunks = chunk_paragraphs(paragraph, min_chars=50, max_chars=200)

    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)
    # Every chunk ends at a sentence boundary, never mid-sentence.
    assert all(c.endswith(".") for c in chunks)


def test_trailing_short_chunk_is_merged_into_previous():
    big = "x" * 800
    small = "y" * 50
    chunks = chunk_paragraphs(f"{big}\n\n{small}", min_chars=200, max_chars=900)
    assert chunks == [f"{big}\n\n{small}"]


def test_no_text_is_lost():
    paras = ["Alpha paragraph.", "Beta paragraph here.", "Gamma." * 200]
    text = "\n\n".join(paras)
    joined = " ".join(chunk_paragraphs(text, min_chars=10, max_chars=300))
    for word in ("Alpha", "Beta", "Gamma"):
        assert word in joined
