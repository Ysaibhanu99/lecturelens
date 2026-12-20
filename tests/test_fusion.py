from core.search.fusion import rrf


def test_shared_passage_wins_by_rank_and_appears_once():
    keyword = [(7, 900), (4, 1)]
    semantic = [(3, 0.9), (4, 0.01)]
    hits = rrf(keyword, semantic, k=60, depth=20)
    assert hits == [(4, 2 / 62), (3, 1 / 61), (7, 1 / 61)]
    assert rrf(semantic, keyword, k=60, depth=2) == hits[:2]


def test_fusion_handles_empty_lists_and_configured_k():
    assert rrf([], [], k=10, depth=20) == []
    assert rrf([], [(2, -0.1)], k=10, depth=20) == [(2, 1 / 11)]
