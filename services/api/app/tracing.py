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
