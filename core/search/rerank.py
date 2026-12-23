"""Score each retrieved passage against the question on the local CPU."""

from functools import lru_cache
from math import isfinite
import re

from core.search import SearchSetupError
from core.search.bm25 import split_identifiers
from core.settings import MODELS_DIR


def revision(model: str) -> str:
    """Pin the cached Hugging Face snapshot used for scoring and calibration."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", model):
        raise ValueError("Invalid reranker model name")
    folder = MODELS_DIR / "reranker" / ("models--" + model.replace("/", "--"))
    ref = folder / "refs" / "main"
    if not ref.is_file():
        raise SearchSetupError(f"Missing local reranker {model}. Retry model setup.")
    version = ref.read_text(encoding="utf-8").strip()
    if not re.fullmatch("[a-f0-9]{40}", version):
        raise ValueError("Invalid cached reranker revision")
    snapshot = folder / "snapshots" / version
    for name in ("onnx/model.onnx", "tokenizer.json", "config.json", "tokenizer_config.json",
                 "special_tokens_map.json"):
        path = snapshot / name
        if not path.is_file() or not path.stat().st_size:
            raise SearchSetupError(f"Incomplete local reranker {model}. Missing {name}.")
    return version


@lru_cache(maxsize=1)
def _encoder(model: str, version: str):
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    root = MODELS_DIR / "reranker"
    snapshot = root / ("models--" + model.replace("/", "--")) / "snapshots" / version
    return TextCrossEncoder(model, cache_dir=str(root), specific_model_path=str(snapshot),
                            cuda=False, local_files_only=True, threads=2)


def ranked_scores(question: str, texts: list[str], model: str,
                  version: str) -> list[tuple[int, float]]:
    """Keep hybrid order on ties and reject incomplete or invalid model output."""
    if not texts:
        return []
    query = split_identifiers(question.strip())
    passages = [split_identifiers(t) for t in texts]
    scores = [float(s) for s in _encoder(model, version).rerank(query, passages, batch_size=4)]
    if len(scores) != len(texts) or not all(map(isfinite, scores)):
        raise ValueError("Reranker returned invalid scores")
    return sorted(enumerate(scores), key=lambda item: -item[1])
