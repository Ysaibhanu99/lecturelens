"""Import one source at a time without blocking the calling thread."""

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
import hashlib
from pathlib import Path
import shutil
import sqlite3

from core.db import repo
from core.ingest.chunker import pdf_chunks, video_chunks
from core.ingest.pdf_text import extract_pages
from core.ingest.transcribe import transcribe
from core.ingest.video import FORMATS, prepare_video
from core.settings import ImportSettings, import_settings

_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")


def submit_import(database: Path, course_id: int, path: Path) -> Future[tuple[int, bool]]:
    """Queue a file and return a future yielding the source ID and duplicate flag."""
    return _worker.submit(_import_file, database, course_id, path)


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _copy_original(path: Path, stored: Path, digest: str) -> None:
    if stored.is_file() and _digest(stored) == digest:
        return
    temp = stored.with_suffix(".partial")
    try:
        shutil.copyfile(path, temp)
        if _digest(temp) != digest:
            raise ValueError("File changed during import. Retry the import.")
        temp.replace(stored)
    finally:
        temp.unlink(missing_ok=True)


def _import_file(database: Path, course_id: int, path: Path) -> tuple[int, bool]:
    suffix = path.suffix.lower()
    if suffix != ".pdf" and suffix not in FORMATS:
        raise ValueError("Supported formats are PDF, MP4, MOV, MKV, WebM and AVI")
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("File is missing or empty")
    with closing(repo.connect(database)) as db:
        course = repo.course_folder(db, course_id)
        with repo.course_lock(course):
            settings = import_settings(db)
            digest = _digest(path)
            source_id, stored = _register(db, course, course_id, path, digest)
            if stored is None:
                return source_id, True
            _process(db, source_id, path, stored, digest, settings)
            return source_id, False


def _register(db: sqlite3.Connection, course: Path, course_id: int,
              path: Path, digest: str) -> tuple[int, Path | None]:
    suffix = path.suffix.lower()
    existing = db.execute(
        "SELECT source_id, status, type FROM sources WHERE course_id=? AND sha256=?",
        (course_id, digest),
    ).fetchone()
    kind = "pdf" if suffix == ".pdf" else "video"
    if existing and existing[1] == "ready":
        if existing[2] != kind:
            raise ValueError("File content does not match its extension")
        return existing[0], None
    with db:
        # Use short database IDs in paths to stay within Windows path limits.
        source_id = db.execute(
            """INSERT INTO sources(course_id, type, file_name, stored_path, sha256)
               VALUES (?, ?, ?, '', ?)
               ON CONFLICT(course_id, sha256) DO UPDATE SET status='pending', progress=0,
               type=excluded.type, file_name=excluded.file_name,
               error_message=NULL RETURNING source_id""",
            (course_id, kind, path.name, digest),
        ).fetchone()[0]
        folder = course / str(source_id)
        if folder.resolve() != folder:
            raise ValueError("Unsafe source storage path")
        if not existing and folder.exists():
            raise ValueError("Source folder already exists without a matching record")
        stored = folder / ("original" + suffix)
        db.execute("UPDATE sources SET stored_path=? WHERE source_id=?",
                   (str(stored.relative_to(course.parent.parent)), source_id))

    return source_id, stored


def _process(db: sqlite3.Connection, source_id: int, path: Path, stored: Path,
             digest: str, settings: ImportSettings) -> None:
    folder = stored.parent
    percent = -1

    def progress(fraction: float) -> None:
        nonlocal percent
        value = int(fraction * 100)
        if value > percent:
            with db:
                db.execute("UPDATE sources SET progress=?, status='processing' WHERE source_id=?",
                           (value / 100, source_id))
            percent = value

    try:
        folder.mkdir(parents=True, exist_ok=True)
        _copy_original(path, stored, digest)
        progress(0.05)
        duration = page_count = None
        if stored.suffix == ".pdf":
            pages = extract_pages(stored)
            page_count = len(pages)
            chunks = pdf_chunks(pages, settings)
        else:
            video, duration = prepare_video(stored)
            progress(0.1)
            phrases = transcribe(video, duration, settings, lambda f: progress(0.1 + 0.85 * f))
            chunks = video_chunks(phrases, settings)
        progress(0.98)
        repo.save_chunks(db, source_id, chunks, duration, page_count)
    except Exception as error:
        # Persist the failure for the status screen and propagate it to the caller.
        with db:
            db.execute("UPDATE sources SET status='failed', error_message=? WHERE source_id=?",
                       (str(error) or type(error).__name__, source_id))
        raise
