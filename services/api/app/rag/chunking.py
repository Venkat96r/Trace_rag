"""Text chunking utilities for RAG ingestion."""


def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Splits input text into boundary-aware chunks of at most chunk_size characters."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    step = max(1, chunk_size - chunk_overlap)
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        if end < len(text):
            # Prefer breaking on paragraph, newline, sentence, or space in the second half of the window
            window = text[start:end]
            half = len(window) // 2
            split_at = -1
            for sep in ("\n\n", "\n", ". ", " "):
                idx = window.rfind(sep, half)
                if idx != -1:
                    split_at = idx + (1 if sep == ". " else 0)
                    break
            if split_at > 0:
                end = start + split_at

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        next_start = max(start + 1, end - chunk_overlap)
        start = min(next_start, start + step) if end == start + chunk_size else next_start

    return chunks
