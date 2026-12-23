from types import SimpleNamespace

import pytest

from core.search import rerank


def test_reranking_preserves_hybrid_order_on_ties(monkeypatch):
    def predict(question, texts, batch_size):
        assert batch_size == 4
        assert question == "What is Value Error?" and texts == ["a", "Syntax Error", "c"]
        return [-4, 2, 2]

    monkeypatch.setattr(rerank, "_encoder", lambda *args: SimpleNamespace(rerank=predict))
    assert rerank.ranked_scores(" What is ValueError? ", ["a", "SyntaxError", "c"], "model", "v") == [
        (1, 2), (2, 2), (0, -4)]
    assert rerank.ranked_scores("input", [], "model", "v") == []


@pytest.mark.parametrize("scores", [[], [1, 2], [float("nan")], [float("inf")]])
def test_bad_model_output_rejected(monkeypatch, scores):
    monkeypatch.setattr(rerank, "_encoder",
                        lambda *args: SimpleNamespace(rerank=lambda *a, **kw: scores))
    with pytest.raises(ValueError, match="invalid scores"):
        rerank.ranked_scores("input", ["one"], "model", "v")


def test_missing_weights_do_not_trigger_a_download(tmp_path, monkeypatch):
    monkeypatch.setattr(rerank, "MODELS_DIR", tmp_path)
    with pytest.raises(ValueError, match="Missing local"):
        rerank.revision("test/model")
    folder = tmp_path / "reranker" / "models--test--model" / "refs"
    folder.mkdir(parents=True)
    (folder / "main").write_text("a" * 40, encoding="utf-8")
    with pytest.raises(ValueError, match="Incomplete"):
        rerank.revision("test/model")
