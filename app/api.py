"""Local course and search API for the LectureLens desktop client."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import logging
from pathlib import Path, PureWindowsPath
import sqlite3
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from uuid import uuid4

from flask import Flask, abort, render_template, request, send_file, url_for
from werkzeug.exceptions import HTTPException

from core.db import repo
from core.ingest.importer import IndexingError, submit_upload
from core.ingest.video import FORMATS
from core.search import SearchSetupError, gate, pipeline
from core.settings import DATABASE, import_settings, search_settings


def _body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Send a JSON object.")
    return data


def _text(value: object) -> bool:
    return (isinstance(value, str) and bool(value.strip()) and "\0" not in value
            and not any("\ud800" <= char <= "\udfff" for char in value))


def _require_course(db: sqlite3.Connection, course_id: int) -> None:
    if type(course_id) is not int or not 0 < course_id < 2**63:
        abort(400, "Use a positive integer course_id.")
    if not db.execute("SELECT 1 FROM courses WHERE course_id=?", (course_id,)).fetchone():
        abort(404, "Unknown course.")


def _media_path(db: sqlite3.Connection, source_id: int) -> Path:
    """Serve only a ready managed original or its converted MP4."""
    if not 0 < source_id < 2**63:
        abort(404)
    row = db.execute(
        "SELECT course_id, type, stored_path FROM sources WHERE source_id=? AND status='ready'",
        (source_id,)).fetchone()
    if not row:
        abort(404)
    course_id, kind, stored = row
    suffix = Path(stored).suffix
    if suffix not in (FORMATS if kind == "video" else (".pdf",)):
        abort(404)
    relative = Path("courses") / str(course_id) / str(source_id) / ("original" + suffix)
    if Path(stored) != relative:
        abort(404)
    try:
        path = repo.course_folder(db, course_id) / str(source_id) / relative.name
        if kind == "video":
            converted = path.with_name("playback.mp4")
            if converted.exists() or suffix != ".mp4":
                path = converted
        if path.resolve(strict=True) != path or not path.is_file():
            abort(404)
    except (ValueError, OSError, RuntimeError):
        abort(404)
    return path


def _search(database: Path, course_id: int, question: str, allow_preview: bool) -> tuple[dict, int]:
    outcome = "found"
    try:
        with closing(repo.connect(database)) as db:
            try:
                hits = pipeline.search(db, course_id, question, "reranked")
            except gate.CalibrationRequired:
                if not allow_preview:
                    raise
                outcome = "preview"
                hits = pipeline.search(db, course_id, question, "preview")
    except SearchSetupError as error:
        return {"error": str(error)}, 503
    except TimeoutError:
        return {"error": "Course is busy. Retry when the current operation finishes."}, 409
    except (ValueError, OSError, ImportError, RuntimeError, sqlite3.Error) as error:
        logging.error("Search failed for course %d (%s)", course_id, type(error).__name__)
        return {"error": "Search unavailable. Check local models and course storage."}, 503
    if not hits and outcome == "found":
        return {"outcome": "not_found", "message": gate.NOT_FOUND, "results": []}, 200
    results = []
    for rank, score, passage in hits:
        results.append(dict(rank=rank, score=score, chunk_id=passage.chunk_id,
                            source_id=passage.source_id, file_name=passage.file_name,
                            source_type=passage.source_type, snippet=passage.text,
                            start_sec=passage.start_sec, end_sec=passage.end_sec,
                            page_no=passage.page_no))
    return {"outcome": outcome, "results": results}, 200


def create_app(database: Path = DATABASE) -> Flask:
    """Initialize storage once before accepting concurrent local requests."""
    repo.connect(database).close()
    ui = Path(__file__).resolve().parents[1] / "ui"
    app = Flask(__name__, static_folder=ui / "static", template_folder=ui / "templates")
    app.config.update(TRUSTED_HOSTS=["127.0.0.1", "localhost"])
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="search")
    jobs = {}
    imports = {}
    lock = Lock()

    @app.before_request
    def check_origin():
        if request.endpoint != "upload":
            request.max_content_length = 16 * 1024
        if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            abort(403)
        if request.origin and request.origin != request.host_url.rstrip("/"):
            abort(403)

    @app.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        return {"error": error.description}, error.code

    @app.errorhandler(sqlite3.Error)
    def database_error(error):
        app.logger.error("Database unavailable (%s)", type(error).__name__)
        return {"error": "Local database unavailable."}, 503

    @app.get("/")
    def workspace():
        return render_template("index.html")

    @app.get("/api/media/<int:source_id>")
    def media(source_id):
        with closing(repo.connect(database)) as db:
            path = _media_path(db, source_id)
        try:
            return send_file(path, conditional=True)
        except OSError:
            abort(404)

    @app.get("/api/settings")
    def settings():
        with closing(repo.connect(database)) as db:
            search = search_settings(db)
            return {"whisper_model": import_settings(db).whisper_model,
                    "embedding_model": search.embedding_model, "reranker_model": search.reranker_model}

    @app.get("/api/courses/<int:course_id>/history")
    def history(course_id):
        with closing(repo.connect(database)) as db:
            _require_course(db, course_id)
            rows = db.execute(
                """SELECT query_text FROM search_log WHERE course_id=?
                   GROUP BY query_text ORDER BY MAX(search_id) DESC LIMIT 8""", (course_id,))
            return {"questions": [q for q, in rows]}

    @app.get("/api/courses")
    def courses():
        with closing(repo.connect(database)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT course_id, name FROM courses ORDER BY course_id")
            return {"courses": [dict(row) for row in rows]}

    @app.post("/api/courses")
    def create_course():
        name = _body().get("name")
        if not _text(name):
            abort(400, "Course name is required.")
        with closing(repo.connect(database)) as db:
            try:
                course_id = repo.create_course(db, name)
            except sqlite3.IntegrityError:
                abort(409, "Course name already exists.")
        return {"course_id": course_id, "name": name.strip()}, 201

    @app.get("/api/courses/<int:course_id>/sources")
    def sources(course_id):
        with closing(repo.connect(database)) as db:
            _require_course(db, course_id)
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """SELECT source_id, file_name, type, status, progress, error_message, duration_sec
                   FROM sources WHERE course_id=? ORDER BY source_id""", (course_id,))
            items = [dict(row) for row in rows]
        for item in items:
            if item["status"] != "ready" or item["duration_sec"] is None:
                del item["duration_sec"]
            # External tools can include local paths in their diagnostic text.
            error = item["error_message"] or ""
            if "/" in error or "\\" in error:
                item["error_message"] = "Import failed. See the local status command for details."
        return {"sources": items}

    @app.post("/api/courses/<int:course_id>/sources")
    def upload(course_id):
        with closing(repo.connect(database)) as db:
            _require_course(db, course_id)
        if request.headers.get("X-LectureLens") != "upload":
            abort(400, "Use the local file picker.")
        files = request.files.getlist("file")
        if len(files) != 1 or not _text(files[0].filename):
            abort(400, "Choose one file per request.")
        file = files[0]
        name = PureWindowsPath(file.filename)
        if (name.name != file.filename or name.is_reserved() or ":" in file.filename
                or name.suffix.lower() not in (*FORMATS, ".pdf")):
            abort(400, "Choose a PDF, MP4, MOV, MKV, WebM or AVI file.")
        stage = TemporaryDirectory(dir=database.parent)
        path = Path(stage.name) / file.filename
        try:
            file.save(path)
            if not path.stat().st_size:
                abort(400, "The file is empty.")
            with lock:
                if any(not job.done() for job in imports.values()):
                    abort(429, "Another import is running.")
                if len(imports) == 8:
                    imports.pop(next(iter(imports)))
                job_id = uuid4().hex
                job = submit_upload(database, course_id, path)
                imports[job_id] = job
                job.add_done_callback(lambda _: stage.cleanup())
        except OSError:
            stage.cleanup()
            abort(503, "Could not save the file. Check available storage.")
        except HTTPException:
            stage.cleanup()
            raise
        return {"job_id": job_id}, 202, {"Location": url_for("import_result", job_id=job_id)}

    @app.get("/api/imports/<job_id>")
    def import_result(job_id):
        with lock:
            job = imports.get(job_id)
        if job is None:
            abort(404, "Unknown import.")
        if not job.done():
            return {"job_id": job_id}, 202
        try:
            return job.result()
        except IndexingError as error:
            logging.error("Upload indexing failed (%s)", type(error.__cause__).__name__)
            abort(503, str(error))
        except TimeoutError:
            abort(409, "Course is busy. Try again after the current operation finishes.")
        except (ValueError, RuntimeError, OSError, sqlite3.Error, SubprocessError, ImportError):
            abort(422, "Import failed. Check the file and its status in course materials.")

    @app.post("/api/search")
    def submit_search():
        data = _body()
        course_id, question = data.get("course_id"), data.get("question")
        allow_preview = data.get("allow_preview", False)
        if not isinstance(allow_preview, bool):
            abort(400, "allow_preview must be a boolean.")
        if not _text(question) or len(question) > 500:
            abort(400, "Question must contain 1 to 500 characters.")
        with closing(repo.connect(database)) as db:
            _require_course(db, course_id)
        with lock:
            if any(not job.done() for _, job in jobs.values()):
                abort(429, "A search is already running.")
            if len(jobs) == 8:
                jobs.pop(next(iter(jobs)))
            job_id = uuid4().hex
            jobs[job_id] = monotonic(), worker.submit(_search, database, course_id, question, allow_preview)
        return {"job_id": job_id}, 202, {"Location": url_for("search_result", job_id=job_id)}

    @app.get("/api/search/<job_id>")
    def search_result(job_id):
        with lock:
            if job_id not in jobs:
                abort(404, "Unknown or expired search.")
            started, job = jobs[job_id]
            if not job.done():
                jobs[job_id] = monotonic(), job
                return {"job_id": job_id}, 202
            if monotonic() - started > 300:
                del jobs[job_id]
                abort(404, "Unknown or expired search.")
        return job.result()

    return app
