import pytest

from core.search.gate import accepts
from eval.metrics import threshold_sweep


def test_boundary_negative_scores_and_empty_result():
    assert accepts(-1, -1)
    assert not accepts(-1.01, -1)
    assert not accepts(None, -10)
    with pytest.raises(ValueError):
        accepts(0, float("nan"))


def test_sweep_reports_both_rates_and_keeps_equal_scores_together():
    rows = threshold_sweep([2, 4], [1, 2])
    assert [(r["not_found_accuracy"], r["false_decline_rate"]) for r in rows] == [
        (0, 0), (0.5, 0), (1, 0.5), (1, 1)]
    with pytest.raises(ValueError):
        threshold_sweep([1], [])


def test_missing_eligible_score_is_declined_at_every_cutoff():
    rows = threshold_sweep([2, None], [1, None])
    assert [(r["not_found_accuracy"], r["false_decline_rate"]) for r in rows] == [
        (0.5, 0.5), (1, 0.5), (1, 1)]
    with pytest.raises(ValueError, match="no eligible"):
        threshold_sweep([None], [None])
