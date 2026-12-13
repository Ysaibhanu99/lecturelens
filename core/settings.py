"""Development storage paths, independent of the shell's working directory."""

from dataclasses import dataclass, fields
from pathlib import Path
import sqlite3

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATABASE = DATA_DIR / "lecturelens.db"
COURSES_DIR = DATA_DIR / "courses"
MODELS_DIR = DATA_DIR / "models"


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
        if self.whisper_model not in ("tiny", "tiny.en", "base", "base.en", "small", "small.en"):
            raise ValueError("Unsupported Whisper model size")


def import_settings(db: sqlite3.Connection) -> ImportSettings:
    """Read only ingestion settings, leaving unrelated keys untouched."""
    values = dict(db.execute("SELECT key, value FROM settings"))
    return ImportSettings(**{
        f.name: f.type(values[f.name]) for f in fields(ImportSettings) if f.name in values
    })
