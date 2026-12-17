"""Automated MLOps RAG Quality Gate.

Evaluates retrieval recall and OpenTelemetry span contracts against a golden Q&A dataset.
Exits non-zero if recall falls below MIN_RECALL or required OTel spans/attributes are missing.
"""

import json
import os
import re
import sys
from pathlib import Path

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.rag.service import RagService
from app.tracing import init_tracing


def _configmap_defaults(repo_root: Path) -> dict[str, str]:
    cm_path = repo_root / "k8s" / "01-configmap.yaml"
    defaults: dict[str, str] = {}
    if cm_path.exists():
        text = cm_path.read_text(encoding="utf-8")
        for key in ("CHUNK_SIZE", "CHUNK_OVERLAP", "TOP_K"):
            m = re.search(rf'{key}:\s*"(\d+)"', text)
            if m:
                defaults[key] = m.group(1)
    return defaults


def run_gate() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    cm = _configmap_defaults(repo_root)
    chunk_size = int(os.getenv("CHUNK_SIZE", cm.get("CHUNK_SIZE", "900")))
    chunk_overlap = int(os.getenv("CHUNK_OVERLAP", cm.get("CHUNK_OVERLAP", "150")))
    top_k = int(os.getenv("TOP_K", cm.get("TOP_K", "5")))
    min_recall = float(os.getenv("MIN_RECALL", "0.85"))
    sample_path = repo_root / "services" / "api" / "data" / "sample.txt"
    dataset_path = Path(__file__).resolve().parent / "golden_dataset.json"

    exporter = InMemorySpanExporter()
    init_tracing(extra_exporter=exporter)

    rag = RagService(chunk_size=chunk_size, chunk_overlap=chunk_overlap, top_k=top_k)
    rag.reset()
    num_chunks = rag.ingest(sample_path.read_text(encoding="utf-8"), doc_id="golden_sample")

    cases = json.loads(dataset_path.read_text(encoding="utf-8"))
    print(
        f"=== TraceRAG Quality Gate | chunk_size={chunk_size} overlap={chunk_overlap} "
        f"top_k={top_k} min_recall={min_recall:.2f} chunks={num_chunks} ==="
    )

    hits = 0
    span_failures = 0

    for case in cases:
        exporter.clear()
        res = rag.ask(case["question"])
        combined_text = "\n".join(c["text"] for c in res["chunks"]).lower()
        top_score = res["chunks"][0]["score"] if res["chunks"] else 0.0

        matched = all(kw.lower() in combined_text for kw in case["expected_keywords"])
        score_ok = top_score >= case.get("min_score", 0.0)
        passed_retrieval = matched and score_ok
        if passed_retrieval:
            hits += 1

        # Verify OpenTelemetry span contract
        spans = {s.name: s for s in exporter.get_finished_spans()}
        required = {"rag.ask", "rag.embed_query", "rag.retrieve", "rag.generate"}
        spans_ok = required.issubset(spans.keys())
        if spans_ok:
            ret_attrs = spans["rag.retrieve"].attributes or {}
            gen_attrs = spans["rag.generate"].attributes or {}
            if ret_attrs.get("rag.top_k") != top_k or (gen_attrs.get("llm.tokens") or 0) <= 0:
                spans_ok = False
        if not spans_ok:
            span_failures += 1

        status = "PASS" if (passed_retrieval and spans_ok) else "FAIL"
        print(
            f"[{status}] {case['id']:16s} | top_score={top_score:.3f} "
            f"| recall_ok={str(passed_retrieval):5s} | spans_ok={str(spans_ok):5s}"
        )

    recall = hits / len(cases)
    print(f"=== Summary: recall={recall:.2f} ({hits}/{len(cases)}), span_failures={span_failures} ===")

    if recall < min_recall:
        print(f"GATE FAILED: recall {recall:.2f} < threshold {min_recall:.2f}", file=sys.stderr)
        return 1
    if span_failures > 0:
        print(f"GATE FAILED: {span_failures} span contract failure(s)", file=sys.stderr)
        return 1

    print("GATE PASSED: Retrieval quality and OpenTelemetry span contracts verified.")
    return 0


if __name__ == "__main__":
    sys.exit(run_gate())
