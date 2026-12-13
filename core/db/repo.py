"""SQLite connections for LectureLens."""

import sqlite3
from pathlib import Path


def connect(path: Path) -> sqlite3.Connection:
    """Open a course database, installing the initial schema on first use."""
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
            schema = Path(__file__).with_name("schema.sql")
            db.executescript(schema.read_text(encoding="utf-8"))
        return db
    except Exception:
        db.close()
        raise
