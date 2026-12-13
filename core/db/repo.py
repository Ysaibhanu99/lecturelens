"""SQLite connections for LectureLens."""

import shutil
import sqlite3
from pathlib import Path
from uuid import uuid4

from filelock import FileLock

from core.ingest.chunker import Chunk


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


def create_course(db: sqlite3.Connection, name: str) -> int:
    """Create a named course without creating any sample records."""
    if not name.strip():
        raise ValueError("Course name is required")
    with db:
        return db.execute("INSERT INTO courses(name) VALUES (?)", (name.strip(),)).lastrowid


def rename_course(db: sqlite3.Connection, course_id: int, name: str) -> None:
    """Rename a course without changing its storage path."""
    if not name.strip():
        raise ValueError("Course name is required")
    with db:
        if not db.execute("UPDATE courses SET name=? WHERE course_id=?",
                          (name.strip(), course_id)).rowcount:
            raise ValueError("Unknown course")


def course_folder(db: sqlite3.Connection, course_id: int) -> Path:
    """Derive paths from the stored numeric ID, never a user-supplied name."""
    row = db.execute("SELECT course_id FROM courses WHERE course_id=?", (course_id,)).fetchone()
    if not row:
        raise ValueError("Unknown course")
    root = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent / "courses"
    folder = root / str(row[0])
    if folder.resolve() != folder:
        raise ValueError("Unsafe course storage path")
    return folder


def course_lock(folder: Path) -> FileLock:
    """Serialize file changes across CLI processes, including recovery after a crash."""
    return FileLock(folder.with_suffix(".lock"), timeout=0)


def delete_course(db: sqlite3.Connection, course_id: int, *, confirmed: bool) -> None:
    """Remove only managed copies and course records after explicit confirmation."""
    if not confirmed:
        raise ValueError("Course deletion requires confirmation")
    folder = course_folder(db, course_id)
    with course_lock(folder):
        retired = folder.with_name(f".del-{uuid4().hex[:12]}")
        moved = False
        try:
            with db:
                db.execute("DELETE FROM courses WHERE course_id=?", (course_id,))
                if folder.exists():
                    folder.rename(retired)
                    moved = True
        except sqlite3.Error:
            if moved:
                retired.rename(folder)
            raise
        if moved:
            shutil.rmtree(retired)


def save_chunks(db: sqlite3.Connection, source_id: int, chunks: list[Chunk],
                duration: float | None, page_count: int | None) -> None:
    """Commit complete chunks and the ready state in a single transaction."""
    if not chunks:
        raise ValueError("Cannot finish an empty import")
    with db:
        db.execute("DELETE FROM chunks WHERE source_id=?", (source_id,))
        db.executemany(
            """INSERT INTO chunks(source_id, text, start_sec, end_sec, page_no)
               VALUES (?, ?, ?, ?, ?)""",
            ((source_id, c.text, c.start_sec, c.end_sec, c.page_no) for c in chunks),
        )
        db.execute(
            """UPDATE sources SET status='ready', progress=1, duration_sec=?, page_count=?,
               error_message=NULL WHERE source_id=?""",
            (duration, page_count, source_id),
        )
