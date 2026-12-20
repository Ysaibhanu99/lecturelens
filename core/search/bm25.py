"""Rank word matches with BM25L, whose IDF stays positive in tiny courses."""

from collections import defaultdict
import re
import unicodedata

from rank_bm25 import BM25L


def split_identifiers(text: str) -> str:
    """Match Python identifiers such as ValueError against spoken 'value error'."""
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)


def tokenize(text: str) -> list[str]:
    """Extract case-insensitive word tokens for BM25L."""
    return re.findall(r"[^\W_]+", split_identifiers(text).casefold())


def build_postings(texts: list[str]) -> dict:
    """Store only nonzero per-term BM25L weights in a JSON-compatible index."""
    corpus = [tokenize(text) for text in texts]
    if not any(corpus):
        return {}
    model = BM25L(corpus)
    positions = defaultdict(list)
    for i, frequencies in enumerate(model.doc_freqs):
        for term in frequencies:
            positions[term].append(i)
    return {term: list(zip(ids, model.get_batch_scores([term], ids)))
            for term, ids in positions.items()}


def keyword_scores(postings: dict, question: str, depth: int) -> list[tuple[int, float]]:
    """Return matching positions in stable score order, without zero-score fillers."""
    scores = defaultdict(float)
    for term in tokenize(question):
        for position, weight in postings.get(term, ()):
            scores[position] += weight
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:depth]
