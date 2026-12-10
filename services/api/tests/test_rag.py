import pytest
from app.rag.service import RagService


@pytest.fixture
def rag():
    service = RagService(chunk_size=100, chunk_overlap=20, top_k=2)
    service.reset()
    return service


def test_rag_healthy(rag):
    assert rag.healthy() is True


def test_rag_ingest_and_ask_with_spans(rag, spans):
    text = (
        "OpenTelemetry provides a single set of APIs, libraries, agents, and collector "
        "services to capture distributed traces and metrics from software applications. "
        "Qdrant is a vector similarity search engine and vector database."
    )
    chunks_count = rag.ingest(text, doc_id="test_doc")
    assert chunks_count > 0

    # Verify ingest spans
    finished = spans.get_finished_spans()
    span_names = [s.name for s in finished]
    assert "rag.ingest" in span_names
    assert "rag.embed_chunks" in span_names
    assert "rag.store" in span_names

    spans.clear()

    # Test ask
    result = rag.ask("What is OpenTelemetry?")
    assert "answer" in result
    assert len(result["chunks"]) > 0
    assert result["tokens"] > 0
    assert set(["embed_query", "retrieve", "generate", "total"]).issubset(result["timings_ms"].keys())
    assert rag.list_documents() == [{"doc_id": "test_doc", "chunks": chunks_count}]

    # Verify ask spans and attributes
    ask_spans = spans.get_finished_spans()
    ask_span_names = [s.name for s in ask_spans]
    assert "rag.ask" in ask_span_names
    assert "rag.embed_query" in ask_span_names
    assert "rag.retrieve" in ask_span_names
    assert "rag.generate" in ask_span_names

    # Check retrieve attributes
    retrieve_span = next(s for s in ask_spans if s.name == "rag.retrieve")
    assert retrieve_span.attributes.get("rag.top_k") == 2
    assert "rag.num_results" in retrieve_span.attributes

    # Check generate attributes
    generate_span = next(s for s in ask_spans if s.name == "rag.generate")
    assert "llm.mode" in generate_span.attributes
    assert "llm.tokens" in generate_span.attributes


def test_rag_reset(rag):
    rag.ingest("Some knowledge to be wiped.", doc_id="wipe_doc")
    rag.reset()
    assert rag.healthy() is True
    res = rag.ask("anything?")
    assert len(res["chunks"]) == 0
