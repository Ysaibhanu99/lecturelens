"""CPU embeddings from the installed local Ollama server."""

from http.client import HTTPConnection, HTTPException
import json

import numpy as np

from core.search import SearchSetupError
from core.settings import SearchSettings


def _request(path: str, payload: dict | None = None) -> dict:
    # A direct loopback connection bypasses proxies and never follows redirects.
    client = HTTPConnection("127.0.0.1", 11434, timeout=5 if path == "/api/tags" else 120)
    try:
        body = json.dumps(payload).encode() if payload else None
        client.request("POST" if payload else "GET", path, body, {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError(f"Local Ollama returned HTTP {response.status} for {path}")
        result = json.loads(response.read())
        if not isinstance(result, dict):
            raise ValueError("Invalid local Ollama response")
        return result
    except (OSError, HTTPException) as exc:
        raise SearchSetupError("Cannot reach local Ollama at 127.0.0.1:11434. Check that it is running.") from exc
    finally:
        client.close()


def model_digest(settings: SearchSettings) -> str:
    """Reject missing or hosted models before sending any course content."""
    for tag in _request("/api/tags").get("models", []):
        if tag.get("name") == settings.embedding_model:
            if (tag.get("remote_host") or tag.get("remote_model") or
                    tag.get("details", {}).get("format") != "gguf" or not tag.get("digest")):
                raise ValueError("A local GGUF embedding model is required")
            return tag["digest"]
    raise SearchSetupError("The local Ollama embedding model is not installed.")


def embed(texts: list[str], settings: SearchSettings) -> np.ndarray:
    """Embed one batch, rejecting truncated, nonfinite or empty vectors."""
    result = _request("/api/embed", {
        "model": settings.embedding_model, "input": texts, "truncate": False,
        "options": {"num_gpu": 0},
    })
    vectors = np.asarray(result.get("embeddings"), dtype=np.float32)
    if vectors.shape != (len(texts), settings.dimensions):
        raise ValueError("Ollama returned an unexpected embedding shape")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError("Ollama returned invalid embedding values")
    return vectors / norms


def semantic_scores(raw: bytes, query: str, count: int,
                    settings: SearchSettings) -> list[tuple[int, float]]:
    """Use inner products of unit vectors as cosine scores."""
    import faiss

    index = faiss.deserialize_index(np.frombuffer(raw, dtype=np.uint8))
    if index.ntotal != count or index.d != settings.dimensions:
        raise ValueError("Index dimensions or count changed. Rebuild the course index.")
    vector = embed([query.strip()], settings)
    distances, positions = index.search(vector, min(count, settings.retrieval_depth))
    hits = zip(positions[0].tolist(), distances[0].tolist())
    return sorted(hits, key=lambda pair: (-pair[1], pair[0]))
