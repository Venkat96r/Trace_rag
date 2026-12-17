# TraceRAG: Deep-Dive DevOps & Observability Design Document

This document provides a complete, technical explanation of **every tool used in TraceRAG**, **why it was chosen**, **how it is configured**, and **the real-world engineering trade-offs and fixes** implemented—with primary focus on the **DevOps SDLC Automation** and **Three-Pillar Observability** architecture.

---

## 1. System Overview & Architectural Philosophy

TraceRAG is built around a strict separation between **stateless application code**, **externalized configuration**, **automated CI/CD delivery**, and **unified observability**:

1. **Zero-Code-Change Portability:** The exact same FastAPI container image runs in `pytest`, Docker Compose, Jenkins CI, and Kubernetes—only environment variables and manifests change.
2. **Single `trace_id` Correlation:** Every user request generates one OpenTelemetry `trace_id` that links **Jaeger traces**, **Prometheus metrics**, **ELK/Kibana JSON logs**, and the **TraceRAG Studio UI** stage waterfall.
3. **Automated, Secret-Free CI/CD:** No credentials are stored in Git or Jenkinsfiles. Every `git push` to `main` triggers an automated pipeline that tests, fetches secrets from Vault, pushes versioned images, and rolls out zero-downtime updates to Kubernetes.

---

## 2. DevOps & SDLC Automation Stack (Tool-by-Tool)

### 2.1 Version Control & Collaboration: Git & GitHub
* **Where Used:** Repository `https://github.com/Venkat96r/Trace_rag.git` (`main` branch, feature branches `feat/api-service` and `feat/devops-cicd-k8s`).
* **Why It Is Used:**
  * Enforces collaborative branch-and-PR workflows with multi-author commit attribution (`Venkat96r` and `KeyserSozeIN`).
  * Provides an immutable **commit SHA (`GIT_SHA`)** that flows through the entire pipeline: Git commit $\rightarrow$ Docker build arg $\rightarrow$ Docker Hub image tag $\rightarrow$ Kubernetes Deployment env $\rightarrow$ `/version` endpoint $\rightarrow$ TraceRAG Studio UI badge.
  * This makes deployment verification deterministic: refreshing the browser immediately proves which exact Git commit is live.

---

### 2.2 CI/CD Orchestrator: Jenkins (`Jenkinsfile`) + Cloudflare HTTP/2 Webhook Tunnel
* **Where Used:** `Jenkinsfile` (repo root) and `scripts/start-webhook-tunnel.ps1` targeting Jenkins at `http://localhost:8080`.
* **Why Jenkins Is Used:**
  * Automates the full SDLC upon every incremental commit without manual builds or deployments.
  * Configured with `triggers { githubPush() }` so GitHub push events trigger builds immediately.
* **Why Cloudflare Quick Tunnel (`--protocol http2`):**
  * Jenkins runs locally on `localhost:8080`, which GitHub's cloud servers cannot reach directly.
  * `scripts/start-webhook-tunnel.ps1` runs `cloudflare/cloudflared:latest` to expose `localhost:8080/github-webhook/` over a public HTTPS URL with **no account or token required**.
  * **Engineering Fix (`--protocol http2`):** Default QUIC/UDP tunnels frequently time out on local/campus networks (`failed to dial to edge with quic`). Forcing `--protocol http2` routes reliably over TCP port `443`.
* **Pipeline Stages (`Jenkinsfile`):**
  1. **Checkout & Metadata:** Checks out `main` and extracts `SHORT_SHA` (`git rev-parse --short HEAD`).
  2. **Automated Tests (`pytest`):** Runs all 13 unit and API integration tests inside an ephemeral `python:3.11-slim` container (`LLM_MODE=stub`, `QDRANT_URL=:memory:`). If any test fails, the pipeline aborts before touching Docker Hub or Kubernetes.
  3. **Vault Secrets, Build, Push & Deploy (`scripts/run-ansible.ps1`):** Invokes the containerized Ansible runner (`tracerag-ansible:latest`) to fetch secrets from Vault, build/push the Docker image, and roll out Kubernetes manifests.
  4. **Verify Live Zero-Downtime Deployment:** Queries `/health`, `/ready`, and `/version` via Minikube NodePort (`192.168.49.2:30800`) from an ephemeral `curlimages/curl` container on `--network minikube` and asserts that `git_sha == SHORT_SHA`.
* **Windows Service Integration Decisions:**
  * Jenkins on Windows runs as the `LocalSystem` account, which lacks `C:\Users\ramiv\.kube\config`. We generated a portable, certificate-embedded kubeconfig at `C:\ProgramData\Jenkins\minikube-kubeconfig.yaml` pointing to `https://192.168.49.2:8443` so Jenkins can manage Minikube identically to a user terminal.
  * `MTAgentService` (MiniTool ShadowMaker) occupied port `8080` on Windows startup; stopping it (`net stop MTAgentService`) frees port `8080` for Jenkins.

---

### 2.3 Containerization & Registry: Docker & Docker Hub
* **Where Used:** `services/api/Dockerfile`, `ansible/Dockerfile`, `docker-compose.yml`, and Docker Hub (`venkat96r/tracerag-api`).
* **Why Docker Is Used:**
  * Guarantees identical Python `3.11-slim`, ONNX Runtime, and library versions across local dev, Jenkins CI, and Kubernetes pods.
* **Key Dockerfile Design Decisions (`services/api/Dockerfile`):**
  * **Pre-Baked Embedding Model (`/models`):** `RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/models')"` downloads model weights during `docker build`. Pods never download models from HuggingFace at startup—ensuring fast, deterministic, offline boot and reliable `/ready` probe passes.
  * **Non-Root Security (`appuser`, UID `10001`):** Creates an unprivileged user and restricts ownership to `/models` and `/srv`, following container security best practices.
  * **Single Uvicorn Worker:** Each uvicorn worker loads its own ~350 MB copy of the embedding model. Running 1 worker per pod keeps memory predictable and delegates horizontal scaling to Kubernetes HPA.
  * **Build-Time `GIT_SHA` Arg:** `ARG GIT_SHA=dev` / `ENV GIT_SHA=$GIT_SHA` embeds the commit version into the container metadata.
* **Containerized Ansible Runner (`ansible/Dockerfile`):**
  * Packages `ansible-core`, `kubectl`, `docker` CLI, and `curl` into `tracerag-ansible:latest`. Because Ansible does not run natively on Windows, running it in this container with `/var/run/docker.sock` mounted works identically from PowerShell, WSL, and Jenkins `LocalSystem`.

---

### 2.4 Secrets Management: HashiCorp Vault (`vault/`)
* **Where Used:** `vault/init-vault.ps1` (`hashicorp/vault:1.17` on port `8200`) and `ansible/roles/vault_secrets/`.
* **Why HashiCorp Vault Is Used:**
  * Eliminates hardcoded Docker Hub passwords/PATs in Git, Jenkinsfiles, and Ansible playbooks.
  * Stores credentials in Vault's **KV v2 secrets engine** at `secret/data/tracerag/dockerhub` (`username` and `token`).
  * During deployment, Ansible queries `http://host.docker.internal:8200/v1/secret/data/tracerag/dockerhub` with `X-Vault-Token` and sets **`no_log: true`** on both the HTTP fetch and `set_fact` tasks so secrets are never printed in Jenkins console logs.

---

### 2.5 Configuration Management: Ansible & Modular Roles (`ansible/`)
* **Where Used:** `ansible/site.yml`, `ansible/ansible.cfg`, `ansible/inventory.ini`, and `ansible/roles/`.
* **Why Modular Ansible Roles Are Used:**
  * Replaces brittle monolithic shell scripts with reusable, single-responsibility roles:
    1. **`roles/vault_secrets`:** Retrieves Docker Hub credentials from Vault into memory (`no_log: true`).
    2. **`roles/docker_build_push`:** Builds `venkat96r/tracerag-api:<GIT_SHA>` and `:latest`, authenticates via `docker login --password-stdin` (`no_log: true`), and pushes both tags to Docker Hub.
    3. **`roles/k8s_deploy`:** Applies base Kubernetes manifests, renders `04-api-deployment.yaml` with the versioned image and `GIT_SHA`, triggers a single atomic rollout, and waits for `kubectl rollout status`.
* **Key Engineering Fixes in Ansible:**
  * **Atomic Deployment Rendering:** Initially, running `kubectl apply -f 04-api-deployment.yaml` followed by `kubectl set image` and `kubectl set env` caused **three** overlapping ReplicaSets per build. Rendering `04-api-deployment.rendered.yaml` with `sed` before `kubectl apply` produces **one** clean ReplicaSet and **one** zero-downtime rollout.
  * **Explicit `ANSIBLE_CONFIG` & Interpreter:** Passing `ANSIBLE_CONFIG=/workspace/ansible/ansible.cfg` avoids world-writable directory warnings, and `ansible_python_interpreter=/usr/local/bin/python3` matches the `python:3.11-slim` runner.

---

### 2.6 Container Orchestration, Live Patching & Scaling: Kubernetes (`k8s/`)
* **Where Used:** Minikube (`v1.37.0`) namespace `tracerag` (`k8s/00-namespace.yaml` – `k8s/08-ollama-service.yaml`).
* **Why Kubernetes Is Used:**
  * Provides declarative state management, service discovery, self-healing health probes, zero-downtime rolling updates, and CPU-based autoscaling.
* **Key Kubernetes Design Decisions:**
  1. **Zero-Downtime Live Patching (`k8s/04-api-deployment.yaml`):**
     * Uses `strategy.type: RollingUpdate` with **`maxUnavailable: 0`** and **`maxSurge: 1`**.
     * Kubernetes spins up the new `GIT_SHA` pod, waits until its `/ready` probe succeeds (meaning FastEmbed loaded and Qdrant is reachable), shifts traffic to it, and *only then* terminates the old pod. Users experience zero dropped requests.
  2. **Liveness vs Readiness Probes:**
     * `livenessProbe` (`GET /health`): Confirms the FastAPI process is alive (`initialDelaySeconds: 30`, `periodSeconds: 10`, `timeoutSeconds: 5`, `failureThreshold: 6`).
     * `readinessProbe` (`GET /ready`): Confirms `RagService` is initialized and Qdrant collection exists (`initialDelaySeconds: 15`, `periodSeconds: 5`, `timeoutSeconds: 5`).
     * **Root Cause Fixed:** The default Kubernetes probe `timeoutSeconds: 1` caused pods to be killed mid-upload when synchronous ONNX embedding blocked the event loop. Increasing `timeoutSeconds: 5` and offloading `rag.ingest()` to `anyio.to_thread.run_sync()` eliminated probe restarts.
  3. **Horizontal Pod Autoscaler (`k8s/05-hpa.yaml`):**
     * Uses `autoscaling/v2` backed by Minikube's `metrics-server` addon.
     * Resource requests (`cpu: 200m`, `memory: 512Mi`) and limits (`cpu: 1000m`, `memory: 1Gi`) allow HPA to compute CPU utilization percentages.
     * Scales `tracerag-api` from `minReplicas: 1` to `maxReplicas: 5` whenever average CPU exceeds `50%` (verified live scaling `1 -> 5` pods at `146%/50%` CPU under 200 concurrent requests).
  4. **External Service Mapping (`k8s/08-ollama-service.yaml`):**
     * Maps Kubernetes `Service/ollama` (`:11434`) via `Endpoints` to the host `ollama` container's IP on the `minikube` Docker network (auto-synced by `scripts/start-all.ps1`), keeping `LLM_MODE=ollama` decoupled from host IPs in app code.
  5. **NodePort Proxy (`scripts/port-forward.ps1` -> `tracerag-proxy`):**
     * **Root Cause Fixed:** `kubectl port-forward svc/tracerag-api` pins itself to a single pod and hangs on Windows when HPA scales down or a rolling update deletes that pod.
     * Replacing it with `tracerag-proxy` (`nginx:alpine` TCP stream proxy on `--network minikube`) routes `localhost:8000`, `16686`, `9090`, and `3000` directly to Minikube's `kube-proxy` NodePorts (`30800`, `30686`, `30090`, `30300`), surviving HPA scaling and rolling updates with zero drops.

---

## 3. Three Pillars of Observability (Deep Dive)

In an AI/RAG system, knowing *that* a request failed or took 20 seconds is not enough—you must know **which stage** (embedding, vector search, or LLM generation) caused it. TraceRAG implements all three observability pillars unified by `trace_id`:

```text
  HTTP Request (POST /ask)
         |
         +---> [1. TRACES]   OpenTelemetry -> OTLP gRPC (:4317) -> Jaeger (:16686)
         |        Spans: POST /ask -> rag.ask -> {rag.embed_query, rag.retrieve, rag.generate}
         |
         +---> [2. METRICS]  Prometheus Client -> /metrics -> Prometheus (:9090) -> Grafana (:3000)
         |        Metrics: tracerag_http_requests_total, tracerag_stage_duration_seconds, ...
         |
         +---> [3. LOGS]     JsonFormatter (stdout with trace_id, span_id)
                             -> Filebeat (K8s DaemonSet) -> Logstash (:5044)
                             -> Elasticsearch (:9200) -> Kibana (:5601)
```

### 3.1 Pillar 1: Distributed Tracing (OpenTelemetry + Jaeger)
* **Files:** `services/api/app/tracing.py`, `services/api/app/observability.py`, `services/api/app/main.py`, `k8s/03-jaeger.yaml`.
* **How It Works:**
  * `init_tracing()` configures a `TracerProvider` with `Resource` attributes `service.name=tracerag-api` and `service.version=<GIT_SHA>`, exporting spans asynchronously via `BatchSpanProcessor` + `OTLPSpanExporter` (gRPC to `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4317`).
  * `instrument_app(app)` attaches `FastAPIInstrumentor` with `excluded_urls="/health,/ready,/metrics"` so frequent Kubernetes probes and Prometheus scrapes do not flood Jaeger.
  * **Middleware Ordering:** The `observe` HTTP middleware is registered **before** `instrument_app(app)` so FastAPI's OpenTelemetry middleware is outermost. When `observe` calls `current_trace_id()`, a valid root span already exists and `X-Trace-Id` is injected into every HTTP response header.
  * **Unified `stage()` Helper (`app/observability.py`):** Wraps `tracer.start_as_current_span(f"rag.{name}")` and a Prometheus timer in one context manager, recording both the distributed trace span and the metric histogram simultaneously.
  * **Fixed Span Hierarchy & Attributes:**
    * `POST /ask` $\rightarrow$ `rag.ask` (`rag.question_length`) $\rightarrow$ `rag.embed_query`, `rag.retrieve` (`rag.top_k`, `rag.num_results`), `rag.generate` (`llm.mode`, `llm.tokens`).
    * `POST /upload` $\rightarrow$ `rag.ingest` (`rag.doc_id`, `rag.num_chunks`, `rag.chunk_size`) $\rightarrow$ `rag.embed_chunks`, `rag.store`.
  * **TraceRAG Studio Waterfall:** `RagService.ask()` also returns `timings_ms` so the UI renders an inline OpenTelemetry stage waterfall and a one-click **Inspect Trace in Jaeger** link (`/trace/<trace_id>`).

---

### 3.2 Pillar 2: Time-Series Metrics (Prometheus + Grafana)
* **Files:** `services/api/app/observability.py`, `services/api/app/main.py`, `k8s/06-prometheus-grafana.yaml`.
* **How It Works:**
  * Prometheus scrapes `tracerag-api:8000/metrics` every `5s`.
  * **Label Cardinality Protection:** `HTTP_REQUESTS` and `HTTP_LATENCY` use `route.path` (the FastAPI route template like `/ask` or `/upload`) rather than raw URLs or user questions, preventing metric cardinality explosion in Prometheus.
  * **Exposed Metrics:**
    * `tracerag_http_requests_total` (`method`, `path`, `status`)
    * `tracerag_http_request_duration_seconds` (`method`, `path`)
    * `tracerag_stage_duration_seconds` (`stage`: `embed_query`, `retrieve`, `generate`, `ingest`, `embed_chunks`, `store`, `ask`)
    * `tracerag_llm_tokens_total` (`mode`: `stub` | `ollama`)
    * `tracerag_documents_ingested_total`, `tracerag_chunks_stored_total`, `tracerag_ask_errors_total`
  * **Key PromQL Queries:**
    * Request rate: `sum(rate(tracerag_http_requests_total[1m])) by (path)`
    * p95 stage latency: `histogram_quantile(0.95, sum(rate(tracerag_stage_duration_seconds_bucket[5m])) by (le, stage))`
    * Token throughput: `rate(tracerag_llm_tokens_total[1m])`

---

### 3.3 Pillar 3: Centralized Logging (ELK Stack + Filebeat)
* **Files:** `services/api/app/logging_setup.py`, `k8s/07-elk.yaml`, `observability/elk/docker-compose.elk.yml`, `observability/elk/logstash.conf`, `observability/elk/setup-kibana.ps1`.
* **How It Works:**
  1. **Application Structured Logging (`logging_setup.py`):** `JsonFormatter` intercepts Python `logging` records and emits single-line JSON to `stdout` (`ts`, `level`, `logger`, `msg`), automatically reading `trace.get_current_span().get_span_context()` to attach `trace_id` (32-char hex) and `span_id` (16-char hex) whenever inside an active span.
  2. **Log Collection (`k8s/07-elk.yaml`):** A Kubernetes `filebeat` DaemonSet (`docker.elastic.co/beats/filebeat:8.15.3`) mounts `/var/log/containers` and `/var/log/pods` read-only (`runAsUser: 0`). Using `type: filestream` with `symlinks: true` and `container` CRI parser, it tails `/var/log/pods/tracerag_tracerag-api-*/*/*.log` and ships events to `host.minikube.internal:5044`.
  3. **Parsing & Indexing (`logstash.conf`):** Logstash receives Beats input on `:5044`, applies a `json` filter to parse `message` into a structured `app_log` object (`app_log.trace_id`, `app_log.span_id`, `app_log.level`, `app_log.msg`), and writes daily indices `tracerag-logs-YYYY.MM.DD` to Elasticsearch (`:9200`).
  4. **Visualization (`Kibana`):** Kibana (`http://localhost:5601/app/discover`) uses the pre-configured `TraceRAG Logs` Data View (`tracerag-logs-*`) so operators can filter logs by `app_log.trace_id` and correlate directly with Jaeger traces.
* **Architectural Decision — Offloading ELK to Host Docker Desktop:**
  * Minikube on Windows was capped at `3.9 GiB` RAM. Running Elasticsearch, Logstash, and Kibana inside Minikube alongside Qdrant, Jaeger, Prometheus, Grafana, and rolling `tracerag-api` pods saturated memory (`3.85 GiB / 3.91 GiB`, `98.5%`), causing Kubernetes API server TLS timeouts.
  * Moving Elasticsearch (`256m` heap), Logstash (`256m` heap), and Kibana to **Host Docker Desktop** (`7.6 GiB` RAM pool) reduced Minikube memory usage to `27.3%` (`1.06 GiB`), keeping Kubernetes rollouts and HPA scaling fast while preserving real-time Filebeat log ingestion from Kubernetes pods.

---

## 4. End-to-End Lifecycle Walkthroughs

### 4.1 What Happens When You Push Code to GitHub
1. Developer commits and pushes to `main` on GitHub.
2. GitHub fires a `push` webhook to `https://<tunnel>.trycloudflare.com/github-webhook/`.
3. Cloudflare HTTP/2 tunnel forwards the webhook to Jenkins on `localhost:8080`.
4. Jenkins runs `pytest` (`13/13` tests in `stub` mode).
5. Jenkins invokes `tracerag-ansible:latest` (`site.yml`):
   * `vault_secrets` fetches Docker Hub PAT from Vault (`:8200`).
   * `docker_build_push` builds `venkat96r/tracerag-api:<SHORT_SHA>` and pushes to Docker Hub.
   * `k8s_deploy` renders `04-api-deployment.yaml` with `<SHORT_SHA>` and runs `kubectl apply` + `rollout status`.
6. Kubernetes creates the new pod, waits for `/ready`, routes traffic (`maxUnavailable: 0`), and terminates the old pod.
7. Jenkins smoke-tests `/health`, `/ready`, and `/version` (`git_sha == SHORT_SHA`).
8. Refreshing `http://localhost:8000` immediately displays the new `SHORT_SHA` with zero downtime.

### 4.2 What Happens When a User Asks a Question (`/ask`)
1. Browser sends `POST /ask` to `http://localhost:8000` $\rightarrow$ `tracerag-proxy` $\rightarrow$ Minikube NodePort `30800` $\rightarrow$ `kube-proxy` $\rightarrow$ active `tracerag-api` pod.
2. FastAPI OpenTelemetry middleware starts root span `POST /ask` and generates a `trace_id`.
3. `RagService.ask()` executes `rag.ask` $\rightarrow$ `rag.embed_query` (FastEmbed BGE) $\rightarrow$ `rag.retrieve` (Qdrant top-5 cosine search) $\rightarrow$ `rag.generate` (Ollama `llama3.2:1b` at `temperature=0.0`).
4. `observe` middleware records `tracerag_http_requests_total` & `tracerag_http_request_duration_seconds` and sets `X-Trace-Id` header.
5. `JsonFormatter` writes JSON logs with `trace_id` to stdout; Filebeat ships them to Logstash $\rightarrow$ Elasticsearch $\rightarrow$ Kibana.
6. `BatchSpanProcessor` exports all spans to Jaeger via OTLP gRPC.
7. TraceRAG Studio renders the answer, token count, `timings_ms` waterfall, chunk similarity scores, and direct links to Jaeger and Kibana.

---

## 5. Operations & Demo Reference

| Action | Command / URL |
|---|---|
| **Start Full Stack** | `.\scripts\start-all.ps1 -DockerHubToken "<pat>" -WithTunnel` |
| **Configure Kibana Data View** | `.\observability\elk\setup-kibana.ps1` |
| **Run Unit & API Tests** | `docker run --rm -v "${PWD}/services/api:/srv" -w /srv python:3.11-slim sh -c "pip install -r requirements-dev.txt && pytest -v"` |
| **Manual Ansible Deploy** | `.\scripts\run-ansible.ps1` |
| **HPA Load Test** | `.\scripts\load-test-hpa.ps1` |
| **Start Jenkins (Admin CMD)** | `net stop MTAgentService && net start Jenkins` |
| **TraceRAG Studio UI** | http://localhost:8000 |
| **Jaeger UI** | http://localhost:16686 |
| **Kibana (ELK Discover)** | http://localhost:5601/app/discover |
| **Prometheus / Grafana** | http://localhost:9090 / http://localhost:3000 |
| **Jenkins / Vault** | http://localhost:8080 / http://localhost:8200 |
