"""Import one source at a time without blocking the calling thread."""

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
import hashlib
import logging
from pathlib import Path
import shutil
import sqlite3

from core import models
from core.db import repo
from core.ingest.chunker import pdf_chunks, video_chunks
from core.ingest.pdf_text import extract_pages
from core.ingest.transcribe import transcribe
from core.ingest.video import FORMATS, prepare_video
from core.search import SearchSetupError, embed, pipeline
from core.settings import ImportSettings, import_settings, search_settings
from eval.run_eval import auto_calibrate

_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")


class IndexingError(RuntimeError):
    """The original and chunks are safe, but building the index failed."""


def prepare_models(database: Path, stage: Callable[[str], None]) -> None:
    """Install the local models before rebuilding incompatible course indexes."""
    models.install(stage)
    with closing(repo.connect(database)) as db:
        digest = embed.model_digest(search_settings(db))
        courses = db.execute("SELECT course_id FROM courses ORDER BY course_id").fetchall()
        for course_id, in courses:
            info = pipeline.index_status(db, course_id, digest)
            if info["calibration"] == "Rebuild needed":
                stage(f"Updating search for course {course_id}…")
                _prepare_search(database, course_id, stage, True)


def submit_import(database: Path, course_id: int, path: Path) -> Future[tuple[int, bool]]:
    """Queue a file and return a future yielding the source ID and duplicate flag."""
    return _worker.submit(_import_file, database, course_id, path)


def submit_upload(database: Path, course_id: int, path: Path, stage: Callable[[str], None]) -> Future[dict]:
    """Run the complete workspace upload on the same serial worker as CLI imports."""
    return _worker.submit(_upload, database, course_id, path, stage)


def submit_rebuild(database: Path, course_id: int, stage: Callable[[str], None]) -> Future[dict]:
    """Rebuild from committed passages, including after a source is removed."""
    return _worker.submit(_prepare_search, database, course_id, stage, True)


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


def _import_file(database: Path, course_id: int, path: Path,
                 stage: Callable[[str], None] = lambda _: None) -> tuple[int, bool]:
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
            if stored is not None:
                _process(db, source_id, path, stored, digest, settings, stage)
        return source_id, stored is None


def _upload(database: Path, course_id: int, path: Path, stage: Callable[[str], None]) -> dict:
    source_id, duplicate = _import_file(database, course_id, path, stage)
    result = _prepare_search(database, course_id, stage, False)
    return {"source_id": source_id, "duplicate": duplicate, **result}


def _prepare_search(database: Path, course_id: int, stage: Callable[[str], None], force: bool) -> dict:
    with closing(repo.connect(database)) as db:
        course = repo.course_folder(db, course_id)
        if force and not repo.passages(db, course_id):
            return {"empty": True, "calibrated": False}
        if force or not (course / "search.zip").is_file() or db.execute(
                """SELECT 1 FROM chunks JOIN sources USING (source_id)
                   WHERE course_id=? AND status='ready' AND index_pos IS NULL LIMIT 1""",
                (course_id,)).fetchone():
            try:
                def embedded(done, total):
                    stage(f"Embedding passages · {done} of {total}" if done < total
                          else "Saving keyword and vector indexes…")

                stage("Preparing the search index…")
                pipeline.build_index(db, course_id, embedded)
            except (ValueError, OSError, ImportError, RuntimeError, sqlite3.Error) as error:
                detail = str(error) if isinstance(error, SearchSetupError) else (
                    "Check local models and course storage.")
                prefix = "Course updated." if force else "File saved."
                raise IndexingError(f"{prefix} Indexing failed. {detail} "
                                    "Open Settings → Storage and choose Repair search index and calibration.") from error
        try:
            stage("Checking and calibrating search…")
            calibrated = auto_calibrate(db, course_id, lambda done, total:
                                        stage(f"Calibrating search · {done} of {total} checks complete"))
        except (ValueError, OSError, ImportError, RuntimeError, sqlite3.Error) as error:
            logging.warning("Calibration unavailable for course %d (%s)", course_id, type(error).__name__)
            calibrated = False
        return {"calibrated": calibrated}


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
             digest: str, settings: ImportSettings, stage: Callable[[str], None]) -> None:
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
            stage("Extracting PDF text…")
            pages = extract_pages(stored)
            progress(0.5)
            page_count = len(pages)
            stage("Creating PDF passages…")
            chunks = pdf_chunks(pages, settings)
            progress(0.7)
        else:
            def transcribing(fraction):
                stage(f"Transcribing lecture · {fraction:.0%}")
                progress(0.1 + 0.85 * fraction)

            stage("Preparing video…")
            video, duration = prepare_video(stored)
            transcribing(0)
            phrases = transcribe(video, duration, settings, transcribing)
            stage("Creating timestamped passages…")
            chunks = video_chunks(phrases, settings)
        progress(0.98)
        stage(f"Saving {len(chunks)} passages…")
        repo.save_chunks(db, source_id, chunks, duration, page_count)
    except Exception as error:
        # Persist the failure for the status screen and propagate it to the caller.
        with db:
            db.execute("UPDATE sources SET status='failed', error_message=? WHERE source_id=?",
                       (str(error) or type(error).__name__, source_id))
        raise
