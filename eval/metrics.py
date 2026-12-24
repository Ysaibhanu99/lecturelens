"""Location matching and ranking quality for retrieval previews."""

import math

from core.db.repo import Passage
from core.search.gate import accepts
from core.search.pipeline import Candidate


def overlaps(row: dict, passage: Passage) -> bool:
    """Match the labelled file and page or intersecting time interval."""
    if row["source"] != passage.file_name:
        return False
    if row["page"]:
        return passage.page_no == int(row["page"])
    return (passage.start_sec is not None and passage.start_sec < float(row["end_sec"])
            and passage.end_sec > float(row["start_sec"]))


def first_hit(row: dict, candidates: list[Candidate]) -> int | None:
    """Find the first matching location in the retained candidate list."""
    return next((c.rank for c in candidates if overlaps(row, c.passage)), None)


def mrr(ranks: list[int | None]) -> float:
    """Average reciprocal rank across answerable queries, counting misses as zero."""
    return sum(1 / rank for rank in ranks if rank is not None) / len(ranks)


def threshold_sweep(positive: list[float | None], negative: list[float | None]) -> list[dict]:
    """Test every distinct decision split over eligible scores; missing scores always decline."""
    if not positive or not negative:
        raise ValueError("Calibration requires both answerable and unanswerable questions")
    scores = sorted({score for score in positive + negative if score is not None})
    if not scores:
        raise ValueError("Calibration has no eligible candidate scores")
    cutoffs = [scores[0]]
    for low, high in zip(scores, scores[1:]):
        middle = low / 2 + high / 2
        cutoffs.append(middle if middle > low else high)
    cutoffs.append(math.nextafter(scores[-1], math.inf))
    return [{
        "threshold": t,
        "not_found_accuracy": sum(not accepts(s, t) for s in negative) / len(negative),
        "false_decline_rate": sum(not accepts(s, t) for s in positive) / len(positive),
    } for t in cutoffs]


def choose_threshold(positive: list[float | None], negative: list[float | None]) -> tuple[dict, list[dict]]:
    """Use the same false-decline budget for development and automatic calibration."""
    rows = threshold_sweep(positive, negative)
    feasible = [r for r in rows if r["false_decline_rate"] <= 0.15]
    if not feasible:
        raise ValueError("No threshold meets the false-decline budget")
    chosen = max(feasible, key=lambda r: (r["not_found_accuracy"], -r["false_decline_rate"]))
    return chosen, rows


def citation_matches(row: dict, passage: Passage) -> bool:
    """Use the PRD's 30-second start-time tolerance only for video citations."""
    if row["answerable"] != "yes" or row["source"] != passage.file_name:
        return False
    if row["page"]:
        return overlaps(row, passage)
    return passage.start_sec is not None and (
        overlaps(row, passage) or
        float(row["start_sec"]) - 30 <= passage.start_sec <= float(row["end_sec"]) + 30
    )


def summarize(details: dict, timings: list[float]) -> dict:
    """Use five slots per answerable question and count declined queries as misses."""
    positive = [d for d in details.values() if d["answerable"]]
    negative = [d for d in details.values() if not d["answerable"]]
    ranks = [d["first_hit"] for d in positive]
    shown = sum(len(d["shown_ids"]) for d in details.values())
    declined = sum(not d["shown_ids"] for d in negative)
    times = sorted(timings)
    return {
        "hit_rate_at_5": sum(r is not None for r in ranks) / len(positive),
        "mrr_at_5": mrr(ranks),
        "precision_at_5": sum(d["matches"] for d in positive) / (5 * len(positive)),
        "citation_accuracy": sum(d["citations"] for d in details.values()) / shown if shown else None,
        "not_found_accuracy": declined / len(negative) if negative else None,
        "false_decline_rate": sum(not d["shown_ids"] for d in positive) / len(positive),
        "unsupported_answer_rate": (len(negative) - declined) / len(negative) if negative else None,
        **{f"p{p}_seconds": times[math.ceil(len(times) * p / 100) - 1] for p in (50, 95, 99)},
    }
