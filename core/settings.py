"""Project-relative storage and validated database settings."""

from dataclasses import dataclass, fields
from pathlib import Path
import sqlite3

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATABASE = DATA_DIR / "lecturelens.db"
COURSES_DIR = DATA_DIR / "courses"
MODELS_DIR = DATA_DIR / "models"
WHISPER_MODELS = ("base",)


@dataclass(frozen=True)
class SearchSettings:
    """Candidate retrieval, rank fusion and preview limits."""

    embedding_model: str = "Xenova/bge-m3-int8"
    dimensions: int = 1024
    retrieval_depth: int = 20
    batch_size: int = 4
    rrf_k: int = 60
    rerank_depth: int = 20
    top_k: int = 5
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    def __post_init__(self):
        if min(self.dimensions, self.retrieval_depth, self.batch_size,
               self.rrf_k, self.rerank_depth, self.top_k) < 1:
            raise ValueError("Search dimensions, depths, batch size and RRF k must be positive")
        if self.top_k > self.rerank_depth:
            raise ValueError("top_k cannot exceed rerank_depth")


@dataclass(frozen=True)
class ImportSettings:
    """English CPU import defaults, overridable through the settings table."""

    whisper_model: str = "base"
    min_seconds: int = 30
    max_seconds: int = 60
    overlap_seconds: int = 10
    min_chars: int = 20
    max_chars: int = 2000

    def __post_init__(self):
        if not (0 <= self.overlap_seconds < self.min_seconds <= self.max_seconds):
            raise ValueError("Require 0 <= overlap < minimum <= maximum seconds")
        if not (0 < self.min_chars <= self.max_chars):
            raise ValueError("Invalid PDF character limits")
        if self.whisper_model not in WHISPER_MODELS:
            raise ValueError("Unsupported Whisper model size")


def _overrides(db: sqlite3.Connection, group: type) -> dict:
    values = dict(db.execute("SELECT key, value FROM settings"))
    return {f.name: f.type(values[f.name]) for f in fields(group) if f.name in values}


def import_settings(db: sqlite3.Connection) -> ImportSettings:
    """Read only ingestion settings, leaving unrelated keys untouched."""
    values = _overrides(db, ImportSettings)
    if values.get("whisper_model", "base") not in WHISPER_MODELS:
        values.pop("whisper_model")
    return ImportSettings(**values)


def search_settings(db: sqlite3.Connection) -> SearchSettings:
    """Read course search defaults from local settings."""
    values = _overrides(db, SearchSettings)
    if values.get("embedding_model") == "qllama/bge-m3:latest":
        del values["embedding_model"]
    return SearchSettings(**values)
