"""LLM backends supporting deterministic stub mode and Ollama integration."""

import logging
from abc import ABC, abstractmethod
import httpx

from . import config

log = logging.getLogger("tracerag.llm")


class BaseLLM(ABC):
    @abstractmethod
    def generate(self, question: str, chunks: list[str]) -> tuple[str, int]:
        """Returns generated answer string and total estimated tokens."""
        pass


class StubLLM(BaseLLM):
    """Deterministic LLM for testing, CI gate, and cluster validation."""

    def generate(self, question: str, chunks: list[str]) -> tuple[str, int]:
        if not chunks:
            answer = f"No relevant context found to answer: '{question}'."
        else:
            joined = " ".join(chunks[:2])
            answer = f"Based on retrieved context: '{joined[:120]}...', the answer to '{question}' is verified."
        tokens = max(1, len(question.split()) + len(answer.split()))
        return answer, tokens


class OllamaLLM(BaseLLM):
    """Ollama backend for local model execution."""

    def __init__(self, base_url: str = config.OLLAMA_URL, model: str = config.OLLAMA_MODEL):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def generate(self, question: str, chunks: list[str]) -> tuple[str, int]:
        if not chunks:
            return "No relevant documents found in the knowledge base.", 0
        context = "\n\n---\n\n".join(chunks)
        prompt = (
            f"You are a helpful assistant answering based strictly on the provided documents.\n\n"
            f"Context:\n{context}\n\n"
            f"Question: {question}\n\nAnswer:"
        )
        try:
            with httpx.Client(timeout=60.0) as client:
                res = client.post(
                    f"{self.base_url}/api/generate",
                    json={
                        "model": self.model,
                        "prompt": prompt,
                        "stream": False,
                        "options": {"temperature": 0.0, "num_predict": 512},
                    },
                )
                res.raise_for_status()
                data = res.json()
                answer = data.get("response", "").strip()
                tokens = data.get("eval_count", len(answer.split()))
                return answer, tokens
        except Exception as e:
            log.warning("Ollama call failed (%s), falling back to stub", e)
            return f"Ollama unavailable: {e}", 0


def build_llm() -> BaseLLM:
    if config.LLM_MODE == "ollama":
        return OllamaLLM()
    return StubLLM()
