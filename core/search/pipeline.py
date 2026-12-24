"""Course-scoped retrieval previews and calibrated reranked searches."""

from collections.abc import Callable
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile

import numpy as np

from core.db import repo
from core.search import SearchSetupError, bm25, embed, fusion, gate, rerank
from core.settings import search_settings


class Candidate(NamedTuple):
    rank: int
    score: float
    passage: repo.Passage


def fingerprint(rows: list[repo.Passage]) -> str:
    """Identify the ordered passages used by both indexes and calibration."""
    return sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()


def build_index(db: sqlite3.Connection, course_id: int,
                progress: Callable[[int, int], None] | None = None) -> int:
    """Build both indexes from ready SQLite chunks and publish them together."""
    import faiss

    folder = repo.course_folder(db, course_id)
    settings = search_settings(db)
    with repo.course_lock(folder):
        rows = repo.passages(db, course_id)
        if not rows:
            raise ValueError("No ready passages in this course")
        digest = embed.model_digest(settings)
        texts = [row.text for row in rows]
        index = faiss.IndexFlatIP(settings.dimensions)
        for start in range(0, len(rows), settings.batch_size):
            index.add(embed.embed(texts[start:start + settings.batch_size], settings))
            if progress:
                progress(index.ntotal, len(rows))
        if digest != embed.model_digest(settings):
            raise ValueError("Embedding model changed during indexing. Retry the build.")
        metadata = {"course": course_id, "fingerprint": fingerprint(rows),
                    "model": settings.embedding_model, "digest": digest}
        folder.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=folder, delete=False) as temp:
            tmp = Path(temp.name)
        try:
            with ZipFile(tmp, "w") as bundle:
                bundle.writestr("manifest.json", json.dumps(metadata))
                bundle.writestr("vectors.faiss", faiss.serialize_index(index).tobytes())
                bundle.writestr("bm25.json", json.dumps(bm25.build_postings(texts)))
            with db:
                db.executemany("UPDATE chunks SET index_pos=? WHERE chunk_id=?",
                               ((i, row.chunk_id) for i, row in enumerate(rows)))
                tmp.replace(folder / "search.zip")
        finally:
            tmp.unlink(missing_ok=True)
        return index.ntotal


def index_status(db: sqlite3.Connection, course_id: int, digest: str | None) -> dict:
    """Check the stored index and calibration without embedding a question."""
    rows = repo.passages(db, course_id)
    settings = search_settings(db)
    info = {"passages": len(rows), "indexed": 0, "calibration": "No material" if not rows else "Rebuild needed"}
    if not rows:
        return info
    path = repo.course_folder(db, course_id) / "search.zip"
    if path.resolve() != path:
        return info
    try:
        with ZipFile(path) as bundle:
            meta = json.loads(bundle.read("manifest.json"))
        if (meta["course"] != course_id or meta["fingerprint"] != fingerprint(rows)
                or meta["model"] != settings.embedding_model or (digest and meta["digest"] != digest)):
            return info
        info["indexed"] = len(rows)
        version = rerank.revision(settings.reranker_model)
        saved = gate.calibration(db, course_id, gate.calibration_key(settings, version, meta))
        info["calibration"] = "Automatic" if saved["question_set"] == "auto_terms_v1" else "Labelled"
    except gate.CalibrationRequired:
        info["calibration"] = "Preview only"
    except SearchSetupError:
        info["calibration"] = "Reranker unavailable"
    except (BadZipFile, OSError, KeyError, TypeError, ValueError):
        pass
    return info


def rerank_candidates(question: str, candidates: list[Candidate], model: str,
                      version: str) -> list[Candidate]:
    """Keep the full ranked list for evaluating the gate before display limits."""
    scores = rerank.ranked_scores(question, [c.passage.text for c in candidates], model, version)
    return [Candidate(rank, score, candidates[i].passage)
            for rank, (i, score) in enumerate(scores, 1)]


def location(p: repo.Passage) -> tuple:
    return (p.source_id, p.page_no) if p.page_no is not None else (p.source_id, p.start_sec, p.end_sec)


def distinct_locations(candidates: list[Candidate], limit: int) -> list[Candidate]:
    """Count each PDF page or exact video interval once."""
    seen = set()
    shown = []
    for candidate in candidates:
        place = location(candidate.passage)
        if place in seen:
            continue
        seen.add(place)
        shown.append(candidate._replace(rank=len(shown) + 1))
        if len(shown) == limit:
            break
    return shown


def identifier_matches(ranked: list[Candidate], question: str) -> list[Candidate] | None:
    """For PDF lookups, prefer exact codes over a high-scoring partial match."""
    if not ranked or ranked[0].passage.page_no is None:
        return None
    codes = {t for t in bm25.tokenize(question) if t.isalnum() and not t.isalpha() and not t.isdigit()}
    # shortcut: enforce only a single letter-number label; multi-code and semantic formula questions
    # use ordinary selection until evidence spanning codes can be calibrated separately.
    if len(codes) != 1 or not next(iter(codes)).rstrip("0123456789").isalpha():
        return None
    exact = []
    for c in ranked:
        if c.passage.page_no is None:
            continue
        tokens = bm25.tokenize(c.passage.text)
        # Allow identifiers written with a space between letters and digits, without prefix matches.
        spaced = {a + b for a, b in zip(tokens, tokens[1:]) if a.isalpha() and b.isdigit()}
        if codes <= set(tokens) | spaced:
            exact.append(c)
    return exact


def decision_score(ranked: list[Candidate], question: str) -> float | None:
    """Calibrate against the first eligible candidate, not an unrelated higher score."""
    exact = identifier_matches(ranked, question)
    eligible = ranked if exact is None else exact
    return eligible[0].score if eligible else None


def displayed(hybrid: list[Candidate], ranked: list[Candidate], cutoff: float | None,
              limit: int, question: str = "") -> list[Candidate]:
    """Select corroborated pages. Only unlogged workspace previews omit the gate."""
    if not ranked:
        return []
    exact = identifier_matches(ranked, question)
    if exact is not None:
        return distinct_locations([c for c in exact if cutoff is None or gate.accepts(c.score, cutoff)], limit)
    if cutoff is not None and not gate.accepts(ranked[0].score, cutoff):
        return []
    first = ranked[0].passage
    query_terms = set(bm25.tokenize(question))
    terms = query_terms - set(("a an the is are was were be been do does did what which who where when why how "
                               "can could should would will in on at to for of from with by it its as and or").split())
    leading_terms = terms.intersection(bm25.tokenize(first.text)) if first.page_no is not None else set()
    compound = bool(query_terms & {"and", "compare", "versus", "both", "difference"})

    disagree = location(first) != location(hybrid[0].passage)
    supported = {location(c.passage) for c in distinct_locations(hybrid, limit)}
    shown = ranked[:1]
    for candidate in distinct_locations(ranked, limit)[1:]:
        p = candidate.passage
        if location(p) not in supported:
            continue
        # Preserve the hybrid winner when both rankings place it in the same lecture's top five.
        alternate = (p.page_no is None and p.source_id == first.source_id
                     and location(p) == location(hybrid[0].passage))
        if not alternate and cutoff is not None and not gate.accepts(candidate.score, cutoff):
            continue
        if p.page_no is not None and first.page_no is not None:
            coverage = terms.intersection(bm25.tokenize(p.text))
            if terms and (not coverage or coverage < leading_terms or
                          (leading_terms and not coverage & leading_terms and not compound)):
                continue
        if (p.page_no is None or p.source_id != first.source_id) and not disagree:
            continue
        shown.append(candidate._replace(rank=len(shown) + 1))
    return shown


def search(db: sqlite3.Connection, course_id: int, question: str, mode: str,
           use_cloud: bool = False) -> list[Candidate]:
    """Log only final reranked outcomes. Other modes preview raw candidates."""
    if not question.strip() or len(question) > 500:
        raise ValueError("Question must contain 1 to 500 characters")
    if mode not in ("keyword", "semantic", "hybrid", "reranked", "preview"):
        raise ValueError("Choose keyword, semantic, hybrid, reranked or preview mode")
    folder = repo.course_folder(db, course_id)
    settings = search_settings(db)
    with repo.course_lock(folder):
        rows = repo.passages(db, course_id)
        path = folder / "search.zip"
        rebuild = f"Run python -m app.main index {course_id} to rebuild the course index."
        if not rows:
            raise SearchSetupError("Import course material before searching. " + rebuild)
        if not path.is_file() or path.resolve() != path:
            raise SearchSetupError(rebuild)
        try:
            with ZipFile(path) as bundle:
                meta = json.loads(bundle.read("manifest.json"))
                if meta["course"] != course_id or meta["fingerprint"] != fingerprint(rows):
                    raise SearchSetupError("The course has changed. " + rebuild)
                keyword, semantic = [], []
                if mode != "semantic":
                    postings = json.loads(bundle.read("bm25.json"))
                    keyword = bm25.keyword_scores(postings, question, settings.retrieval_depth)
                if mode != "keyword":
                    if (meta["model"] != settings.embedding_model or
                            meta["digest"] != embed.model_digest(settings)):
                        raise SearchSetupError("The embedding model has changed. " + rebuild)
                    if mode in ("reranked", "preview"):
                        version = rerank.revision(settings.reranker_model)
                        cutoff = None
                        if mode == "reranked":
                            cutoff = gate.threshold(db, course_id, gate.calibration_key(settings, version, meta))
                    semantic = embed.semantic_scores(bundle.read("vectors.faiss"), question,
                                                     len(rows), settings)
                for i, score in keyword + semantic:
                    if type(i) is not int or not 0 <= i < len(rows) or not np.isfinite(score):
                        raise SearchSetupError("Damaged search index. " + rebuild)
        except (BadZipFile, KeyError, json.JSONDecodeError, RuntimeError, TypeError) as error:
            raise SearchSetupError("Damaged search index. " + rebuild) from error
        if mode in ("hybrid", "reranked", "preview"):
            scores = fusion.rrf(keyword, semantic, settings.rrf_k, settings.rerank_depth)
        else:
            scores = keyword if mode == "keyword" else semantic
        candidates = [Candidate(rank, float(score), rows[i])
                      for rank, (i, score) in enumerate(scores, 1)]
        if mode not in ("reranked", "preview"):
            return candidates
        ranked = rerank_candidates(question, candidates, settings.reranker_model, version)
        results = displayed(candidates, ranked, cutoff, settings.top_k, question)
        if mode == "preview":
            return results
        best = decision_score(ranked, question)
        repo.log_search(db, course_id, question, best, settings.embedding_model,
                        settings.reranker_model, cutoff,
                        [(c.passage.chunk_id, c.score) for c in results], use_cloud)
        return results
