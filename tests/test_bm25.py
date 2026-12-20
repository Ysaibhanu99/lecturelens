import json

import numpy as np
from rank_bm25 import BM25L

from core.search.bm25 import build_postings, keyword_scores, tokenize


def test_persisted_weights_match_bm25l():
    texts = ["A ValueError from int()", "value error error", "No match"]
    postings = json.loads(json.dumps(build_postings(texts)))
    scores = keyword_scores(postings, "ValueError", 20)
    reference = BM25L([tokenize(text) for text in texts]).get_scores(["value", "error"])
    assert {pos for pos, _ in scores} == {0, 1}
    for pos, score in scores:
        np.testing.assert_allclose(score, reference[pos])
    assert keyword_scores(postings, "unknown", 20) == []
    assert keyword_scores(postings, "!!!", 20) == []


def test_identifiers_small_courses_and_ties():
    assert tokenize("SyntaxError get_int() HELLO.py") == ["syntax", "error", "get", "int", "hello", "py"]
    assert keyword_scores(build_postings(["only word"]), "word", 1)[0][0] == 0
    assert keyword_scores(build_postings(["abc", "abc"]), "abc", 1)[0][0] == 0
    assert build_postings(["...", ""]) == {}
