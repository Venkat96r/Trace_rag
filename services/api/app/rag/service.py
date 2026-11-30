"""Placeholder RagService returning canned data so routes can be tested and developed."""


class RagService:
    def __init__(self, chunk_size: int | None = None, chunk_overlap: int | None = None, top_k: int | None = None):
        self.chunk_size = chunk_size or 500
        self.chunk_overlap = 50 if chunk_overlap is None else chunk_overlap
        self.top_k = top_k or 3

    def healthy(self) -> bool:
        return True

    def reset(self):
        pass

    def ingest(self, text: str, doc_id: str = "doc") -> int:
        return 1

    def ask(self, question: str) -> dict:
        return {
            "answer": f"Echo: {question}",
            "chunks": [{"id": f"{doc_id}:0", "text": "placeholder chunk", "score": 1.0}] if (doc_id := "doc") else [],
            "tokens": 10,
        }
