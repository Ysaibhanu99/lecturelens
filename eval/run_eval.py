"""Compare retrieval modes or calibrate the local reranker on labelled questions."""

import argparse
from collections import Counter
from collections.abc import Callable
from contextlib import closing
import csv
from hashlib import sha256
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
from time import perf_counter

from core.db import repo
from core.search import bm25, embed, gate, rerank
from core.search.pipeline import decision_score, displayed, fingerprint, rerank_candidates, search
from core.settings import DATABASE, search_settings
from eval.metrics import citation_matches, first_hit, mrr, overlaps, summarize, threshold_sweep


def load_questions(path: Path) -> list[dict]:
    """Validate the PRD question file before running any query."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != "id question answerable source start_sec end_sec page notes".split():
            raise ValueError("Line 1: unexpected CSV header")
        rows = []
        seen = set()
        for row in reader:
            try:
                if None in row or None in row.values():
                    raise ValueError("wrong number of columns")
                number = int(row["id"])
                if number in seen or not row["question"].strip() or len(row["question"]) > 500:
                    raise ValueError("duplicate ID or invalid question")
                seen.add(number)
                if row["answerable"] == "no":
                    if not row["notes"].strip() or any(row[k] for k in ("source", "page", "start_sec", "end_sec")):
                        raise ValueError("unanswerable questions require notes and no location")
                elif row["answerable"] != "yes" or not row["source"].strip():
                    raise ValueError("expected yes with a source or no with notes")
                elif row["page"]:
                    if int(row["page"]) < 1 or row["start_sec"] or row["end_sec"]:
                        raise ValueError("invalid page location")
                else:
                    start, end = float(row["start_sec"]), float(row["end_sec"])
                    if not 0 <= start < end or not math.isfinite(end):
                        raise ValueError("invalid time range")
            except ValueError as exc:
                raise ValueError(f"Line {reader.line_num}: {exc}") from exc
            rows.append(row)
    if not any(row["answerable"] == "yes" for row in rows):
        raise ValueError("At least one answerable question is required")
    return rows


def preview(db: sqlite3.Connection, course_id: int, path: Path, *, sweep: bool = False) -> dict:
    """Score labelled locations and time every query, including negative probes."""
    return _measure(db, course_id, repo.passages(db, course_id), load_questions(path), path.stem, sweep)


def _term_probes(passages: list[repo.Passage]) -> list[dict]:
    """Pair term lookups with questions about absent topics that share vocabulary."""
    vocabulary = set()
    for p in passages:
        vocabulary.update(bm25.tokenize(p.text))
    questions = []
    used = set()
    for i in range(8):
        position = i % len(passages) if len(passages) < 8 else i * (len(passages) - 1) // 7
        p = passages[position]
        counts = Counter(t for t in bm25.tokenize(p.text) if 5 <= len(t) <= 48 and t.isalpha()
                         and t not in used)
        if not counts:
            continue
        term = max(counts, key=lambda t: (counts[t], len(t)))
        used.add(term)
        questions.append(dict(id=str(len(questions) + 1), question=f"Where is {term} mentioned?",
                              answerable="yes", source=p.file_name, page=p.page_no,
                              start_sec=p.start_sec, end_sec=p.end_sec))
    controls = {
        "tides": "What causes ocean tides to rise and fall?",
        "inflation": "How does inflation affect the price of goods?",
        "glaciers": "How do glaciers change the shape of the land?",
        "trombone": "How does a trombone player change pitch?",
        "prism": "Why does a prism split white light into different colors?",
        "volleyball": "How many players make up a volleyball team?",
        "bankruptcy": "When can a business file for bankruptcy?",
        "router": "How does a router forward data across networks?",
        "photosynthesis": "How do plants use water during photosynthesis?",
        "archaeology": "How is carbon dating used in archaeology?",
    }
    absent = [q for term, q in controls.items() if term not in vocabulary]
    absent.sort(key=lambda q: len({t for t in bm25.tokenize(q) if len(t) >= 5} & vocabulary),
                reverse=True)
    for question in absent[:5]:
        questions.append(dict(id=str(len(questions) + 1), question=question, answerable="no"))
    return questions


def auto_calibrate(db: sqlite3.Connection, course_id: int,
                   progress: Callable[[int, int], None] | None = None) -> bool:
    """Keep valid calibrations. Otherwise sweep local probes for the updated course."""
    passages = repo.passages(db, course_id)
    if not passages:
        return False
    settings = search_settings(db)
    manifest = {"course": course_id, "fingerprint": fingerprint(passages),
                "model": settings.embedding_model, "digest": embed.model_digest(settings)}
    key = gate.calibration_key(settings, rerank.revision(settings.reranker_model), manifest)
    try:
        gate.calibration(db, course_id, key)
        return True
    except gate.CalibrationRequired:
        pass
    questions = _term_probes(passages)
    positives = sum(q["answerable"] == "yes" for q in questions)
    if positives < 2 or len(questions) - positives < 4:
        return False
    report = _measure(db, course_id, passages, questions, "auto_terms_v1", True, progress)
    if report["not_found_accuracy"] <= report["false_decline_rate"]:
        return False
    with repo.course_lock(repo.course_folder(db, course_id)):
        if report["key"] != key or fingerprint(repo.passages(db, course_id)) != manifest["fingerprint"]:
            return False
        apply_calibration(db, report)
    return True


def _measure(db: sqlite3.Connection, course_id: int, passages: list[repo.Passage],
             questions: list[dict], name: str, sweep: bool,
             progress: Callable[[int, int], None] | None = None) -> dict:
    labelled = [q for q in questions if q["answerable"] == "yes"]
    for row in labelled:
        if not any(overlaps(row, passage) for passage in passages):
            raise ValueError(f"Question {row['id']} has no matching location in this course")
    settings = search_settings(db)
    if min(settings.retrieval_depth, settings.rerank_depth) < 5:
        raise ValueError("The top-five preview requires both candidate depths >= 5")
    report = {
        "configuration": "Day 5 retrieval preview, unreviewed development set",
        "course_id": course_id, "passages": len(passages), "question_set": name,
        "embedding": settings.embedding_model, "digest": embed.model_digest(settings),
        "keyword_model": "BM25L", "retrieval_depth": settings.retrieval_depth,
        "fusion": "RRF", "rrf_k": settings.rrf_k, "hybrid_depth": settings.rerank_depth,
        "reranker": None, "threshold": None, "answerable": len(labelled),
        "unanswerable": len(questions) - len(labelled),
    }
    if sweep:
        if not report["unanswerable"]:
            raise ValueError("Calibration requires unanswerable questions")
        if settings.top_k != 5:
            raise ValueError("The top-five calibration report requires top_k = 5")
        version = rerank.revision(settings.reranker_model)
        manifest = {"course": course_id, "fingerprint": fingerprint(passages),
                    "model": settings.embedding_model, "digest": report["digest"]}
        report.update(configuration="Day 15 development sweep, measured on calibration data",
                      reranker=settings.reranker_model, revision=version, top_k=settings.top_k,
                      date=datetime.now(timezone.utc).isoformat(),
                      key=gate.calibration_key(settings, version, manifest))
        scores, candidates_by_id = {}, {}
    for mode in (("hybrid",) if sweep else ("keyword", "semantic", "hybrid")):
        ranks, durations = {}, []
        reranked, total_times = {}, []
        for row in questions:
            start = perf_counter()
            candidates = search(db, course_id, row["question"], mode)
            durations.append(perf_counter() - start)
            if row["answerable"] == "yes":
                ranks[row["id"]] = first_hit(row, candidates)
            if sweep:
                ranked = rerank_candidates(row["question"], candidates, settings.reranker_model, version)
                total_times.append(perf_counter() - start)
                scores[row["id"]] = decision_score(ranked, row["question"])
                if progress:
                    progress(len(scores), len(questions))
                if row["answerable"] == "yes":
                    reranked[row["id"]] = first_hit(row, ranked)
                    candidates_by_id[row["id"]] = (candidates, ranked)
        hits = [int(q) for q, rank in ranks.items() if rank is not None and rank <= 5]
        report[mode] = {
            "overlap_at_5": len(hits) / len(labelled), "hit_ids": hits,
            "first_hit_ranks": ranks, "mrr": mrr(list(ranks.values())),
            "mrr_at_5": mrr([r if r is not None and r <= 5 else None for r in ranks.values()]),
            "p95_seconds": sorted(durations)[math.ceil(len(durations) * 0.95) - 1],
        }
    if sweep:
        if (fingerprint(repo.passages(db, course_id)) != manifest["fingerprint"]
                or settings != search_settings(db) or version != rerank.revision(settings.reranker_model)
                or embed.model_digest(settings) != report["digest"]):
            raise ValueError("Course or models changed during calibration. Repeat the sweep.")
        rows = threshold_sweep([scores[i] for i in reranked],
                               [s for i, s in scores.items() if i not in reranked])
        # Respect the PRD false-decline budget, then maximize unsupported questions declined.
        feasible = [r for r in rows if r["false_decline_rate"] <= 0.15]
        if not feasible:
            raise ValueError("No threshold meets the false-decline budget")
        chosen = max(feasible, key=lambda r: (r["not_found_accuracy"], -r["false_decline_rate"]))
        cutoff = chosen["threshold"]
        declined = [i for i, s in scores.items() if not gate.accepts(s, cutoff)]
        shown = {q["id"]: first_hit(q, displayed(*candidates_by_id[q["id"]], cutoff,
                                                settings.top_k, q["question"]))
                 for q in labelled}
        report.update(chosen, sweep=rows, top_scores=scores, declined_ids=declined,
                      reranked_first_hit_ranks=reranked, displayed_first_hit_ranks=shown,
                      overlap_at_5=sum(bool(r) for r in shown.values()) / len(shown),
                      mrr_at_5=mrr(list(shown.values())),
                      p95_seconds=sorted(total_times)[math.ceil(len(total_times) * 0.95) - 1])
    return report


def apply_calibration(db: sqlite3.Connection, report: dict) -> None:
    """Store the selected operating point separately from the full sweep."""
    calibration = {k: report[k] for k in ("key", "date", "question_set", "threshold")}
    with db:
        db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)",
                   (f"calibration:{report['course_id']}", json.dumps(calibration, allow_nan=False)))


def evaluate_all(db: sqlite3.Connection, course_id: int, path: Path) -> dict:
    """Compare the first five displayed results without adding to student history."""
    questions = load_questions(path)
    settings = search_settings(db)
    if settings.top_k != 5 or min(settings.retrieval_depth, settings.rerank_depth) < 5:
        raise ValueError("A-D comparison requires top_k = 5 and both candidate depths >= 5")
    passages = repo.passages(db, course_id)
    for row in questions:
        if row["answerable"] == "yes" and not any(overlaps(row, p) for p in passages):
            raise ValueError(f"Question {row['id']} has no matching location in this course")
    version = rerank.revision(settings.reranker_model)
    manifest = {"course": course_id, "fingerprint": fingerprint(passages),
                "model": settings.embedding_model, "digest": embed.model_digest(settings)}
    key = gate.calibration_key(settings, version, manifest)
    saved = gate.calibration(db, course_id, key)
    cutoff = saved["threshold"]
    results = {}
    for name, mode in (("A_keyword", "keyword"), ("B_semantic", "semantic"),
                       ("C_hybrid", "hybrid"), ("D_reranked", "reranked")):
        details, timings = {}, []
        for row in questions:
            question = row["question"]
            started = perf_counter()
            ranked = search(db, course_id, question, "hybrid" if mode == "reranked" else mode)
            if mode == "reranked":
                hybrid = ranked
                ranked = rerank_candidates(question, hybrid, settings.reranker_model, version)
                shown = displayed(hybrid, ranked, cutoff, settings.top_k, question)
                best = decision_score(ranked, question)
            else:
                shown = ranked[:5]
                best = ranked[0].score if ranked else None
            timings.append(perf_counter() - started)
            answerable = row["answerable"] == "yes"
            details[row["id"]] = {
                "answerable": answerable,
                "ranked_ids": [c.passage.chunk_id for c in ranked],
                "shown_ids": [c.passage.chunk_id for c in shown],
                "best_score": best,
                "candidate_hit": first_hit(row, ranked) if answerable else None,
                "first_hit": first_hit(row, shown) if answerable else None,
                "matches": sum(overlaps(row, c.passage) for c in shown) if answerable else 0,
                "citations": sum(citation_matches(row, c.passage) for c in shown),
            }
        results[name] = {**summarize(details, timings), "details": details}
    if (fingerprint(repo.passages(db, course_id)) != manifest["fingerprint"]
            or settings != search_settings(db) or version != rerank.revision(settings.reranker_model)
            or embed.model_digest(settings) != manifest["digest"]
            or saved != gate.calibration(db, course_id, key)):
        raise ValueError("Course, models or calibration changed. Repeat the comparison.")
    positives = sum(q["answerable"] == "yes" for q in questions)
    draft = any("ai draft" in q["notes"].casefold() for q in questions)
    return {
        "configuration": "Day 15 development A-D, D uses exact PDF identifier decisions and filtered secondary citations",
        "course_id": course_id, "question_set": path.stem,
        "question_digest": sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest(),
        "question_set_status": "AI-drafted development set" if draft else "Authorship unverified",
        "questions": len(questions), "answerable": positives, "unanswerable": len(questions) - positives,
        "embedding": settings.embedding_model, "keyword_model": "BM25L", "fusion": "RRF",
        "reranker": settings.reranker_model, "reranker_revision": version, "threshold": cutoff,
        "calibration_set": saved["question_set"], "calibration_date": saved["date"],
        "settings": key, "top_k": settings.top_k, "passages": len(passages), "results": results,
    }


def print_comparison(report: dict) -> None:
    """Print comparable metrics and identify the exact calibration."""
    print(report["question_set"], report["question_set_status"], "calibrated on", report["calibration_set"])
    print(report["keyword_model"], report["embedding"], report["reranker"], "D cutoff", report["threshold"])
    print("Mode           Hit@5   MRR@5    P@5   Cite  Decline  False Unsupported  P50(s)  P95(s)  P99(s)")
    for name, row in report["results"].items():
        values = ("hit_rate_at_5", "mrr_at_5", "precision_at_5", "citation_accuracy",
                  "not_found_accuracy", "false_decline_rate", "unsupported_answer_rate",
                  "p50_seconds", "p95_seconds", "p99_seconds")
        print(f"{name:12}", " ".join(f"{row[k]:7.3f}" if row[k] is not None else "    N/A"
                                     for k in values))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--course", type=int, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--sweep", action="store_true", help="compare hybrid and reranked results")
    parser.add_argument("--apply", action="store_true", help="save the sweep threshold for this course")
    modes.add_argument("--all", action="store_true", help="run configurations A-D")
    args = parser.parse_args()
    if args.apply and not args.sweep:
        parser.error("--apply requires --sweep")
    try:
        with closing(repo.connect(DATABASE)) as connection:
            result = (evaluate_all(connection, args.course, args.questions) if args.all
                      else preview(connection, args.course, args.questions, sweep=args.sweep))
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        prefix = "day15-dev" if args.all else ("sweep" if args.sweep else "preview")
        output = Path(__file__).parent / "results" / f"{prefix}-{stamp}.json"
        output.parent.mkdir(exist_ok=True)
        with output.open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, allow_nan=False)
        if args.apply:
            with closing(repo.connect(DATABASE)) as connection:
                apply_calibration(connection, result)
            print("Saved development calibration for course", args.course)
        if args.all:
            print_comparison(result)
        else:
            print(json.dumps(result, indent=2))
        print(output)
    except (OSError, ValueError, sqlite3.Error, ImportError) as exc:
        parser.exit(1, f"{exc}\n")
