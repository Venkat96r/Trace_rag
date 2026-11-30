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
