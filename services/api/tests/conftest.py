import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.tracing import init_tracing

_exporter = InMemorySpanExporter()
init_tracing(extra_exporter=_exporter)


@pytest.fixture
def spans():
    _exporter.clear()
    return _exporter
