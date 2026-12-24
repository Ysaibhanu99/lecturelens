from contextlib import closing

import numpy as np
import pytest

from core.db import repo
from core.ingest.chunker import Chunk
from core.search import embed, rerank
from core.search.pipeline import Candidate, build_index, displayed, search


@pytest.fixture
def course(tmp_path, monkeypatch):
    monkeypatch.setattr(embed, "model_digest", lambda settings: "model-a")

    def vectors(texts, settings):
        return np.array([[1, 0] if "integer" in t else [0, 1] for t in texts], dtype="float32")

    monkeypatch.setattr(embed, "embed", vectors)
    with closing(repo.connect(tmp_path / "test.db")) as db:
        db.executemany("INSERT INTO settings VALUES (?,?)", [("dimensions", "2"), ("batch_size", "1")])
        for name in ["Python", "Other", "Empty"]:
            repo.create_course(db, name)
        with db:
            db.executemany(
                """INSERT INTO sources(course_id,type,file_name,stored_path,sha256)
                   VALUES (?,?,?,?,?)""",
                [(1, "video", "one.mp4", "1", "a"), (2, "pdf", "other.pdf", "2", "b"),
                 (1, "pdf", "notes.pdf", "3", "c")],
            )
        repo.save_chunks(db, 1, [Chunk("integer conversion", 65.2, 95.2)], 120, None)
        repo.save_chunks(db, 2, [Chunk("integer secret", page_no=7)], None, 8)
        repo.save_chunks(db, 3, [Chunk("syntax error", page_no=2)], None, 3)
        yield db


def test_roundtrip_both_modes_and_course_isolation(course):
    progress = []
    assert build_index(course, 1, lambda n, total: progress.append((n, total))) == 2
    assert progress == [(1, 2), (2, 2)]
    assert build_index(course, 2) == 1
    db_path = repo.course_folder(course, 1).parent.parent / "test.db"
    with closing(repo.connect(db_path)) as reopened:
        candidates = search(reopened, 1, "integer", "semantic")
        assert [c.passage.chunk_id for c in candidates] == [1, 3]
        assert candidates[0].rank == 1 and candidates[0].score == 1
        assert candidates[0].passage.start_sec == 65.2
        assert candidates[0].passage.end_sec == 95.2
        assert candidates[0].passage.file_name == "one.mp4"
        assert search(reopened, 1, "secret", "keyword") == []
        assert search(reopened, 2, "secret", "keyword")[0].passage.page_no == 7
        hit, = search(reopened, 1, "SyntaxError", "keyword")
        assert hit.passage.page_no == 2 and hit.passage.start_sec is None
        assert hit.passage.file_name == "notes.pdf"
        assert build_index(reopened, 1) == 2
        assert search(reopened, 1, "integer", "semantic") == candidates
        assert reopened.execute("SELECT index_pos FROM chunks ORDER BY chunk_id").fetchall() == [
            (0,), (0,), (1,)]


def test_keyword_search_does_not_require_embeddings(course, monkeypatch):
    build_index(course, 1)
    def unavailable(*args):
        raise ValueError("offline")
    monkeypatch.setattr(embed, "model_digest", unavailable)
    with pytest.raises(ValueError, match="offline"):
        build_index(course, 1)
    assert search(course, 1, "integer", "keyword")[0].passage.chunk_id == 1
    with pytest.raises(ValueError, match="offline"):
        search(course, 1, "integer", "hybrid")


def test_hybrid_keeps_sqlite_locations_and_limits_fused_candidates(course):
    build_index(course, 1)
    hits = search(course, 1, "syntax", "hybrid")
    assert [c.passage.chunk_id for c in hits] == [3, 1]
    assert hits[0].passage.page_no == 2 and hits[0].score == 2 / 61
    assert hits[1].passage.start_sec == 65.2 and hits[1].score == 1 / 62
    assert search(course, 1, "syntax", "hybrid") == hits
    course.executemany("INSERT INTO settings VALUES (?,?)",
                       [("rrf_k", "10"), ("rerank_depth", "1"), ("top_k", "1")])
    hit, = search(course, 1, "integer", "hybrid")
    assert hit.passage.chunk_id == 1 and hit.score == 2 / 11


def test_hybrid_cli_limits_display_only(course, tmp_path, monkeypatch, capsys):
    from app import main

    build_index(course, 1)
    with course:
        course.execute("INSERT INTO settings VALUES ('top_k', '1')")
    monkeypatch.setattr(main, "DATABASE", tmp_path / "test.db")
    monkeypatch.setattr(main, "COURSES_DIR", tmp_path / "courses")
    monkeypatch.setattr(main, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr("sys.argv", ["app.main", "search", "1", "syntax", "--mode", "hybrid"])
    main.main()
    output = capsys.readouterr().out
    assert "[C3] notes.pdf | page 2" in output and "[C1]" not in output
    assert len(search(course, 1, "syntax", "hybrid")) == 2


@pytest.mark.parametrize("bad_hit", [(-1, 1), (2, 1), (0, float("nan"))])
def test_hybrid_rejects_bad_scores_before_fusion(course, monkeypatch, bad_hit):
    build_index(course, 1)
    monkeypatch.setattr(embed, "semantic_scores", lambda *args: [bad_hit])
    with pytest.raises(ValueError, match="rebuild"):
        search(course, 1, "syntax", "hybrid")


def test_changed_model_or_corpus_requires_reindex(course, monkeypatch):
    build_index(course, 1)
    monkeypatch.setattr(embed, "model_digest", lambda settings: "model-b")
    with pytest.raises(ValueError, match="model has changed"):
        search(course, 1, "integer", "semantic")
    with course:
        course.execute("UPDATE chunks SET text='replaced' WHERE chunk_id=1")
    for mode in ["semantic", "keyword", "hybrid"]:
        with pytest.raises(ValueError, match="course has changed"):
            search(course, 1, "integer", mode)
    build_index(course, 1)
    assert search(course, 1, "replaced", "keyword")[0].passage.chunk_id == 1


def test_input_validation_and_damaged_index(course):
    with pytest.raises(ValueError, match="Unknown course"):
        build_index(course, 99)
    with pytest.raises(ValueError, match="No ready"):
        build_index(course, 3)
    with pytest.raises(ValueError, match="rebuild"):
        search(course, 1, "keyword", "keyword")
    for question in ("   ", "a" * 501):
        with pytest.raises(ValueError, match="500"):
            search(course, 1, question, "semantic")
    with pytest.raises(ValueError, match="mode"):
        search(course, 1, "query", "unknown")
    build_index(course, 1)
    (repo.course_folder(course, 1) / "search.zip").write_bytes(b"broken")
    with pytest.raises(ValueError, match="rebuild"):
        search(course, 1, "integer", "keyword")


def test_partial_build_preserves_previous_index(course):
    build_index(course, 1)
    def stop(done, total):
        if done == 1:
            raise RuntimeError("interrupted")

    with pytest.raises(RuntimeError, match="interrupted"):
        build_index(course, 1, stop)
    assert search(course, 1, "integer", "semantic")[0].passage.chunk_id == 1


def test_preview_counts_only_answerable_questions(course, tmp_path):
    from eval.run_eval import preview

    build_index(course, 1)
    path = tmp_path / "sample.csv"
    path.write_text("id,question,answerable,source,start_sec,end_sec,page,notes\n"
                    "1,integer,yes,one.mp4,75,80,,\n"
                    "2,syntax,yes,notes.pdf,,,2,\n"
                    "3,absent,no,,,,,outside this course\n", encoding="utf-8")
    report = preview(course, 1, path)
    assert report["answerable"] == 2 and report["unanswerable"] == 1
    assert report["semantic"]["hit_ids"] == report["keyword"]["hit_ids"] == [1, 2]
    assert report["hybrid"]["first_hit_ranks"] == {"1": 1, "2": 1}
    assert report["hybrid"]["mrr"] == report["hybrid"]["mrr_at_5"] == 1
    assert report["threshold"] is None


def test_preview_distinguishes_late_matches_from_misses(course, tmp_path, monkeypatch):
    from eval import run_eval

    video = repo.passages(course, 1)[0]

    def candidates(db, course_id, question, mode):
        return [Candidate(6, 0.2, video)] if question == "late" else []

    monkeypatch.setattr(run_eval, "search", candidates)
    path = tmp_path / "late.csv"
    path.write_text("id,question,answerable,source,start_sec,end_sec,page,notes\n"
                    "1,late,yes,one.mp4,75,80,,\n"
                    "2,missing,yes,notes.pdf,,,2,\n", encoding="utf-8")
    report = run_eval.preview(course, 1, path)
    for mode in ("keyword", "semantic", "hybrid"):
        assert report[mode]["first_hit_ranks"] == {"1": 6, "2": None}
        assert report[mode]["mrr"] == pytest.approx(1 / 12)
        assert report[mode]["mrr_at_5"] == report[mode]["overlap_at_5"] == 0


@pytest.fixture
def calibrated(course, tmp_path, monkeypatch):
    from eval.run_eval import apply_calibration, preview

    build_index(course, 1)
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")

    def scores(question, texts, model, version):
        # Promote the video even when the mock embedding prefers the PDF.
        index = texts.index("integer conversion")
        return [(index, 3 if question == "number" else -2), (1 - index, -4)]

    monkeypatch.setattr(rerank, "ranked_scores", scores)
    path = tmp_path / "sample.csv"
    path.write_text("id,question,answerable,source,start_sec,end_sec,page,notes\n"
                    "1,number,yes,one.mp4,75,80,,\n"
                    "2,absent,no,,,,,outside this course\n", encoding="utf-8")
    report = preview(course, 1, path, sweep=True)
    assert report["threshold"] == 0.5
    assert report["not_found_accuracy"] == 1 and report["false_decline_rate"] == 0
    assert report["reranked_first_hit_ranks"] == {"1": 1}
    assert course.execute("SELECT count(*) FROM search_log").fetchone() == (0,)
    with pytest.raises(ValueError, match="calibration"):
        search(course, 1, "number", "reranked")
    apply_calibration(course, report)
    return course


def test_auto_calibration_preserves_valid_labelled_sweep(calibrated, monkeypatch):
    from eval import run_eval

    monkeypatch.setattr(run_eval, "_term_probes", lambda *args: pytest.fail("unnecessary sweep"))
    assert run_eval.auto_calibrate(calibrated, 1)
    assert calibrated.execute(
        "SELECT json_extract(value,'$.question_set') FROM settings WHERE key='calibration:1'"
    ).fetchone() == ("sample",)


def test_final_lookup_preserves_citations_and_history(calibrated):
    db = calibrated
    db.execute("INSERT INTO settings VALUES ('top_k','1')")
    result, = search(db, 1, "number", "reranked")
    assert result.passage.chunk_id == 1 and result.passage.start_sec == 65.2
    assert db.execute("SELECT rank,chunk_id,score FROM search_results").fetchall() == [(1, 1, 3)]
    assert db.execute("SELECT query_text,outcome,threshold,top_score FROM search_log").fetchall() == [
        ("number", "found", 0.5, 3)]
    repo.delete_course(db, 1, confirmed=True)
    assert not db.execute("SELECT * FROM settings WHERE key='calibration:1'").fetchall()
    assert not db.execute("SELECT * FROM search_log").fetchall()


def test_agreement_returns_one_citation_in_search_log_and_evaluation(calibrated, tmp_path, monkeypatch):
    from eval.run_eval import evaluate_all, preview

    def scores(question, texts, model, version):
        return [(0, 3), (1, 2)] if question == "number" else [(0, -2), (1, -4)]

    monkeypatch.setattr(rerank, "ranked_scores", scores)
    results = search(calibrated, 1, "number", "reranked")
    assert len(results) == 1 and results[0].passage.chunk_id == 3
    assert calibrated.execute("SELECT chunk_id,rank FROM search_results").fetchall() == [(3, 1)]
    path = tmp_path / "sample.csv"
    detail = evaluate_all(calibrated, 1, path)["results"]["D_reranked"]["details"]["1"]
    assert detail["shown_ids"] == [3] and detail["first_hit"] is None
    assert preview(calibrated, 1, path, sweep=True)["displayed_first_hit_ranks"]["1"] is None


def test_pdf_agreement_includes_other_supported_pages_once_and_respects_cutoff(course):
    _, pdf = repo.passages(course, 1)
    passages = [pdf._replace(chunk_id=i, page_no=page)
                for i, page in enumerate([1, 1, 1, 6, 4, 7], 10)]
    hybrid = [Candidate(i, 1 / i, p) for i, p in enumerate(passages, 1)]
    ranked = [Candidate(i, 10 - i, p) for i, p in enumerate(passages, 1)]
    assert [(c.rank, c.passage.page_no) for c in displayed(hybrid, ranked, 6, 3)] == [(1, 1), (2, 6)]
    assert len(displayed(hybrid, ranked, 0, 2)) == 2
    assert displayed(hybrid, ranked, 10, 5) == []


def test_pdf_exact_codes_keep_nonadjacent_pages_without_partial_matches(course):
    _, pdf = repo.passages(course, 1)
    rows = [(1, "Group AB12"), (1, "Group B12"), (4, "B120"), (6, "B12"), (7, "B12")]
    ranked = [Candidate(i, 10 - i, pdf._replace(chunk_id=i, page_no=page, text=text))
              for i, (page, text) in enumerate(rows, 1)]
    hits = displayed(ranked, ranked, 6, 5, "Which items are in group b12?")
    assert [(c.rank, c.passage.chunk_id) for c in hits] == [(1, 2), (2, 4)]
    assert displayed(ranked, ranked, 10, 5, "B12") == []


def test_exact_pdf_identifier_cannot_borrow_an_unrelated_score(course):
    from core.search.pipeline import decision_score

    _, pdf = repo.passages(course, 1)
    wrong = Candidate(1, 9, pdf._replace(text="Group B120"))
    exact = Candidate(2, 2, pdf._replace(source_id=9, chunk_id=9, text="Group B12"))
    ranked = [wrong, exact]
    assert decision_score(ranked, "B12") == 2
    assert displayed(ranked, ranked, 3, 5, "B12") == []
    assert displayed(ranked, ranked, 2, 5, "B12") == [exact._replace(rank=1)]
    assert decision_score(ranked, "B121") is None
    assert displayed(ranked, ranked, None, 5, "B121") == []
    spaced = exact._replace(passage=exact.passage._replace(text="Group B 12"))
    assert displayed([wrong, spaced], [wrong, spaced], 2, 5, "B12") == [spaced._replace(rank=1)]
    assert displayed([wrong], [wrong], 2, 5, "What is 3D printing?") == [wrong]


def test_pdf_secondary_citations_need_subject_evidence(course):
    _, pdf = repo.passages(course, 1)
    rows = ["Ada Lovelace entry", "the is what", "reserve price for another entry", "Ada Lovelace details"]
    hits = [Candidate(i, 8-i, pdf._replace(chunk_id=i, page_no=i, text=text))
            for i, text in enumerate(rows, 1)]
    shown = displayed(hits, hits, 2, 5, "What is the reserve price for Ada Lovelace?")
    assert [c.passage.page_no for c in shown] == [1, 4]
    shown = displayed(hits, hits, 2, 5, "Which inventors are listed?")
    assert shown == hits[:1]


def test_table_lookup_uses_local_values_and_preserves_original_citation(course, monkeypatch):
    from core.search.pipeline import rerank_candidates

    _, pdf = repo.passages(course, 1)
    rows = ["001 04 2024 Red Tools 16 " * 15, "002 05 2025 Green Tools 42 " * 15 + "Ada Lovelace 72"]
    hits = [Candidate(i, 4-i, pdf._replace(chunk_id=i, page_no=i, text=t))
            for i, t in enumerate(rows, 1)]

    def score(question, texts, model, version):
        assert len(texts) == 1 and texts[0].endswith("Ada Lovelace 72")
        assert len(texts[0]) < len(rows[1])
        return [(0, 3.0)]

    monkeypatch.setattr(rerank, "ranked_scores", score)
    ranked = rerank_candidates("What is the score for Ada Lovelace?", hits, "model", "rev")
    assert ranked == [Candidate(1, 3.0, hits[1].passage)]


def test_numeric_table_needs_requested_measure_and_preserves_comparisons(course):
    from core.search.pipeline import table_lookup

    video, pdf = repo.passages(course, 1)
    hits = [Candidate(1, 3, pdf._replace(text="10 20 30 40 Sales Units " * 10 + "Ada Lovelace 20"))]
    assert table_lookup("How many awards did Ada Lovelace receive?", hits) == []
    assert table_lookup("How many units were sold?", hits) is None
    assert table_lookup("Who is the manager?", hits) is None
    assert table_lookup("Compare Ada Lovelace and Grace Hopper", hits) is None
    assert table_lookup("Find Ada Lovelace", hits * 2) is None
    assert table_lookup("Find Ada Lovelace", hits + [Candidate(2, 2, video)]) is None
    assert table_lookup("How many awards did Ada Lovelace receive?", [Candidate(1, 3, pdf)]) is None


def test_missing_table_field_cannot_borrow_a_subject_score(course):
    from core.search.pipeline import table_lookup

    _, pdf = repo.passages(course, 1)
    row = Candidate(1, 5, pdf._replace(text="Inventory costs in March " + "10 11 12 Units " * 15))
    heading = Candidate(2, 4, pdf._replace(text="Inventory by month"))
    assert table_lookup("What is the location of the inventory?", [heading, row, row]) == []
    assert table_lookup("What is the location of the inventory?", [heading]) is None
    assert table_lookup("What is the cost of the inventory?", [row]) is None
    assert table_lookup("What is the total cost for March?", [row]) is None


def test_transcript_identifier_matches_spoken_words_and_rejects_a_partial(course, monkeypatch):
    from core.search.pipeline import rerank_candidates

    video, _ = repo.passages(course, 1)
    hit = Candidate(1, 7, video._replace(text="The file error indicates an unreadable record."))
    monkeypatch.setattr(rerank, "ranked_scores", lambda q, texts, m, v: [(0, 7)])
    assert rerank_candidates("What causes FileError?", [hit], "m", "v") == [hit]
    assert rerank_candidates("What causes FileAccessError?", [hit], "m", "v") == []
    assert rerank_candidates("How do I read a record?", [hit], "m", "v") == [hit]
    spoken = hit._replace(passage=video._replace(text="If the first block fails, retry."))
    unrelated = hit._replace(passage=video._replace(text="This is finally ready."))
    assert rerank_candidates("How do I use a finally block?", [spoken, unrelated], "m", "v") == []
    assert rerank_candidates("How do I use an if block?", [spoken], "m", "v") == [spoken]


def test_numeric_group_rejects_unrelated_column_on_other_page(course):
    _, pdf = repo.passages(course, 1)
    rows = ["12 G7 tools", "15 G8 tools 12", "12 G9 tools"]
    hits = [Candidate(i, 6-i, pdf._replace(chunk_id=i, page_no=i, text=t))
            for i, t in enumerate(rows, 1)]
    assert [h.passage.page_no for h in displayed(hits, hits, 2, 5, "Which tools in group 12?")] == [1, 3]


def test_lecture_context_stays_in_source_and_respects_primary_gate(course):
    video, _ = repo.passages(course, 1)
    hits = [Candidate(i, 8-i, video._replace(chunk_id=i, text=text, start_sec=i*30, end_sec=i*30+40))
            for i, text in enumerate(["Buffers store bytes", "The reason for queues", "Temporary storage",
                                      "The reason buffers fill is slow output"], 1)]
    other = hits[-1]._replace(passage=hits[-1].passage._replace(source_id=99))
    ranked = hits[:3] + [other, hits[-1]]
    query = "Why do buffers fill?"
    assert displayed(hits[::-1], ranked, 8, 2, query) == []
    assert displayed(hits[::-1], ranked, 6, 1, query) == hits[:1]
    shown = displayed(hits[::-1], ranked, 6, 2, query)
    assert shown == [hits[0], hits[-1]._replace(rank=2)]
    assert displayed(hits, ranked, 6, 5, query) == hits[:1]
    assert displayed(hits[::-1], ranked, 2, 5, query) == shown
    assert displayed(hits[::-1], ranked, 6, 2, "Where are buffers?") == hits[:1]


def test_pdf_comparison_can_span_separate_identifiers(course):
    _, pdf = repo.passages(course, 1)
    hits = [Candidate(i, 6-i, pdf._replace(chunk_id=i, page_no=i, text=text))
            for i, text in enumerate(["Group A12", "Group B12"], 1)]
    combined = Candidate(3, 1, pdf._replace(chunk_id=3, page_no=3, text="A12 and B12"))
    assert displayed(hits + [combined], hits + [combined], 2, 5, "Compare A12 and B12") == hits


def test_identifier_sweep_and_search_use_the_same_decision(course, tmp_path, monkeypatch):
    from eval import run_eval

    repo.save_chunks(course, 3, [Chunk("Group B120", page_no=1), Chunk("Group B12", page_no=2)], None, 2)
    build_index(course, 1)
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    def scores(question, texts, model, version):
        if question.startswith("Where is "):
            term = question.split()[2].casefold()
            values = [3 if term in t.casefold().split() else -4 for t in texts]
        elif question.startswith("Group "):
            values = [9 if "B120" in t else 2 if "B12" in t else -4 for t in texts]
        else:
            values = [-4] * len(texts)
        return sorted(enumerate(values), key=lambda c: -c[1])
    monkeypatch.setattr(rerank, "ranked_scores", scores)
    path = tmp_path / "codes.csv"
    path.write_text("id,question,answerable,source,start_sec,end_sec,page,notes\n"
                    "1,Group B12,yes,notes.pdf,,,2,\n"
                    "2,Group B121,no,,,,,missing code\n", encoding="utf-8")
    assert run_eval.auto_calibrate(course, 1)
    automatic = run_eval.evaluate_all(course, 1, path)
    assert automatic["calibration_set"] == "auto_terms_v1"
    auto_result = automatic["results"]["D_reranked"]
    assert auto_result["not_found_accuracy"] == 1 and auto_result["false_decline_rate"] == 0
    report = run_eval.preview(course, 1, path, sweep=True)
    assert report["threshold"] == 2 and report["top_scores"] == {"1": 2, "2": None}
    assert report["not_found_accuracy"] == 1 and report["false_decline_rate"] == 0
    run_eval.apply_calibration(course, report)
    assert search(course, 1, "Group B12", "reranked")[0].passage.page_no == 2
    assert search(course, 1, "Group B121", "reranked") == []
    assert course.execute("SELECT top_score,outcome FROM search_log").fetchall() == [(2, "found"), (None, "not_found")]
    labelled = run_eval.evaluate_all(course, 1, path)
    assert labelled["calibration_set"] == "codes"
    result = labelled["results"]["D_reranked"]
    assert result["not_found_accuracy"] == 1 and result["false_decline_rate"] == 0
    assert result["citation_accuracy"] == 1
    assert result["details"]["2"]["best_score"] is None
    path.write_text("id,question,answerable,source,start_sec,end_sec,page,notes\n"
                    "1,Group B121,yes,notes.pdf,,,2,\n"
                    "2,Group B120,no,,,,,unsupported\n", encoding="utf-8")
    with pytest.raises(ValueError, match="false-decline budget"):
        run_eval.preview(course, 1, path, sweep=True)


def test_disagreement_keeps_only_shared_alternatives_in_reranker_order(course):
    video, pdf = repo.passages(course, 1)
    other = pdf._replace(chunk_id=5, page_no=3)
    extra = pdf._replace(chunk_id=6, page_no=4)
    hybrid = [Candidate(i, 1 / i, p) for i, p in enumerate([video, pdf, other, extra], 1)]
    ranked = [Candidate(i, 6 - i, p) for i, p in enumerate([other, extra, video, pdf], 1)]
    results = displayed(hybrid, ranked, 2, 3)
    assert results == [Candidate(1, 5, other), Candidate(2, 3, video)]
    assert displayed(hybrid, ranked, 4, 3) == ranked[:1]
    assert displayed(hybrid, ranked, 6, 3) == []
    assert displayed(hybrid, ranked, 5, 1) == ranked[:1]
    assert displayed([], [], 5, 3) == []


def test_split_pdf_page_can_be_supported_by_a_different_chunk(course):
    _, pdf = repo.passages(course, 1)
    first = Candidate(1, 5, pdf)
    other = Candidate(2, 3, pdf._replace(chunk_id=8, page_no=6))
    split = Candidate(2, 2, other.passage._replace(chunk_id=9))
    assert displayed([first, split], [first, other], 3, 2) == [first, other]


def test_pdf_alternatives_keep_continuations_and_new_terms(course):
    _, pdf = repo.passages(course, 1)
    rows = ["Orchid rooms", "rooms", "Orchid rooms", "Cedar rooms"]
    hits = [Candidate(i, 8-i, pdf._replace(chunk_id=i, page_no=i, text=t))
            for i, t in enumerate(rows, 1)]
    shown = displayed(hits, hits, 2, 5, "Compare Orchid and Cedar rooms")
    assert [h.passage.page_no for h in shown] == [1, 3, 4]


def test_same_lecture_disagreement_keeps_hybrid_winner_but_drops_weak_extras(course):
    video, _ = repo.passages(course, 1)
    ranked = [Candidate(i, score, video._replace(chunk_id=i, start_sec=i*30, end_sec=i*30+45))
              for i, score in enumerate([5, 1, 0], 1)]
    assert displayed(ranked[::-1], ranked, 3, 3) == [ranked[0], ranked[2]._replace(rank=2)]


def test_video_selection_deduplicates_same_interval_but_keeps_distinct_evidence(course):
    from core.search.pipeline import distinct_locations
    from eval.metrics import overlaps

    video, _ = repo.passages(course, 1)
    first = Candidate(1, 7, video)
    duplicate = Candidate(2, 6, video._replace(chunk_id=8))
    later = Candidate(3, 5, video._replace(chunk_id=9, start_sec=85, end_sec=120))
    shown = distinct_locations([first, duplicate, later], 5)
    assert shown == [first, later._replace(rank=2)]
    assert overlaps(dict(source=video.file_name, page="", start_sec=100, end_sec=110), shown[1].passage)


def test_unrelated_questions_return_no_passages_or_cloud_calls(calibrated, monkeypatch):
    from core.llm import cloud

    monkeypatch.setattr(cloud, "generate", lambda *a, **kw: pytest.fail("Cloud called"), raising=False)
    for question in ("How do birds fly?", "How do plants grow?", "How far is Mars?",
                     "How do I bake bread?", "What is a mortgage?"):
        assert search(calibrated, 1, question, "reranked") == []
    assert calibrated.execute("SELECT outcome,top_score,cloud_used FROM search_log").fetchall() == [
        ("not_found", -2, 0)] * 5
    assert not calibrated.execute("SELECT * FROM search_results").fetchall()


def test_calibration_expires_when_model_changes(calibrated, monkeypatch):
    monkeypatch.setattr(rerank, "revision", lambda model: "v2")
    with pytest.raises(ValueError, match="stale"):
        search(calibrated, 1, "number", "reranked")
    assert not calibrated.execute("SELECT * FROM search_log").fetchall()


def test_rebuilt_course_requires_fresh_sweep(calibrated):
    with calibrated:
        calibrated.execute("UPDATE chunks SET text='new text' WHERE chunk_id=1")
    build_index(calibrated, 1)
    with pytest.raises(ValueError, match="stale"):
        search(calibrated, 1, "number", "reranked")


def test_reranked_cli_decline_is_exact(calibrated, tmp_path, monkeypatch, capsys):
    from app import main

    monkeypatch.setattr(main, "DATABASE", tmp_path / "test.db")
    monkeypatch.setattr(main, "COURSES_DIR", tmp_path / "courses")
    monkeypatch.setattr(main, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr("sys.argv", ["app.main", "search", "1", "absent", "--mode", "reranked"])
    main.main()
    assert capsys.readouterr().out == "This wasn't covered in your material.\n"


def test_evaluation_scores_only_displayed_passages(calibrated, tmp_path):
    from eval.run_eval import evaluate_all

    path = tmp_path / "independent.csv"
    path.write_text("id,question,answerable,source,start_sec,end_sec,page,notes\n"
                    "1,number,yes,one.mp4,75,80,,\n"
                    "2,another,yes,one.mp4,75,80,,\n"
                    "3,absent,no,,,,,outside\n", encoding="utf-8")
    report = evaluate_all(calibrated, 1, path)
    assert report["question_set_status"] == "Authorship unverified"
    assert report["calibration_set"] == "sample"
    assert set(report["results"]) == {"A_keyword", "B_semantic", "C_hybrid", "D_reranked"}
    final = report["results"]["D_reranked"]
    assert final["details"]["2"]["candidate_hit"] == 1
    assert final["details"]["2"]["first_hit"] is None
    assert final["details"]["2"]["shown_ids"] == []
    assert final["hit_rate_at_5"] == final["mrr_at_5"] == 0.5
    assert final["details"]["1"]["shown_ids"] == [1]
    assert final["precision_at_5"] == 0.1 and final["citation_accuracy"] == 1
    assert final["false_decline_rate"] == 0.5 and final["not_found_accuracy"] == 1
    assert final["unsupported_answer_rate"] == 0
    assert report["results"]["C_hybrid"]["unsupported_answer_rate"] == 1
    assert not calibrated.execute("SELECT * FROM search_log").fetchall()


def test_evaluation_rejects_stale_calibration(calibrated, tmp_path, monkeypatch):
    from eval.run_eval import evaluate_all

    monkeypatch.setattr(rerank, "revision", lambda model: "changed")
    with pytest.raises(ValueError, match="stale"):
        evaluate_all(calibrated, 1, tmp_path / "sample.csv")


def test_evaluation_empty_and_late_hits(calibrated, tmp_path, monkeypatch):
    from eval import run_eval

    video, pdf = repo.passages(calibrated, 1)
    hits = [Candidate(i, 1, pdf) for i in range(1, 6)] + [Candidate(6, 1, video)]
    monkeypatch.setattr(run_eval, "search",
                        lambda db, course, q, mode: [] if mode == "hybrid" else hits)
    monkeypatch.setattr(rerank, "ranked_scores", lambda *args: [])
    rows = run_eval.evaluate_all(calibrated, 1, tmp_path / "sample.csv")["results"]
    assert rows["A_keyword"]["details"]["1"]["candidate_hit"] == 6
    assert all(r["mrr_at_5"] == r["hit_rate_at_5"] == 0 for r in rows.values())
    assert rows["D_reranked"]["citation_accuracy"] is None
    assert rows["D_reranked"]["details"]["1"]["best_score"] is None


def test_old_decision_calibration_requires_repair(calibrated):
    import json
    from core.search import gate

    key = "calibration:1"
    saved = json.loads(calibrated.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0])
    saved["key"].pop("decision")
    with calibrated:
        calibrated.execute("UPDATE settings SET value=? WHERE key=?", (json.dumps(saved), key))
    with pytest.raises(gate.CalibrationRequired, match="stale"):
        search(calibrated, 1, "number", "reranked")
    assert search(calibrated, 1, "number", "preview")
    assert not calibrated.execute("SELECT * FROM search_log").fetchall()


def test_day15_benchmark_resumes_without_changing_course(course, tmp_path, monkeypatch):
    from pathlib import Path
    import json
    from eval.day15_benchmark import compare

    repo.save_chunks(course, 3, [Chunk("Group B120", page_no=1), Chunk("Group B12", page_no=2)], None, 2)
    build_index(course, 1)
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    calls = []
    interrupt = True

    def scores(question, texts, model, version):
        calls.append(question)
        if interrupt and len(calls) == 3:
            raise RuntimeError("simulated interruption")
        if question.startswith("Where is "):
            term = question.split()[2].casefold()
            values = [3 if term in t.casefold().split() else -4 for t in texts]
        elif question.startswith("Group "):
            values = [9 if "B120" in t else 2 if "B12" in t else -4 for t in texts]
        else:
            values = [-4] * len(texts)
        return sorted(enumerate(values), key=lambda c: -c[1])

    monkeypatch.setattr(rerank, "ranked_scores", scores)
    path = tmp_path / "questions.csv"
    path.write_text("id,question,answerable,source,start_sec,end_sec,page,notes\n"
                    "1,Group B12,yes,notes.pdf,,,2,\n"
                    "2,Group B121,no,,,,,missing code\n", encoding="utf-8")
    db_path = Path(course.execute("PRAGMA database_list").fetchone()[2])
    index = repo.course_folder(course, 1) / "search.zip"
    before = index.read_bytes()
    with pytest.raises(RuntimeError, match="simulated interruption"):
        compare(db_path, 1, path, tmp_path / "reports")
    assert len(json.loads(next((tmp_path / "reports").glob("course-*/candidates.json")).read_text())) == 1
    interrupt = False
    calls.clear()
    report_path = compare(db_path, 1, path, tmp_path / "reports")
    assert "Group B12" not in calls
    report = json.loads(report_path.read_text(encoding="utf-8"))
    for mode in ("automatic", "labelled"):
        result = report["results"][mode]
        assert result["status"] == "ready"
        assert result["evaluation"]["citation_accuracy"] == 1
        assert result["evaluation"]["not_found_accuracy"] == 1
        assert result["evaluation"]["false_decline_rate"] == 0
    assert calls
    calls.clear()
    assert compare(db_path, 1, path, tmp_path / "reports") == report_path
    assert not calls
    assert index.read_bytes() == before
    assert not course.execute("SELECT * FROM settings WHERE key='calibration:1'").fetchall()
    assert not course.execute("SELECT * FROM search_log").fetchall()
    cache = report_path.with_name("candidates.json").read_text(encoding="utf-8")
    assert "Group B12" not in cache and "notes.pdf" not in cache
