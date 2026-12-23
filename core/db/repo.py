"""SQLite connections for LectureLens."""

import shutil
import sqlite3
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

from filelock import FileLock

from core.ingest.chunker import Chunk


class Passage(NamedTuple):
    chunk_id: int
    source_id: int
    file_name: str
    source_type: str
    text: str
    start_sec: float | None
    end_sec: float | None
    page_no: int | None


def passages(db: sqlite3.Connection, course_id: int) -> list[Passage]:
    """Keep one deterministic order for both indexes and all citation lookups."""
    rows = db.execute(
        """SELECT c.chunk_id, s.source_id, s.file_name, s.type, c.text,
                  c.start_sec, c.end_sec, c.page_no
           FROM chunks c JOIN sources s USING (source_id)
           WHERE s.course_id=? AND s.status='ready' ORDER BY c.chunk_id""",
        (course_id,),
    )
    return [Passage(*row) for row in rows]


def connect(path: Path) -> sqlite3.Connection:
    """Open a course database, installing the initial schema on first use."""
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            schema = Path(__file__).with_name("schema.sql")
            db.executescript(schema.read_text(encoding="utf-8"))
        elif version == 1:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("PRAGMA user_version").fetchone()[0] == 1:
                    db.execute("ALTER TABLE search_log ADD COLUMN embedding_model TEXT")
                    db.execute("PRAGMA user_version = 2")
        return db
    except Exception:
        db.close()
        raise


def log_search(db: sqlite3.Connection, course_id: int, question: str, best: float | None,
               embedding: str, reranker: str, threshold: float,
               results: list[tuple[int, float]], use_cloud: bool = False) -> None:
    """Commit a decision and its displayed chunk IDs together."""
    with db:
        search_id = db.execute(
            """INSERT INTO search_log(course_id, query_text, top_score, outcome,
                                      embedding_model, reranker_model, threshold, cloud_used)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (course_id, question, best, "found" if results else "not_found",
             embedding, reranker, threshold, use_cloud and bool(results)),
        ).lastrowid
        db.executemany(
            "INSERT INTO search_results(search_id, chunk_id, rank, score) VALUES (?, ?, ?, ?)",
            ((search_id, chunk, rank, score) for rank, (chunk, score) in enumerate(results, 1)),
        )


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
                db.execute("DELETE FROM settings WHERE key=?", (f"calibration:{course_id}",))
                if folder.exists():
                    folder.rename(retired)
                    moved = True
        except sqlite3.Error:
            if moved:
                retired.rename(folder)
            raise
        if moved:
            shutil.rmtree(retired)


def unused_paths(folder: Path) -> list[Path]:
    """Temporary files and retired folders left by interrupted work."""
    if not folder.is_dir():
        return []
    retired = [p for p in folder.iterdir() if p.is_dir() and p.name.startswith(".del-")]
    temps = [p for p in folder.rglob("*")
             if p.is_file() and p.name.endswith((".partial", ".partial.mp4", ".tmp"))
             and not any(r in p.parents for r in retired)]
    return sorted(retired + temps)


def remove_unused(folder: Path) -> int:
    """Remove only temporary leftovers; keep originals, indexes and resume parts."""
    with course_lock(folder):
        paths = unused_paths(folder)
        for path in paths:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        return len(paths)


def remove_source(db: sqlite3.Connection, course_id: int, source_id: int, *, confirmed: bool) -> None:
    """Retire the managed copy and index together, restoring both on rollback."""
    if not confirmed:
        raise ValueError("Source removal requires confirmation")
    course = course_folder(db, course_id)
    with course_lock(course):
        folder = course / str(source_id)
        index = course / "search.zip"
        if folder.resolve() != folder or index.resolve() != index:
            raise ValueError("Unsafe source storage path")
        retired = course / f".del-{uuid4().hex}"
        moved = []
        try:
            with db:
                if not db.execute("DELETE FROM sources WHERE course_id=? AND source_id=?",
                                  (course_id, source_id)).rowcount:
                    raise ValueError("Unknown material")
                db.execute("DELETE FROM settings WHERE key=?", (f"calibration:{course_id}",))
                db.execute("""UPDATE chunks SET index_pos=NULL WHERE source_id IN
                              (SELECT source_id FROM sources WHERE course_id=?)""", (course_id,))
                for path in (folder, index):
                    if path.exists():
                        retired.mkdir(exist_ok=True)
                        path.rename(retired / path.name)
                        moved.append(path)
        except (OSError, sqlite3.Error):
            for path in reversed(moved):
                (retired / path.name).rename(path)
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
