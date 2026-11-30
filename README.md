# TraceRAG: Observable Production RAG System

TraceRAG is a production-grade, observable Retrieval-Augmented Generation (RAG) microservice built with FastAPI, Qdrant vector database, FastEmbed, OpenTelemetry distributed tracing, Prometheus metrics, and structured JSON logging.

---

## 1. Architecture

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

## 2. Configuration (Environment Variables)

All configuration is provided via environment variables with strict zero hardcoding:

| Variable | Default | Purpose |
|---|---|---|
| `OTEL_SERVICE_NAME` | `tracerag-api` | Service name reported to Jaeger / OpenTelemetry |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `""` | e.g. `http://jaeger:4317` for gRPC trace export |
| `GIT_SHA` | `dev` | Git revision reported by `/version` and UI |
| `LOG_LEVEL` | `INFO` | Python log level |
| `CHUNK_SIZE` | `500` | Target characters per chunk during ingestion |
| `CHUNK_OVERLAP` | `50` | Character overlap between consecutive chunks |
| `TOP_K` | `3` | Number of nearest neighbors retrieved |
| `EMBED_MODEL` | `BAAI/bge-small-en-v1.5` | FastEmbed dense embedding model |
| `EMBED_CACHE` | `None` (`/models` in container) | Directory where model weights are cached |
| `QDRANT_URL` | `:memory:` | `:memory:` for tests, `http://qdrant:6333` in Compose/K8s |
| `COLLECTION` | `docs` | Qdrant vector collection name |
| `LLM_MODE` | `stub` | Generation mode: `stub` (deterministic) or `ollama` |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama daemon endpoint |
| `OLLAMA_MODEL` | `llama3.2:1b` | Ollama model tag |
| `MAX_UPLOAD_BYTES` | `1000000` | Maximum upload document size (1MB) |

---

## 3. Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Web UI for uploading documents and asking questions |
| `GET` | `/health` | Liveness probe returning `200 {"status": "ok"}` |
| `GET` | `/ready` | Readiness probe verifying model loading and Qdrant connectivity |
| `GET` | `/version` | System version, Git SHA, and active hyperparameter configuration |
| `GET` | `/metrics` | Prometheus metrics exposition format |
| `POST` | `/upload` | Multipart file upload (`.txt`/`.md`) for chunking and ingestion |
| `POST` | `/ask` | Semantic vector search and LLM context synthesis |
| `DELETE` | `/documents` | Clears all stored vectors and resets the collection |

Every traced response includes an `X-Trace-Id` HTTP header.

---

## 4. Running with Docker Compose

Start the entire integration stack (API, Qdrant, Jaeger, Prometheus, Grafana):

```bash
docker compose up --build
```

Access services:
* **Web UI / API**: [http://localhost:8000](http://localhost:8000)
* **Jaeger Tracing**: [http://localhost:16686](http://localhost:16686)
* **Prometheus**: [http://localhost:9090](http://localhost:9090)
* **Grafana**: [http://localhost:3000](http://localhost:3000) (admin / admin)
* **Qdrant**: [http://localhost:6333](http://localhost:6333)

---

## 5. Running Automated Tests

Run unit and integration tests across chunking, RAG pipeline, and API endpoints:

```bash
cd services/api
pytest
```
