from core.db.repo import Passage
from eval.metrics import citation_matches, overlaps, summarize


def test_citation_time_tolerance_does_not_change_retrieval_labels():
    row = dict(answerable="yes", source="v.mp4", page="", start_sec="60", end_sec="80")
    p = Passage(1, 1, "v.mp4", "video", "sample", 30, 55, None)
    assert citation_matches(row, p) and not overlaps(row, p)
    assert not citation_matches(row, p._replace(start_sec=29))
    assert not citation_matches(row, p._replace(file_name="other.mp4"))
    assert not citation_matches(dict(row, answerable="no"), p)
    pdf = Passage(2, 2, "n.pdf", "pdf", "sample", None, None, 4)
    label = dict(answerable="yes", source="n.pdf", page="4")
    assert citation_matches(label, pdf)
    assert not citation_matches(label, pdf._replace(page_no=5))


def test_nearest_rank_latency_and_missing_negative_class():
    details = {i: dict(answerable=True, shown_ids=[1], matches=1, citations=1, first_hit=1)
               for i in range(100)}
    result = summarize(details, list(range(100, 0, -1)))
    assert [result[f"p{p}_seconds"] for p in (50, 95, 99)] == [50, 95, 99]
    assert result["not_found_accuracy"] is result["unsupported_answer_rate"] is None
