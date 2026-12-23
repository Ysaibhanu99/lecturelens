"""Local BGE-M3 INT8 embeddings, with CLS pooling and cosine normalization."""

from functools import lru_cache
from threading import Lock

import numpy as np

from core.models import BGE_FILES, verified
from core.search import SearchSetupError
from core.settings import MODELS_DIR, SearchSettings

_FOLDER = MODELS_DIR / "bge-m3"
_lock = Lock()


def model_digest(settings: SearchSettings) -> str:
    if settings.embedding_model != SearchSettings.embedding_model or settings.dimensions != 1024:
        raise SearchSetupError("BGE-M3 requires the default embedding model and 1024 dimensions.")
    if not all(verified(_FOLDER / name, spec) for name, spec in BGE_FILES.items()):
        raise SearchSetupError("BGE-M3 files are missing or damaged. Retry model setup.")
    return BGE_FILES["onnx/model_int8.onnx"][1]


@lru_cache(maxsize=1)
def _encoder(digest):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(_FOLDER / "tokenizer.json"))
    tokenizer.no_truncation()
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    session = ort.InferenceSession(str(_FOLDER / "onnx/model_int8.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session


def embed(texts: list[str], settings: SearchSettings) -> np.ndarray:
    """Serialize batches so imports and searches share one CPU model."""
    with _lock:
        tokenizer, session = _encoder(model_digest(settings))
        tokens = tokenizer.encode_batch(texts)
        if not tokens or max(len(t.ids) for t in tokens) > 8192:
            raise ValueError("Expected a nonempty batch of passages up to 8192 tokens each.")
        inputs = {"input_ids": np.asarray([t.ids for t in tokens], dtype=np.int64),
                  "attention_mask": np.asarray([t.attention_mask for t in tokens], dtype=np.int64)}
        hidden = session.run(["last_hidden_state"], inputs)[0]
        if hidden.ndim != 3 or hidden.shape[1] == 0:
            raise ValueError("BGE-M3 returned invalid hidden states")
        vectors = hidden[:, 0, :]
    if vectors.shape != (len(texts), settings.dimensions):
        raise ValueError("BGE-M3 returned an unexpected embedding shape")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError("BGE-M3 returned invalid embedding values")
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
