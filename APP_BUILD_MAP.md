# TraceRAG: Full Application Build Map

Build the whole application first, run it with Docker Compose, and only then move to Kubernetes, Helm and the CI/CD pipeline. The app is designed so every later stage plugs in **without changing application code**: only environment variables and manifests change.

This map **supersedes** parts of `RAG_BUILD_GUIDE.md` (see section 2). The chunking and LLM code from that guide stay as they are.

---

## 1. Integration rules (the contract)

Follow these and every later tool will plug in cleanly.

| # | Rule | Why it matters later |
|---|---|---|
| 1 | **All configuration comes from environment variables.** No hostnames, ports or keys in code. | Helm sets them, Compose sets them, CI overrides them. |
| 2 | **The API is stateless.** All state lives in Qdrant. | Pods can restart or scale freely, and HPA works. |
| 3 | **Three probe endpoints:** `/health` (alive), `/ready` (model loaded and Qdrant reachable), `/version` (Git SHA). | Kubernetes liveness and readiness probes, and the "refresh shows the new version" demo. |
| 4 | **Tracing uses OpenTelemetry with OTLP/gRPC and the standard env var `OTEL_EXPORTER_OTLP_ENDPOINT`.** | Jaeger, Tempo or the OTel Collector are a one-line endpoint swap. |
| 5 | **Fixed span names and attributes** (section 6). | Grafana, Jaeger searches and the CI quality gate depend on them. Never rename casually. |
| 6 | **Prometheus metrics on `/metrics`** with stable names prefixed `tracerag_` (section 7). | ServiceMonitor and Grafana dashboards. |
| 7 | **JSON logs to stdout, each line carrying `trace_id` and `span_id`.** | Loki or ELK later, and jumping from a log line to its trace. |
| 8 | **Every response includes `X-Trace-Id`** (and `/ask` returns `trace_id` in its body). | Paste the ID into Jaeger during the demo. |
| 9 | **Health, readiness and metrics endpoints are not traced.** | Probes every few seconds would flood Jaeger. |
| 10 | **Deterministic stub LLM mode** (`LLM_MODE=stub`). | CI gate and cluster demo never depend on a model or the internet. |
| 11 | **`RagService` takes `chunk_size`, `chunk_overlap`, `top_k` as arguments and has `reset()`.** | The CI gate runs it in-process with different settings. |
| 12 | **Container-friendly:** non-root user, port 8000, model baked into the image, logs on stdout, one uvicorn worker. | Docker, Kubernetes and image size. |
| 13 | **Metric labels use route templates, not raw URLs.** | Prevents label explosion in Prometheus. |

---

## 2. Changes to `RAG_BUILD_GUIDE.md`

| Old | New |
|---|---|
| `app/rag/tracing.py` | **Moved** to `app/tracing.py` (tracing is app-level, not RAG-level) |
| `OTLP_ENDPOINT` env var | Renamed to the standard `OTEL_EXPORTER_OTLP_ENDPOINT` |
| `service.py` uses `tracer.start_as_current_span` directly | Uses the `stage()` helper that creates a span **and** a Prometheus timing (section 9) |
| `app/rag/__init__.py` exports `init_tracing` | Exports only `RagService` |
| `conftest.py` imports `app.rag.tracing` | Imports `app.tracing` |

If you already created `app/rag/tracing.py`, delete it and use the version below.

---

## 3. Architecture

```
                       +--------------------------------------+
 browser / curl  --->  |  FastAPI app (app/main.py)           |
                       |   /  /upload  /ask  /documents       |
                       |   /health /ready /version /metrics   |
                       |        |                             |
                       |        v                             |
                       |  RagService (app/rag/service.py)     |
                       |   chunk -> embed -> store/retrieve   |
                       |        -> LLM (stub | ollama)        |
                       +---+-----------+-----------+----------+
                           |           |           |
                    OTLP gRPC     Prometheus     Qdrant
                    (Jaeger /      scrape        (vector DB)
                    Collector)     /metrics
                           |
                     JSON logs on stdout (trace_id, span_id)
```

---

## 4. Folder layout

```
tracerag/
├─ services/api/
│  ├─ app/
│  │  ├─ __init__.py            # empty, required
│  │  ├─ main.py                # app factory, routes, middleware
│  │  ├─ tracing.py             # OpenTelemetry setup
│  │  ├─ observability.py       # metrics, stage() helper, trace-id helper
│  │  ├─ logging_setup.py       # JSON logs with trace ids
│  │  ├─ static/index.html      # tiny UI
│  │  └─ rag/
│  │     ├─ __init__.py
│  │     ├─ config.py
│  │     ├─ chunking.py
│  │     ├─ llm.py
│  │     └─ service.py
│  ├─ tests/
│  │  ├─ conftest.py
│  │  ├─ test_chunking.py
│  │  ├─ test_rag.py
│  │  └─ test_api.py
│  ├─ data/sample.txt           # 6,000+ characters of distinct facts
│  ├─ Dockerfile
│  ├─ .dockerignore
│  ├─ pytest.ini
│  ├─ requirements.txt
│  └─ requirements-dev.txt
├─ observability/prometheus.yml
├─ docker-compose.yml
└─ README.md
```

---

## 5. Configuration (environment variables)

| Variable | Default | Used for |
|---|---|---|
| `OTEL_SERVICE_NAME` | `tracerag-api` | Service name shown in Jaeger |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | empty (tracing export off) | e.g. `http://jaeger:4317` |
| `GIT_SHA` | `dev` | Shown by `/version`, set at image build |
| `LOG_LEVEL` | `INFO` | |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` / `TOP_K` | `500` / `50` / `3` | Retrieval quality knobs (the gate varies these) |
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | |
| `EMBED_CACHE` | empty | Model cache directory (`/models` in Docker) |
| `QDRANT_URL` | `:memory:` | `http://qdrant:6333` in Compose and the cluster |
| `COLLECTION` | `docs` | |
| `LLM_MODE` | `stub` | `stub` or `ollama` |
| `OLLAMA_URL` / `OLLAMA_MODEL` | `http://localhost:11434` / `llama3.2:1b` | Only for `ollama` mode |
| `MAX_UPLOAD_BYTES` | `1000000` | Upload size limit |

**`app/rag/config.py`** (replace the old version):

```python
import os

SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "tracerag-api")
GIT_SHA = os.getenv("GIT_SHA", "dev")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
TOP_K = int(os.getenv("TOP_K", "3"))

EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
EMBED_CACHE = os.getenv("EMBED_CACHE") or None

QDRANT_URL = os.getenv("QDRANT_URL", ":memory:")
COLLECTION = os.getenv("COLLECTION", "docs")

LLM_MODE = os.getenv("LLM_MODE", "stub")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")

OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", "1000000"))
```

---

## 6. Tracing specification

**Resource attributes** (set once): `service.name`, `service.version` (= `GIT_SHA`).

**Spans**

| Span | Parent | Attributes |
|---|---|---|
| `POST /ask` (auto, from FastAPI instrumentation) | none (root) | HTTP method, route, status |
| `rag.ask` | the HTTP span | `rag.question_length` |
| `rag.embed_query` | `rag.ask` | none |
| `rag.retrieve` | `rag.ask` | `rag.top_k`, `rag.num_results` |
| `rag.generate` | `rag.ask` | `llm.mode`, `llm.tokens` |
| `POST /upload` (auto) | none | |
| `rag.ingest` | the HTTP span | `rag.doc_id`, `rag.num_chunks`, `rag.chunk_size` |
| `rag.embed_chunks` | `rag.ingest` | none |
| `rag.store` | `rag.ingest` | none |

Exceptions raised inside a span are recorded on it automatically, and the span is marked as an error.

**`app/tracing.py`**

```python
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

from .rag import config

_initialized = False
_provider = None


def init_tracing(extra_exporter=None):
    """Idempotent. extra_exporter is used by tests and the CI gate."""
    global _initialized, _provider
    if _initialized:
        return
    resource = Resource.create(
        {"service.name": config.SERVICE_NAME, "service.version": config.GIT_SHA}
    )
    provider = TracerProvider(resource=resource)
    if config.OTLP_ENDPOINT:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=config.OTLP_ENDPOINT, insecure=True))
        )
    if extra_exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(extra_exporter))
    trace.set_tracer_provider(provider)
    _provider, _initialized = provider, True


def instrument_app(app):
    FastAPIInstrumentor.instrument_app(app, excluded_urls="/health,/ready,/metrics")


def shutdown_tracing():
    """Flush pending spans on shutdown so the last requests are not lost."""
    if _provider is not None:
        _provider.shutdown()
```

---

## 7. Metrics specification

| Metric | Type | Labels |
|---|---|---|
| `tracerag_http_requests_total` | Counter | `method`, `path`, `status` |
| `tracerag_http_request_duration_seconds` | Histogram | `method`, `path` |
| `tracerag_stage_duration_seconds` | Histogram | `stage` (`embed_query`, `retrieve`, `generate`, `ingest`, ...) |
| `tracerag_llm_tokens_total` | Counter | `mode` |
| `tracerag_documents_ingested_total` | Counter | none |
| `tracerag_chunks_stored_total` | Counter | none |
| `tracerag_ask_errors_total` | Counter | none |

Useful Grafana queries for later:
- Request rate: `sum(rate(tracerag_http_requests_total[1m])) by (path)`
- p95 per stage: `histogram_quantile(0.95, sum(rate(tracerag_stage_duration_seconds_bucket[5m])) by (le, stage))`
- Tokens per minute: `rate(tracerag_llm_tokens_total[1m])`
- Error rate: `rate(tracerag_ask_errors_total[5m])`

---

## 8. Logging

**`app/logging_setup.py`**

```python
import json
import logging
import sys

from opentelemetry import trace

from .rag import config


class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        ctx = trace.get_current_span().get_span_context()
        if ctx.is_valid:
            data["trace_id"] = format(ctx.trace_id, "032x")
            data["span_id"] = format(ctx.span_id, "016x")
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data)


def setup_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(config.LOG_LEVEL)
```

---

## 9. Observability helpers

**`app/observability.py`**

```python
import time
from contextlib import contextmanager

from opentelemetry import trace
from prometheus_client import Counter, Histogram

tracer = trace.get_tracer("tracerag")

HTTP_REQUESTS = Counter("tracerag_http_requests_total", "HTTP requests", ["method", "path", "status"])
HTTP_LATENCY = Histogram("tracerag_http_request_duration_seconds", "HTTP request latency", ["method", "path"])
STAGE_SECONDS = Histogram("tracerag_stage_duration_seconds", "RAG stage latency", ["stage"])
LLM_TOKENS = Counter("tracerag_llm_tokens_total", "Estimated LLM tokens", ["mode"])
DOCS_INGESTED = Counter("tracerag_documents_ingested_total", "Documents ingested")
CHUNKS_STORED = Counter("tracerag_chunks_stored_total", "Chunks stored")
ASK_ERRORS = Counter("tracerag_ask_errors_total", "Failed /ask calls")


def current_trace_id():
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


@contextmanager
def stage(name, attrs=None):
    """One span (rag.<name>) plus one Prometheus timing, from a single place."""
    with tracer.start_as_current_span(f"rag.{name}") as span:
        for key, value in (attrs or {}).items():
            span.set_attribute(key, value)
        start = time.perf_counter()
        try:
            yield span
        finally:
            STAGE_SECONDS.labels(stage=name).observe(time.perf_counter() - start)
```

---

## 10. The RAG service (updated)

**`app/rag/__init__.py`**

```python
from .service import RagService

__all__ = ["RagService"]
```

**`app/rag/service.py`**

```python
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
```

---

## 11. API specification

| Method and path | Request | Success response | Errors |
|---|---|---|---|
| `GET /` | none | HTML page (upload, ask, shows Git SHA) | none |
| `GET /health` | none | `200 {"status":"ok"}` | none |
| `GET /ready` | none | `200 {"status":"ready"}` | `503` if the model or Qdrant is not ready |
| `GET /version` | none | `200 {"git_sha","service","llm_mode","embed_model","top_k","chunk_size"}` | none |
| `GET /metrics` | none | Prometheus text | none |
| `POST /upload` | multipart `file` (UTF-8 `.txt`/`.md`), optional form field `doc_id` | `200 {"doc_id","chunks","trace_id"}` | `400` empty or not UTF-8, `413` too large |
| `POST /ask` | JSON `{"question": "..."}` (1 to 1000 characters) | `200 {"answer","chunks":[{"id","text","score"}],"tokens","trace_id"}` | `422` invalid body, `500` failure |
| `DELETE /documents` | none | `204` (clears the vector collection) | none |

Every traced response carries the header `X-Trace-Id`.

---

## 12. The API app

**`app/main.py`**

```python
import logging
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from .logging_setup import setup_logging
from .observability import ASK_ERRORS, HTTP_LATENCY, HTTP_REQUESTS, current_trace_id
from .rag import RagService, config
from .tracing import init_tracing, instrument_app, shutdown_tracing

log = logging.getLogger("tracerag.api")
STATIC = Path(__file__).parent / "static"


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def create_app(rag=None) -> FastAPI:
    """rag can be injected in tests (any object with ingest/ask/reset/healthy)."""
    setup_logging()
    init_tracing()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if rag is None:
            app.state.rag = RagService()
        log.info("rag service ready")
        yield
        shutdown_tracing()

    app = FastAPI(title="TraceRAG", version=config.GIT_SHA, lifespan=lifespan)
    if rag is not None:
        app.state.rag = rag

    # Register this BEFORE instrument_app() so the OpenTelemetry middleware is outermost.
    @app.middleware("http")
    async def observe(request: Request, call_next):
        trace_id = current_trace_id()
        start = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        HTTP_REQUESTS.labels(request.method, path, str(response.status_code)).inc()
        HTTP_LATENCY.labels(request.method, path).observe(time.perf_counter() - start)
        if trace_id:
            response.headers["X-Trace-Id"] = trace_id
        return response

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (STATIC / "index.html").read_text()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready(request: Request):
        svc = getattr(request.app.state, "rag", None)
        if svc is None or not svc.healthy():
            return JSONResponse({"status": "not ready"}, status_code=503)
        return {"status": "ready"}

    @app.get("/version")
    def version():
        return {
            "git_sha": config.GIT_SHA,
            "service": config.SERVICE_NAME,
            "llm_mode": config.LLM_MODE,
            "embed_model": config.EMBED_MODEL,
            "top_k": config.TOP_K,
            "chunk_size": config.CHUNK_SIZE,
        }

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/upload")
    async def upload(
        request: Request,
        file: UploadFile = File(...),
        doc_id: str | None = Form(None),
    ):
        raw = await file.read()
        if len(raw) > config.MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="file too large")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="file must be UTF-8 text")
        if not text.strip():
            raise HTTPException(status_code=400, detail="file is empty")
        name = doc_id or re.sub(r"[^a-zA-Z0-9_-]", "_", Path(file.filename or "doc").stem)
        chunks = request.app.state.rag.ingest(text, doc_id=name)
        log.info("ingested %s (%d chunks)", name, chunks)
        return {"doc_id": name, "chunks": chunks, "trace_id": current_trace_id()}

    @app.post("/ask")
    def ask(body: AskRequest, request: Request):
        try:
            out = request.app.state.rag.ask(body.question)
        except Exception:
            ASK_ERRORS.inc()
            log.exception("ask failed")
            raise HTTPException(status_code=500, detail="failed to answer")
        out["trace_id"] = current_trace_id()
        return out

    @app.delete("/documents", status_code=204)
    def clear_documents(request: Request):
        request.app.state.rag.reset()

    instrument_app(app)
    return app


app = create_app()
```

Add an empty `app/__init__.py`.

**`app/static/index.html`**

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>TraceRAG</title>
  <style>
    body { font-family: sans-serif; max-width: 720px; margin: 2rem auto; padding: 0 1rem; }
    pre { background: #f4f4f4; padding: .75rem; overflow: auto; }
  </style>
</head>
<body>
  <h1>TraceRAG</h1>
  <p id="ver">loading version...</p>
  <h2>1. Upload a text document</h2>
  <input type="file" id="file"> <button onclick="upload()">Upload</button>
  <h2>2. Ask a question</h2>
  <input id="q" size="60"> <button onclick="ask()">Ask</button>
  <pre id="out"></pre>
  <script>
    async function init() {
      const v = await (await fetch('/version')).json();
      document.getElementById('ver').textContent = 'version ' + v.git_sha + ' | LLM: ' + v.llm_mode;
    }
    async function upload() {
      const f = document.getElementById('file').files[0];
      if (!f) return;
      const fd = new FormData();
      fd.append('file', f);
      show(await (await fetch('/upload', { method: 'POST', body: fd })).json());
    }
    async function ask() {
      const r = await fetch('/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: document.getElementById('q').value })
      });
      show(await r.json());
    }
    function show(o) { document.getElementById('out').textContent = JSON.stringify(o, null, 2); }
    init();
  </script>
</body>
</html>
```

---

## 13. Requirements, tests, Docker, Compose

**`requirements.txt`** (runtime; pin versions after the first successful install with `pip freeze`)

```
fastapi
uvicorn[standard]
python-multipart
httpx
qdrant-client
fastembed
opentelemetry-api
opentelemetry-sdk
opentelemetry-exporter-otlp-proto-grpc
opentelemetry-instrumentation-fastapi
prometheus-client
```

**`requirements-dev.txt`**

```
-r requirements.txt
pytest
```

**`pytest.ini`**

```ini
[pytest]
pythonpath = .
```

**`tests/conftest.py`**

```python
import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.tracing import init_tracing

_exporter = InMemorySpanExporter()
init_tracing(extra_exporter=_exporter)


@pytest.fixture
def spans():
    _exporter.clear()
    return _exporter
```

`tests/test_chunking.py` and `tests/test_rag.py` stay as in `RAG_BUILD_GUIDE.md`.

**`tests/test_api.py`** (uses a fake RAG, so it needs no model)

```python
from fastapi.testclient import TestClient

from app.main import create_app


class FakeRag:
    def healthy(self):
        return True

    def ingest(self, text, doc_id="doc"):
        return 2

    def ask(self, question):
        return {"answer": "fake", "chunks": [{"id": "d:0", "text": "t", "score": 0.9}], "tokens": 5}

    def reset(self):
        pass


def make_client():
    return TestClient(create_app(rag=FakeRag()))


def test_health_ready_version():
    c = make_client()
    assert c.get("/health").json() == {"status": "ok"}
    assert c.get("/ready").status_code == 200
    assert "git_sha" in c.get("/version").json()


def test_ask_validates_body():
    assert make_client().post("/ask", json={"question": ""}).status_code == 422


def test_ask_returns_answer_and_trace_id():
    r = make_client().post("/ask", json={"question": "hello"})
    assert r.status_code == 200
    assert r.json()["answer"] == "fake"
    assert r.headers.get("x-trace-id")
    assert r.json()["trace_id"] == r.headers["x-trace-id"]


def test_upload_ok_and_empty():
    c = make_client()
    ok = c.post("/upload", files={"file": ("a.txt", b"some text", "text/plain")})
    assert ok.status_code == 200 and ok.json()["chunks"] == 2
    empty = c.post("/upload", files={"file": ("b.txt", b"   ", "text/plain")})
    assert empty.status_code == 400


def test_metrics_exposed():
    c = make_client()
    c.get("/version")
    body = c.get("/metrics").text
    assert "tracerag_http_requests_total" in body
```

If `test_ask_returns_answer_and_trace_id` fails, check that the `observe` middleware is registered **before** `instrument_app(app)` in `create_app`.

**`Dockerfile`**

```dockerfile
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 EMBED_CACHE=/models
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Bake the embedding model into the image so pods never download it at start-up
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/models')"

COPY app ./app
RUN useradd -r -u 10001 appuser && chown -R appuser /models /srv
USER appuser

ARG GIT_SHA=dev
ENV GIT_SHA=$GIT_SHA
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**`.dockerignore`**

```
.venv
__pycache__
.pytest_cache
.cache
tests
data
```

**`observability/prometheus.yml`**

```yaml
global:
  scrape_interval: 5s
scrape_configs:
  - job_name: tracerag-api
    static_configs:
      - targets: ["api:8000"]
```

**`docker-compose.yml`** (repo root). This is the integration test bed, and it also works as a fallback demo.

```yaml
services:
  qdrant:
    image: qdrant/qdrant
    ports: ["6333:6333"]

  jaeger:
    image: jaegertracing/all-in-one:1.57   # use a 1.x tag; check Docker Hub for the current one
    environment:
      - COLLECTOR_OTLP_ENABLED=true
    ports: ["16686:16686", "4317:4317"]

  api:
    build:
      context: ./services/api
      args:
        GIT_SHA: local
    environment:
      - QDRANT_URL=http://qdrant:6333
      - OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4317
      - LLM_MODE=stub
      - GIT_SHA=local
    ports: ["8000:8000"]
    depends_on: [qdrant, jaeger]

  prometheus:
    image: prom/prometheus
    volumes:
      - ./observability/prometheus.yml:/etc/prometheus/prometheus.yml
    ports: ["9090:9090"]

  grafana:
    image: grafana/grafana
    ports: ["3000:3000"]
```

In Grafana (`localhost:3000`, user and password `admin`), add a Prometheus data source with URL `http://prometheus:9090`.

---

## 14. Build order, owners and commits

Target: **the full app running in Compose by the end of 1 Dec**, so 2 Dec can go to orchestration. Use feature branches and PRs for each row, with the other person reviewing.

| # | Commit message | Owner | Notes |
|---|---|---|---|
| 1 | `chore: scaffold api package, requirements, gitignore, placeholder RagService` | V | Push this first, within the hour. The placeholder `RagService` returns canned data so the teammate can import it. |
| 2 | `feat(rag): add config and text chunking with tests` | V | |
| 3 | `feat(rag): add stub and ollama LLM backends` | V | |
| 4 | `feat(obs): add metrics, JSON logging and tracing setup` | V | `observability.py`, `logging_setup.py`, `tracing.py` |
| 5 | `feat(rag): implement RagService with traced stages` | V | Replaces the placeholder |
| 6 | `test(rag): add retrieval and span tests` | V | |
| 7 | `feat(api): app factory with health, ready, version, metrics` | Teammate | Starts as soon as commit 1 is merged |
| 8 | `feat(api): add upload, ask and clear-documents routes` | Teammate | |
| 9 | `test(api): add API tests with a fake RAG` | Teammate | |
| 10 | `feat(ui): add minimal index page` | Teammate | |
| 11 | `build: add Dockerfile and dockerignore` | Teammate | Verify `docker build` and `docker run -p 8000:8000` |
| 12 | `infra: add docker-compose with qdrant, jaeger, prometheus, grafana` | V | |
| 13 | `docs: add run instructions and env var table` | Both | |

The teammate's routes (7-9) only depend on the **interface** (`ingest`, `ask`, `reset`, `healthy`), so both of you can work at the same time from commit 1.

---

## 15. End-to-end verification (do this before touching Kubernetes)

```bash
docker compose up --build

curl localhost:8000/health
curl localhost:8000/ready
curl localhost:8000/version
curl -F "file=@services/api/data/sample.txt" localhost:8000/upload
curl -s -X POST localhost:8000/ask -H 'Content-Type: application/json' \
     -d '{"question":"What is this document about?"}'
```

Then check each integration:

| Check | How | Expected |
|---|---|---|
| Tracing | Copy `trace_id` from the `/ask` response, open `http://localhost:16686/trace/<trace_id>` | A trace with the HTTP span, `rag.ask`, and the three child spans |
| Service name | Jaeger search page, service dropdown | `tracerag-api` |
| Metrics | `curl localhost:8000/metrics \| grep tracerag_` | All metric names from section 7 |
| Prometheus | `localhost:9090`, query `tracerag_http_requests_total` | Series appear, with target `api:8000` up |
| Grafana | Add the data source, graph `rate(tracerag_http_requests_total[1m])` | A live line |
| Logs | `docker compose logs api` | JSON lines, and the ones inside a request contain `trace_id` |
| Probes not traced | Hit `/health` and look at Jaeger | No `/health` traces |
| Version change | Rebuild with a different `GIT_SHA`, refresh `/` | The page shows the new SHA |

---

## 16. What plugs in later, and what it needs from the app

| Later stage | What it uses from the app | Change needed in app code |
|---|---|---|
| Kubernetes probes | `/health` (liveness), `/ready` (readiness) | None. Set a generous `initialDelaySeconds` because the model loads at start. |
| Helm | Every variable in section 5 becomes a value | None |
| OTel Collector in the cluster | `OTEL_EXPORTER_OTLP_ENDPOINT` points to the Collector instead of Jaeger | None |
| Prometheus Operator | A `ServiceMonitor` scraping port 8000, path `/metrics` | None |
| Grafana dashboard | The queries in section 7 | None |
| Loki or ELK | JSON stdout lines with `trace_id` | None |
| CI quality gate (`eval/`) | `RagService(chunk_size, top_k)`, `reset()`, `LLM_MODE=stub`, span names `rag.embed_query`, `rag.retrieve`, `rag.generate`, attributes `rag.top_k`, `llm.tokens`, and the in-memory exporter hook in `init_tracing` | None |
| HPA | Stateless API with resource requests set | None |
| GitOps image tag | `GIT_SHA` build arg and `/version` | None |

---

## 17. Gotchas

- **Middleware order.** Register the `observe` middleware before calling `instrument_app(app)`, or the trace id will be missing.
- **One uvicorn worker.** Each worker loads its own model copy, and in-memory Qdrant would not be shared. Scale with pods, not workers.
- **`QDRANT_URL=:memory:` loses data on restart.** It is for tests and the CI gate only.
- **Build `RagService` once.** It loads a model, so create it in the lifespan, never per request.
- **`python-multipart` is required** for file uploads, or `/upload` fails at start-up.
- **Use `with TestClient(app)`** if you want the lifespan to run in a test. The API tests pass a fake RAG, so they don't need it.
- **Label cardinality.** Never put a raw URL or a question into a metric label.
- **Sample document.** `data/sample.txt` needs to be 6,000+ characters of distinct facts. If it is too short, bad settings won't visibly hurt retrieval, and the later failing-gate demo won't work.
- **The code has not been run.** Expect small fixes on first install, mostly around `qdrant-client` and `fastembed` versions. Pin them once it works.

---

## 18. Definition of done for the application

- [ ] `pytest` passes (chunking, RAG, API)
- [ ] `docker compose up --build` starts all five services
- [ ] Upload and ask work from `curl` and from the page at `localhost:8000`
- [ ] One `/ask` produces a Jaeger trace with the HTTP span and `rag.ask` plus three child spans
- [ ] `/metrics` shows every metric in section 7, and Prometheus scrapes it
- [ ] JSON logs carry `trace_id`
- [ ] `/version` shows the Git SHA, and it changes after a rebuild
- [ ] All 13 commits merged to `main` through reviewed PRs, with CI green once the workflow exists
