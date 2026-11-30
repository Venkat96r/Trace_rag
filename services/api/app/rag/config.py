import os

SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "tracerag-api")
GIT_SHA = os.getenv("GIT_SHA", "dev")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
TOP_K = int(os.getenv("TOP_K", "3"))

EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
EMBED_CACHE = os.getenv("EMBED_CACHE") or None

QDRANT_URL = os.getenv("QDRANT_URL", ":memory:")
COLLECTION = os.getenv("COLLECTION", "docs")

LLM_MODE = os.getenv("LLM_MODE", "stub")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")

OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", "1000000"))
