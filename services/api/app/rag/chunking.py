"""Text chunking utilities for RAG ingestion."""


def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Splits input text into chunks of at most chunk_size characters with chunk_overlap."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    step = max(1, chunk_size - chunk_overlap)
    chunks = []
    start = 0
    while start < len(text):
        chunk = text[start : start + chunk_size].strip()
        if chunk:
            chunks.append(chunk)
        if start + chunk_size >= len(text):
            break
        start += step

    return chunks
