from types import SimpleNamespace

import numpy as np
import pytest

from core.search import SearchSetupError, embed
from core.settings import SearchSettings


class Tokenizer:
    def encode_batch(self, texts):
        return [SimpleNamespace(ids=[0] * len(t), attention_mask=[1] * len(t)) for t in texts]


def fake_encoder(hidden):
    class Session:
        def run(self, names, inputs):
            assert names == ["last_hidden_state"]
            return [np.asarray(hidden, dtype=np.float32)]

    return lambda digest: (Tokenizer(), Session())


def test_local_batch_uses_cls_vectors_and_normalizes(monkeypatch):
    seen = {}

    class Session:
        def run(self, names, inputs):
            seen.update(inputs)
            return [np.array([[[3, 4], [9, 9]], [[0, 1], [9, 9]]], dtype=np.float32)]

    monkeypatch.setattr(embed, "model_digest", lambda settings: "digest")
    monkeypatch.setattr(embed, "_encoder", lambda digest: (Tokenizer(), Session()))
    vectors = embed.embed(["one", "two"], SearchSettings(dimensions=2))
    assert vectors.dtype == np.float32
    np.testing.assert_allclose(vectors, [[0.6, 0.8], [0, 1]])
    assert seen["attention_mask"].tolist() == [[1, 1, 1], [1, 1, 1]]


def test_rejects_long_sequences(monkeypatch):
    class LongTokenizer:
        def encode_batch(self, texts):
            return [SimpleNamespace(ids=[0] * 8192), SimpleNamespace(ids=[0] * 8193)]

    monkeypatch.setattr(embed, "model_digest", lambda settings: "digest")
    monkeypatch.setattr(embed, "_encoder", lambda digest: (LongTokenizer(), None))
    with pytest.raises(ValueError, match="8192"):
        embed.embed(["short", "long"], SearchSettings(dimensions=2))


@pytest.mark.parametrize("hidden", [np.zeros((0,)), np.zeros((1, 2)), np.zeros((1, 0, 2)),
                                    [1, 2], np.array([[[0, 0]]]), np.array([[[1, np.nan]]]),
                                    np.array([[[np.inf, 0]]])])
def test_rejects_bad_hidden_states(monkeypatch, hidden):
    monkeypatch.setattr(embed, "model_digest", lambda settings: "digest")
    monkeypatch.setattr(embed, "_encoder", fake_encoder(hidden))
    with pytest.raises(ValueError):
        embed.embed(["bad"], SearchSettings(dimensions=2))


def test_model_digest_requires_verified_default_model(monkeypatch):
    with pytest.raises(SearchSetupError, match="default"):
        embed.model_digest(SearchSettings(embedding_model="other"))
    monkeypatch.setattr(embed, "verified", lambda path, spec: False)
    with pytest.raises(SearchSetupError, match="damaged"):
        embed.model_digest(SearchSettings())
    monkeypatch.setattr(embed, "verified", lambda path, spec: True)
    assert embed.model_digest(SearchSettings()) == embed.BGE_FILES["onnx/model_int8.onnx"][1]
