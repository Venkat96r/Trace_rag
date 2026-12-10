import logging
import re
import time
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

import anyio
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
        chunks = await anyio.to_thread.run_sync(
            partial(request.app.state.rag.ingest, text, doc_id=name)
        )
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

    @app.get("/documents")
    def list_documents(request: Request):
        svc = request.app.state.rag
        fn = getattr(svc, "list_documents", None)
        return {"documents": fn() if callable(fn) else []}

    @app.delete("/documents", status_code=204)
    def clear_documents(request: Request):
        request.app.state.rag.reset()

    instrument_app(app)
    return app


app = create_app()
