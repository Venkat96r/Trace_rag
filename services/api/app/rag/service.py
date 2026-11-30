import uuid

from fastembed import TextEmbedding
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from ..observability import CHUNKS_STORED, DOCS_INGESTED, LLM_TOKENS, stage
from . import config
from .chunking import chunk_text
from .llm import build_llm


class RagService:
    def __init__(self, chunk_size=None, chunk_overlap=None, top_k=None):
        self.chunk_size = chunk_size or config.CHUNK_SIZE
        self.chunk_overlap = config.CHUNK_OVERLAP if chunk_overlap is None else chunk_overlap
        self.top_k = top_k or config.TOP_K

        self.embedder = TextEmbedding(model_name=config.EMBED_MODEL, cache_dir=config.EMBED_CACHE)
        self.dim = len(next(iter(self.embedder.embed(["dimension probe"]))))
        self.client = (
            QdrantClient(":memory:")
            if config.QDRANT_URL == ":memory:"
            else QdrantClient(url=config.QDRANT_URL)
        )
        self.llm = build_llm()
        self._ensure_collection()

    def _ensure_collection(self):
        if not self.client.collection_exists(config.COLLECTION):
            self.client.create_collection(
                collection_name=config.COLLECTION,
                vectors_config=VectorParams(size=self.dim, distance=Distance.COSINE),
            )

    def healthy(self) -> bool:
        try:
            return self.client.collection_exists(config.COLLECTION)
        except Exception:
            return False

    def reset(self):
        self.client.delete_collection(config.COLLECTION)
        self._ensure_collection()

    def ingest(self, text: str, doc_id: str = "doc") -> int:
        chunks = chunk_text(text, self.chunk_size, self.chunk_overlap)
        attrs = {
            "rag.doc_id": doc_id,
            "rag.num_chunks": len(chunks),
            "rag.chunk_size": self.chunk_size,
        }
        with stage("ingest", attrs):
            with stage("embed_chunks"):
                vectors = [v.tolist() for v in self.embedder.embed(chunks)]
            points = [
                PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc_id}:{i}")),
                    vector=vec,
                    payload={"chunk_id": f"{doc_id}:{i}", "text": chunk},
                )
                for i, (chunk, vec) in enumerate(zip(chunks, vectors))
            ]
            with stage("store"):
                self.client.upsert(collection_name=config.COLLECTION, points=points)
        DOCS_INGESTED.inc()
        CHUNKS_STORED.inc(len(chunks))
        return len(chunks)

    def ask(self, question: str) -> dict:
        with stage("ask", {"rag.question_length": len(question)}):
            with stage("embed_query"):
                qvec = next(iter(self.embedder.embed([question]))).tolist()

            with stage("retrieve") as span:
                hits = self.client.query_points(
                    collection_name=config.COLLECTION, query=qvec, limit=self.top_k
                ).points
                chunks = [
                    {"id": h.payload["chunk_id"], "text": h.payload["text"], "score": float(h.score)}
                    for h in hits
                ]
                span.set_attribute("rag.top_k", self.top_k)
                span.set_attribute("rag.num_results", len(chunks))

            with stage("generate") as span:
                answer, tokens = self.llm.generate(question, [c["text"] for c in chunks])
                span.set_attribute("llm.mode", config.LLM_MODE)
                span.set_attribute("llm.tokens", tokens)

        LLM_TOKENS.labels(mode=config.LLM_MODE).inc(tokens)
        return {"answer": answer, "chunks": chunks, "tokens": tokens}
