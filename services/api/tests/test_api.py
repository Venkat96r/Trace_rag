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

    def list_documents(self):
        return [{"doc_id": "d", "chunks": 2}]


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


def test_list_documents_and_ui():
    c = make_client()
    docs = c.get("/documents")
    assert docs.status_code == 200
    assert docs.json()["documents"] == [{"doc_id": "d", "chunks": 2}]
    ui = c.get("/")
    assert ui.status_code == 200
    assert "TraceRAG Studio" in ui.text
