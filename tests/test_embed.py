import numpy as np
import pytest

from core.search import embed
from core.settings import SearchSettings


def test_ollama_batch_is_normalized_and_not_truncated(monkeypatch):
    def request(path, payload):
        assert path == "/api/embed"
        assert payload["input"] == ["one", "two"]
        assert payload["truncate"] is False
        assert payload["options"]["num_gpu"] == 0
        return {"embeddings": [[3, 4], [0, 1]]}

    monkeypatch.setattr(embed, "_request", request)
    vectors = embed.embed(["one", "two"], SearchSettings(dimensions=2))
    assert vectors.dtype == np.float32
    np.testing.assert_allclose(vectors, [[0.6, 0.8], [0, 1]])


@pytest.mark.parametrize("vectors", [[], [[1]], [[0, 0]], [[1, np.nan]], [[np.inf, 0]]])
def test_rejects_bad_vectors(monkeypatch, vectors):
    monkeypatch.setattr(embed, "_request", lambda *args: {"embeddings": vectors})
    with pytest.raises(ValueError):
        embed.embed(["bad"], SearchSettings(dimensions=2))


def test_unavailable_and_hosted_models_are_rejected(monkeypatch):
    settings = SearchSettings()
    for tags in ([], [{"name": settings.embedding_model, "remote_host": "cloud"}]):
        monkeypatch.setattr(embed, "_request", lambda path: {"models": tags})
        with pytest.raises(ValueError):
            embed.model_digest(settings)
