# TraceRAG: RAG Build Guide (your part)

You build the `app/rag/` package. Your teammate builds the API routes in `app/main.py` and calls your package through a small, fixed interface. This guide takes you from an empty folder to a tested, traced RAG pipeline.

**Today:** Sun 22 Nov. **Target for this guide:** done by 26 Nov (the checkpoint).

---

## 0. Should you commit now?

**Yes: commit early and often, but only small pieces that work.** The doc says last-minute, single-author history loses collaboration marks, so a steady history is part of your marks.

Rules for your commits:

1. **Work on a branch, not `main`:** `git checkout -b feat/venkat-rag`. Open a PR when a piece works, and let your teammate review it.
2. **Commit each working step**, not one giant commit at the end. The suggested commit points are in section 10.
3. **Never commit broken code to `main`.** CI must be green before you merge.
4. **Never commit:** `.venv/`, `.env`, `__pycache__/`, the embedding model cache, Qdrant storage, tokens or API keys.
5. **Check `git config user.name` and `user.email` first**, using the email linked to your GitHub account, so the commits count for you.
6. **If the repo or skeleton doesn't exist yet,** make the first commit just the skeleton (`.gitignore`, `requirements.txt`, empty folders), then start the RAG commits.

---

## 1. What you are building

```
POST /upload (teammate's route)  ->  rag.ingest(text, doc_id)
                                       chunk -> embed -> store in Qdrant

POST /ask    (teammate's route)  ->  rag.ask(question)
                                       embed question -> retrieve top-k -> LLM -> answer
```

Every step creates an OpenTelemetry span, so one question shows up as one trace with child spans.

### The contract with your teammate

He only needs to know this (put it in the PR description and in `app/rag/__init__.py`):

```python
rag = RagService()                       # create once at app startup
n = rag.ingest(text: str, doc_id: str)   # returns number of chunks stored
out = rag.ask(question: str)             # returns a dict:
# {
#   "answer": str,
#   "chunks": [{"id": str, "text": str, "score": float}, ...],
#   "tokens": int
# }
```

Until your code is merged, he can code his routes against a fake object with the same two methods. Agree on this contract first, and nobody blocks anyone.

---

## 2. Folder layout

```
services/api/
├─ app/
│  ├─ main.py              # teammate: routes
│  └─ rag/
│     ├─ __init__.py       # exports RagService
│     ├─ config.py
│     ├─ chunking.py
│     ├─ llm.py
│     ├─ tracing.py
│     └─ service.py
├─ tests/
│  ├─ conftest.py
│  ├─ test_chunking.py
│  └─ test_rag.py
├─ data/sample.txt         # ~2 page document (also used for the golden questions)
├─ pytest.ini
└─ requirements.txt
```

---

## 3. Environment setup

Use Python 3.11. On Windows, use WSL2.

```bash
cd services/api
python3.11 -m venv .venv
source .venv/bin/activate
```

`requirements.txt` (first version, unpinned):

```
fastapi
uvicorn[standard]
httpx
qdrant-client
fastembed
opentelemetry-api
opentelemetry-sdk
opentelemetry-exporter-otlp-proto-grpc
opentelemetry-instrumentation-fastapi
prometheus-client
pytest
```

```bash
pip install -r requirements.txt
pip freeze > requirements.lock.txt   # after it works, pin versions for CI and Docker
```

`qdrant-client` must be a recent version (`query_points` needs 1.10 or later).

`pytest.ini`:

```ini
[pytest]
pythonpath = .
```

`.gitignore` (repo root) should include:

```
.venv/
__pycache__/
.env
.cache/
.pytest_cache/
```

---

## 4. Step 1: config and chunking

**`app/rag/config.py`**: every knob is an environment variable, so Helm can set it later and the CI gate can change it.

```python
import os

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
TOP_K = int(os.getenv("TOP_K", "3"))

EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
EMBED_CACHE = os.getenv("EMBED_CACHE") or None

QDRANT_URL = os.getenv("QDRANT_URL", ":memory:")   # ":memory:" for tests/CI
COLLECTION = os.getenv("COLLECTION", "docs")

LLM_MODE = os.getenv("LLM_MODE", "stub")           # stub | ollama
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")

OTLP_ENDPOINT = os.getenv("OTLP_ENDPOINT", "")     # e.g. http://localhost:4317
```

**`app/rag/chunking.py`**

```python
def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")
    text = " ".join(text.split())
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks
```

**`tests/test_chunking.py`**

```python
import pytest
from app.rag.chunking import chunk_text

def test_chunks_cover_text_and_respect_size():
    text = "word " * 300
    chunks = chunk_text(text, size=100, overlap=10)
    assert all(len(c) <= 100 for c in chunks)
    assert len(chunks) > 1

def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        chunk_text("abc", size=10, overlap=10)

def test_short_text_is_one_chunk():
    assert chunk_text("hello world", size=100, overlap=10) == ["hello world"]
```

Run `pytest`, then **commit:** `feat(rag): add config and text chunking with tests`.

---

## 5. Step 2: LLM backends

**`app/rag/llm.py`**: `stub` is the default (deterministic, used in CI and the cluster). `ollama` is optional.

```python
import httpx
from . import config


def _count(text: str) -> int:
    return len(text.split())          # simple word count used as a token estimate


def build_prompt(question: str, contexts: list[str]) -> str:
    ctx = "\n\n".join(f"[{i + 1}] {c}" for i, c in enumerate(contexts))
    return (
        "Answer using only the context below.\n\n"
        f"Context:\n{ctx}\n\nQuestion: {question}\nAnswer:"
    )


class StubLLM:
    def generate(self, question, contexts):
        prompt = build_prompt(question, contexts)
        first = contexts[0][:120] if contexts else "no context"
        answer = f"[stub] Based on {len(contexts)} passage(s): {first}"
        return answer, _count(prompt) + _count(answer)


class OllamaLLM:
    def generate(self, question, contexts):
        prompt = build_prompt(question, contexts)
        r = httpx.post(
            f"{config.OLLAMA_URL}/api/generate",
            json={"model": config.OLLAMA_MODEL, "prompt": prompt, "stream": False},
            timeout=120,
        )
        r.raise_for_status()
        data = r.json()
        tokens = data.get("prompt_eval_count", 0) + data.get("eval_count", 0)
        return data["response"].strip(), tokens


def build_llm():
    return OllamaLLM() if config.LLM_MODE == "ollama" else StubLLM()
```

**Commit:** `feat(rag): add stub and ollama LLM backends`.

---

## 6. Step 3: tracing setup

**`app/rag/tracing.py`**

```python
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
from . import config

_initialized = False


def init_tracing(extra_exporter=None):
    """Call once at startup. extra_exporter is used by tests and the CI gate."""
    global _initialized
    if _initialized:
        return
    provider = TracerProvider(
        resource=Resource.create({"service.name": "tracerag-api"})
    )
    if config.OTLP_ENDPOINT:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=config.OTLP_ENDPOINT, insecure=True))
        )
    if extra_exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(extra_exporter))
    trace.set_tracer_provider(provider)
    _initialized = True
```

The OpenTelemetry global provider can only be set once, which is why the `_initialized` guard is there.

---

## 7. Step 4: the RAG service

**`app/rag/service.py`**

```python
import uuid
from fastembed import TextEmbedding
from opentelemetry import trace
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from . import config
from .chunking import chunk_text
from .llm import build_llm

tracer = trace.get_tracer("tracerag")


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

    def reset(self):
        """Drop all stored documents (used by tests and the eval gate)."""
        self.client.delete_collection(config.COLLECTION)
        self._ensure_collection()

    def ingest(self, text: str, doc_id: str = "doc") -> int:
        with tracer.start_as_current_span("rag.ingest") as span:
            chunks = chunk_text(text, self.chunk_size, self.chunk_overlap)
            span.set_attribute("rag.doc_id", doc_id)
            span.set_attribute("rag.num_chunks", len(chunks))
            span.set_attribute("rag.chunk_size", self.chunk_size)

            with tracer.start_as_current_span("rag.embed_chunks"):
                vectors = [v.tolist() for v in self.embedder.embed(chunks)]

            points = [
                PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc_id}:{i}")),
                    vector=vec,
                    payload={"chunk_id": f"{doc_id}:{i}", "text": chunk},
                )
                for i, (chunk, vec) in enumerate(zip(chunks, vectors))
            ]
            with tracer.start_as_current_span("rag.store"):
                self.client.upsert(collection_name=config.COLLECTION, points=points)
        return len(chunks)

    def ask(self, question: str) -> dict:
        with tracer.start_as_current_span("rag.ask") as root:
            root.set_attribute("rag.question_length", len(question))

            with tracer.start_as_current_span("rag.embed_query"):
                qvec = next(iter(self.embedder.embed([question]))).tolist()

            with tracer.start_as_current_span("rag.retrieve") as span:
                hits = self.client.query_points(
                    collection_name=config.COLLECTION, query=qvec, limit=self.top_k
                ).points
                chunks = [
                    {"id": h.payload["chunk_id"], "text": h.payload["text"], "score": float(h.score)}
                    for h in hits
                ]
                span.set_attribute("rag.top_k", self.top_k)
                span.set_attribute("rag.num_results", len(chunks))

            with tracer.start_as_current_span("rag.generate") as span:
                answer, tokens = self.llm.generate(question, [c["text"] for c in chunks])
                span.set_attribute("llm.mode", config.LLM_MODE)
                span.set_attribute("llm.tokens", tokens)

        return {"answer": answer, "chunks": chunks, "tokens": tokens}
```

**`app/rag/__init__.py`**

```python
from .service import RagService
from .tracing import init_tracing

__all__ = ["RagService", "init_tracing"]
```

Span names used by the CI gate later: `rag.embed_query`, `rag.retrieve`, `rag.generate`. Don't rename them without telling your teammate.

---

## 8. Step 5: tests (including spans)

**`tests/conftest.py`**

```python
import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from app.rag.tracing import init_tracing

_exporter = InMemorySpanExporter()
init_tracing(extra_exporter=_exporter)


@pytest.fixture
def spans():
    _exporter.clear()
    return _exporter
```

**`tests/test_rag.py`**

```python
import pytest
from app.rag import RagService

DOC = (
    "The Nile is the longest river in Africa and flows north into the Mediterranean Sea. "
    "Photosynthesis is the process by which plants convert sunlight into chemical energy. "
    "The Great Wall of China was built over many centuries to protect northern borders. "
    "Python was created by Guido van Rossum and first released in 1991. "
    "Kubernetes automates deployment, scaling and management of containerized applications. "
    "The speed of light in a vacuum is about 299,792 kilometres per second. "
) * 3


@pytest.fixture(scope="module")
def rag():
    r = RagService(chunk_size=200, chunk_overlap=20, top_k=3)
    r.ingest(DOC, doc_id="test")
    return r


def test_ingest_returns_chunk_count():
    r = RagService(chunk_size=200, chunk_overlap=20, top_k=3)
    assert r.ingest(DOC, doc_id="count") > 1


def test_ask_retrieves_relevant_chunk(rag):
    out = rag.ask("Who created the Python language?")
    assert out["tokens"] > 0
    assert any("Guido van Rossum" in c["text"] for c in out["chunks"])


def test_ask_creates_expected_spans(rag, spans):
    rag.ask("What does Kubernetes automate?")
    names = {s.name for s in spans.get_finished_spans()}
    assert {"rag.ask", "rag.embed_query", "rag.retrieve", "rag.generate"} <= names


def test_retrieve_span_records_top_k(rag, spans):
    rag.ask("How fast is light?")
    retrieve = [s for s in spans.get_finished_spans() if s.name == "rag.retrieve"][0]
    assert retrieve.attributes["rag.top_k"] == 3
```

The first run downloads the embedding model (roughly 100-150 MB), so it will be slow once. Set `EMBED_CACHE=./.cache/fastembed` to keep it inside the project, and it's gitignored.

Run `pytest -v`, then **commit:** `test(rag): add retrieval and tracing tests`.

---

## 9. Step 6: run it for real with Qdrant and Jaeger (optional but recommended)

Terminal 1: Qdrant

```bash
docker run --rm -p 6333:6333 qdrant/qdrant
```

Terminal 2: Jaeger (use a 1.x all-in-one tag; check the current one on Docker Hub)

```bash
docker run --rm -p 16686:16686 -p 4317:4317 jaegertracing/all-in-one:1.57
```

Terminal 3: a quick script, `try_rag.py` (don't commit it unless you want it as a demo helper):

```python
import os
os.environ["QDRANT_URL"] = "http://localhost:6333"
os.environ["OTLP_ENDPOINT"] = "http://localhost:4317"

from app.rag import RagService, init_tracing
init_tracing()
rag = RagService()
print(rag.ingest(open("data/sample.txt").read(), doc_id="sample"))
print(rag.ask("What is this document about?"))
import time; time.sleep(3)   # let the batch exporter flush
```

Run it, open `http://localhost:16686`, select service `tracerag-api`, and click a trace. You should see `rag.ask` with three child spans. **Take a screenshot** for the report.

**Optional Ollama mode:** install Ollama, run `ollama pull llama3.2:1b`, then set `LLM_MODE=ollama`. Keep `stub` as the default, since the CI gate and the cluster depend on it.

---

## 10. Suggested commit and PR sequence

All on `feat/venkat-rag`. Open a PR after the first few and keep merging small PRs rather than one big one.

| # | Commit message | When |
|---|---|---|
| 1 | `chore: add api skeleton, requirements and gitignore` | If the skeleton isn't in the repo yet |
| 2 | `feat(rag): add config and text chunking with tests` | Section 4 passes |
| 3 | `feat(rag): add stub and ollama LLM backends` | Section 5 |
| 4 | `feat(rag): add OpenTelemetry tracing setup` | Section 6 |
| 5 | `feat(rag): add RagService with embed, store, retrieve, generate` | Section 7 |
| 6 | `test(rag): add retrieval and tracing tests` | Section 8 passes |
| 7 | `docs(rag): document service interface and env variables` | A short `app/rag/README.md` |

**PR 1** (commits 1-3) and **PR 2** (commits 4-7) are a good split. In each PR description, say what changed and how to test it, and tag your teammate for review.

---

## 11. Things that will bite you

- **Docker image size.** Use `fastembed` (ONNX), not full `torch`. In the Dockerfile, pre-download the model during the build so pods don't download it at start-up:
  ```dockerfile
  RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"
  ```
- **Pod start time and RAM.** Loading the embedding model takes a few seconds and some memory. Set realistic `resources.requests` and a generous readiness probe `initialDelaySeconds` in the Helm chart.
- **Qdrant `:memory:` mode** loses data on restart. It is for tests and CI only. In the cluster, set `QDRANT_URL` to the Qdrant service and give it a PVC.
- **Don't create `RagService()` on every request.** It loads a model. Create it once at app startup.
- **The `rag.top_k` and `rag.chunk_size` attributes** are there so your later quality gate can show *why* a result changed.
- **For the golden questions** (your teammate writes them), the sample document must be long enough, about 6,000+ characters of distinct facts. If it's too short, a bad `top_k` or tiny chunk size won't visibly hurt retrieval, and the failing-gate demo won't work.
- **Don't tune the answer quality.** The grading is on the pipeline, not the model.

---

## 12. Definition of done (for this part)

- [ ] `pytest` passes locally with no network after the model is cached
- [ ] `RagService.ingest` and `.ask` match the contract in section 1
- [ ] One question produces a trace in Jaeger with `rag.ask` and three child spans
- [ ] All settings come from environment variables
- [ ] Merged to `main` through reviewed PRs, with CI green
- [ ] Your teammate has read the interface section and can call it from his routes

When this is done, the next part is the golden-question gate (`eval/`), which reuses `RagService` and the span names above.
