from app.rag.chunking import chunk_text


def test_chunk_empty_text():
    assert chunk_text("", 500, 50) == []
    assert chunk_text("   \n\t  ", 500, 50) == []


def test_chunk_short_text():
    text = "A quick brown fox jumps over the lazy dog."
    chunks = chunk_text(text, 100, 20)
    assert len(chunks) == 1
    assert chunks[0] == text


def test_chunk_long_text_overlap():
    text = "0123456789" * 20  # 200 characters
    chunks = chunk_text(text, chunk_size=50, chunk_overlap=10)
    assert len(chunks) > 1
    for c in chunks:
        assert len(c) <= 50

    # Verify overlap between adjacent chunks
    # Step is 40 characters
    assert chunks[0][-10:] == chunks[1][:10]


def test_chunk_prefers_word_and_sentence_boundaries():
    text = "First sentence is complete. Second sentence is also complete. Third sentence ends here."
    chunks = chunk_text(text, chunk_size=45, chunk_overlap=10)
    assert len(chunks) >= 2
    for c in chunks:
        assert len(c) <= 45
    assert chunks[0].endswith("complete.")
