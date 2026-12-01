# TraceRAG: Observable Production RAG System

TraceRAG is a production-grade, observable Retrieval-Augmented Generation (RAG) microservice built with FastAPI, Qdrant vector database, FastEmbed, OpenTelemetry distributed tracing, Prometheus metrics, structured JSON logging, and a full automated DevOps pipeline (Jenkins, HashiCorp Vault, Ansible Roles, Kubernetes with HPA, and ELK Stack).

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
                           |
                    Filebeat -> Logstash -> Elasticsearch -> Kibana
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

## 4. Running Locally with Docker Compose

Start the local stack (API, Qdrant, Jaeger, Prometheus, Grafana):

```bash
docker compose up --build
```

---

## 5. Automated DevOps Framework (Phase 2)

### HashiCorp Vault (Credential Management)
Start Vault and store Docker Hub credentials securely:
```powershell
$env:DOCKERHUB_USERNAME = "venkat96r"
$env:DOCKERHUB_TOKEN = "<your-dockerhub-token>"
.\vault\init-vault.ps1
```

### Ansible Roles & Kubernetes Deployment (Minikube + HPA + ELK)
Modular Ansible roles in `ansible/roles/`:
- `vault_secrets`: Retrieves Docker Hub credentials from Vault API (`no_log: true`)
- `docker_build_push`: Builds `venkat96r/tracerag-api:<GIT_SHA>` and pushes to Docker Hub
- `k8s_deploy`: Applies `k8s/` manifests (Namespace, ConfigMap, Qdrant, Jaeger, TraceRAG API with `maxUnavailable: 0`, HPA `autoscaling/v2`, Prometheus, Grafana, and ELK Stack) and waits for zero-downtime rollout

Run deployment manually:
```powershell
.\scripts\run-ansible.ps1
```

### Jenkins CI/CD Pipeline (`Jenkinsfile`)
Triggered automatically on Git pushes (`githubPush()` + `pollSCM`), running:
1. `pytest` unit & API integration tests
2. HashiCorp Vault credential retrieval + Docker Hub build/push (`GIT_SHA`)
3. Ansible zero-downtime Kubernetes deployment
4. Live `/health`, `/ready`, and `/version` smoke verification

### Accessing Kubernetes UIs
```powershell
.\scripts\port-forward.ps1
```
- **TraceRAG UI / API**: http://localhost:8000
- **Kibana (ELK Logs)**: http://localhost:5601
- **Jaeger Tracing**: http://localhost:16686
- **Prometheus**: http://localhost:9090
- **Grafana**: http://localhost:3000

### Testing Horizontal Pod Autoscaler (HPA)
```powershell
.\scripts\load-test-hpa.ps1
```

---

## 6. Running Automated Tests

```bash
cd services/api
pytest
```
