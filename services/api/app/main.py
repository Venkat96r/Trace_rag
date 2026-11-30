import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .logging_setup import setup_logging
from .observability import HTTP_LATENCY, HTTP_REQUESTS, current_trace_id
from .rag import RagService, config
from .tracing import init_tracing, instrument_app, shutdown_tracing

log = logging.getLogger("tracerag.api")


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

    instrument_app(app)
    return app


app = create_app()
