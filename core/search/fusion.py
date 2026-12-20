"""Combine keyword and semantic ranks with Reciprocal Rank Fusion (FR-15)."""

from collections import defaultdict


def rrf(keyword: list[tuple[int, float]], semantic: list[tuple[int, float]],
        k: int, depth: int) -> list[tuple[int, float]]:
    """Sum one contribution per list and break ties by SQLite chunk order."""
    scores = defaultdict(float)
    for ranking in (keyword, semantic):
        for rank, (position, _) in enumerate(ranking, 1):
            scores[position] += 1 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:depth]
