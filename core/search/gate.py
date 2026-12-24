"""Decline weak evidence before returning passages or generating an answer."""

import json
from math import isfinite
import sqlite3

from core.search import SearchSetupError
from core.settings import SearchSettings

NOT_FOUND = "This wasn't covered in your material."


class CalibrationRequired(SearchSetupError):
    """The index is usable for preview, but there is no valid score cutoff."""


def accepts(best: float | None, threshold: float) -> bool:
    """The boundary itself counts as a match."""
    if not isfinite(threshold) or (best is not None and not isfinite(best)):
        raise ValueError("Scores and threshold must be finite")
    return best is not None and best >= threshold


def calibration_key(settings: SearchSettings, version: str, manifest: dict) -> dict:
    """Invalidate the threshold when the corpus, model, retrieval settings or decision rule change."""
    return {"reranker": settings.reranker_model, "revision": version,
            "preprocessing": "split_identifiers", "decision": "pdf_exact_identifier_v1",
            "index": manifest, "retrieval_depth": settings.retrieval_depth,
            "rrf_k": settings.rrf_k, "rerank_depth": settings.rerank_depth}


def calibration(db: sqlite3.Connection, course_id: int, key: dict) -> dict:
    """Require a saved sweep for this course and model snapshot."""
    row = db.execute("SELECT value FROM settings WHERE key=?",
                     (f"calibration:{course_id}",)).fetchone()
    saved = json.loads(row[0]) if row else {}
    if (not isinstance(saved, dict) or saved.get("key") != key or not saved.get("date")
            or not saved.get("question_set") or type(saved.get("threshold")) not in (int, float)
            or not isfinite(saved["threshold"])):
        raise CalibrationRequired("Missing or stale calibration. Run eval.run_eval with --sweep --apply.")
    return saved


def threshold(db: sqlite3.Connection, course_id: int, key: dict) -> float:
    """Read only the cutoff from a validated calibration."""
    return calibration(db, course_id, key)["threshold"]
