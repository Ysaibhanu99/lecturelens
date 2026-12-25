"""Local course and search API for the LectureLens desktop client."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import logging
import os
from pathlib import Path, PureWindowsPath
import shutil
import sqlite3
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from time import monotonic
from uuid import uuid4

from flask import Flask, abort, render_template, request, send_file, url_for
from werkzeug.exceptions import HTTPException

from core import models
from core.db import repo
from core.ingest.importer import IndexingError, prepare_models, submit_rebuild, submit_retry, submit_upload
from core.ingest.pdf_text import page_image
from core.ingest.video import FORMATS
from core.llm import cloud
from core.search import SearchSetupError, embed, gate, pipeline
from core.settings import DATABASE, WHISPER_MODELS, import_settings, search_settings

STEPS = {
    "video": [("save", "Save file"), ("video", "Prepare video"), ("transcribe", "Transcribe lecture"),
              ("passages", "Create passages"), ("index", "Build search index"),
              ("calibrate", "Calibrate search")],
    "pdf": [("save", "Save file"), ("extract", "Extract PDF text"), ("passages", "Create passages"),
            ("index", "Build search index"), ("calibrate", "Calibrate search")],
    "rebuild": [("index", "Build search index"), ("calibrate", "Calibrate search")],
}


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


def _size(path: Path) -> int:
    if path.is_dir():
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file() and p.resolve() == p)
    return path.stat().st_size if path.is_file() and path.resolve() == path else 0


def _storage(folder: Path, sources: list[dict]) -> tuple[dict[int, int], dict]:
    """Return per-source sizes and a course storage breakdown."""
    sizes = {item["source_id"]: _size(folder / str(item["source_id"])) for item in sources}
    by_type = {"video": 0, "pdf": 0}
    for item in sources:
        source = folder / str(item["source_id"])
        if source.is_dir() and source.resolve() == source:
            for path in source.iterdir():
                if (path.stem == "original" and path.suffix in (*FORMATS, ".pdf")
                        or item["type"] == "video" and path.name == "playback.mp4"):
                    by_type[item["type"]] += _size(path)
    transcripts = index = 0
    if folder.is_dir():
        for path in folder.rglob("*"):
            if path.is_file() and path.resolve() == path:
                if path.name.startswith("transcript."):
                    transcripts += path.stat().st_size
                elif path.name == "search.zip":
                    index += path.stat().st_size
    unused = repo.unused_paths(folder)
    return sizes, {
        "total_bytes": _size(folder),
        "video_bytes": by_type["video"],
        "pdf_bytes": by_type["pdf"],
        "transcript_bytes": transcripts,
        "index_bytes": index,
        "unused_files": len(unused),
        "unused_bytes": sum(_size(path) for path in unused),
    }


def _open_folder(path: Path) -> None:
    os.startfile(path)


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


def _search(database: Path, course_id: int, question: str, allow_preview: bool,
            use_cloud: bool, state: dict) -> tuple[dict, int]:
    outcome = "found"
    key = cloud.api_key() if use_cloud else ""
    try:
        with closing(repo.connect(database)) as db:
            try:
                hits = pipeline.search(db, course_id, question, "reranked", bool(key))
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
    result = {"outcome": outcome, "results": results}
    if use_cloud and outcome == "found":
        state["stage"] = "Generating a Gemini answer and checking citations…"
        result.update(cloud.generate(question, results, key))
    return result, 200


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
    setup = {"status": "idle", "stage": "Local models are not installed yet."}

    def setup_snapshot():
        info = models.model_status()
        root = models.MODELS_DIR
        free = shutil.disk_usage(root if root.exists() else root.parent).free
        needed = max(0, info["total_bytes"] - info["downloaded_bytes"])
        return {**setup, **info, "free_bytes": free, "enough_space": free >= needed}

    def install_models():
        def stage(event):
            setup.update(stage=event["message"])

        try:
            prepare_models(database, stage)
        except (IndexingError, SearchSetupError) as error:
            setup.update(status="failed", stage=str(error))
        except (OSError, ValueError, sqlite3.Error, ImportError, RuntimeError) as error:
            logging.error("Model setup failed (%s)", type(error).__name__)
            setup.update(status="failed", stage="Check free space, local files and connection, then retry.")
        else:
            setup.update(status="ready", stage="Local models ready.")

    @app.route("/api/setup", methods=["GET", "POST"])
    def model_setup():
        with lock:
            if request.method == "POST":
                data = _body()
                if setup["status"] != "running" and not (
                        setup["status"] == "ready" and data.get("automatic") is True):
                    require_idle()
                    setup.update(status="running", stage="Checking local models…")
                    Thread(target=install_models, daemon=True, name="model-setup").start()
            return setup_snapshot()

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

    @app.get("/api/health")
    def health():
        return "LectureLens"

    @app.get("/api/media/<int:source_id>/pages/<int:number>")
    def pdf_page(source_id, number):
        with closing(repo.connect(database)) as db:
            path = _media_path(db, source_id)
        if path.suffix != ".pdf":
            abort(404)
        try:
            return page_image(path, number), 200, {"Content-Type": "image/png"}
        except (IndexError, OSError, RuntimeError, ValueError):
            abort(404, "Unable to open this PDF page.")

    @app.get("/api/media/<int:source_id>")
    def media(source_id):
        with closing(repo.connect(database)) as db:
            path = _media_path(db, source_id)
        try:
            return send_file(path, conditional=True)
        except OSError:
            abort(404)

    def gemini_payload():
        source = cloud.key_source()
        return {"gemini_configured": bool(source), "gemini_source": source}

    def settings_payload(db):
        search = search_settings(db)
        return {"whisper_model": import_settings(db).whisper_model,
                "whisper_models": list(WHISPER_MODELS),
                "embedding_model": search.embedding_model, "reranker_model": search.reranker_model,
                **gemini_payload()}

    @app.get("/api/settings")
    def settings():
        with closing(repo.connect(database)) as db:
            return settings_payload(db)

    @app.patch("/api/settings")
    def update_settings():
        data = _body()
        if set(data) != {"whisper_model"} or data["whisper_model"] not in WHISPER_MODELS:
            abort(400, "Choose a supported transcription model.")
        with closing(repo.connect(database)) as db:
            with db:
                db.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('whisper_model', ?)",
                           (data["whisper_model"],))
            return settings_payload(db)

    @app.post("/api/gemini/key")
    def save_gemini_key():
        data = _body()
        if set(data) != {"key"}:
            abort(400, "Send a Gemini key.")
        try:
            cloud.save_key(data["key"])
        except ValueError as error:
            abort(400, str(error))
        except OSError:
            abort(503, "Could not save the key in Windows Credential Manager.")
        return gemini_payload()

    @app.delete("/api/gemini/key")
    def remove_gemini_key():
        _body()
        try:
            cloud.remove_key()
        except OSError:
            abort(503, "Could not remove the key from Windows Credential Manager.")
        return gemini_payload()

    @app.post("/api/gemini/test")
    def test_gemini_key():
        _body()
        return cloud.test_connection(cloud.api_key())

    @app.get("/api/status")
    def readiness():
        with closing(repo.connect(database)) as db:
            course_id = request.args.get("course_id", type=int)
            if "course_id" in request.args:
                _require_course(db, course_id)
            try:
                digest = embed.model_digest(search_settings(db))
                status = "Ready on this device"
            except SearchSetupError as error:
                digest, status = None, str(error)
            except (ValueError, OSError):
                digest, status = None, "Local embedding model unavailable"
            info = {"embedding_status": status, "available": digest is not None,
                    "models_bytes": _size(models.MODELS_DIR),
                    "free_bytes": shutil.disk_usage(database.parent).free}
            if course_id:
                info.update(pipeline.index_status(db, course_id, digest))
                info["storage_bytes"] = _size(repo.course_folder(db, course_id))
            return info

    @app.post("/api/storage/open")
    def open_storage():
        data = _body()
        with closing(repo.connect(database)) as db:
            course_id = data.get("course_id")
            folder = database.parent
            if course_id is not None:
                _require_course(db, course_id)
                folder = repo.course_folder(db, course_id)
        folder.mkdir(parents=True, exist_ok=True)
        try:
            _open_folder(folder)
        except OSError:
            abort(503, "Could not open the storage folder.")
        return {"opened": True}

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

    def require_idle():
        if setup["status"] == "running":
            abort(409, "Wait for local model setup to finish.")
        if any(not job.done() for job, _ in imports.values()):
            abort(429, "Please wait for course preparation to finish.")

    def queue_import(course_id, path=None, cleanup=None, retry=None):
        if len(imports) == 8:
            imports.pop(next(iter(imports)))
        job_id = uuid4().hex
        kind = retry[1] if retry else "rebuild" if not path else (
            "pdf" if path.suffix.lower() == ".pdf" else "video")
        steps = [{"id": key, "label": label, "status": "pending", "completed": None, "total": None}
                 for key, label in STEPS[kind]]
        initial = "Retrying file…" if retry else "Checking file…" if path else "Preparing course…"
        state = {"job_id": job_id, "stage": initial, "step": None, "completed": None, "total": None,
                 "progress": None, "overall": 0.0, "steps": steps}

        def stage(event):
            step = event.get("step")
            completed, total = event.get("completed"), event.get("total")
            state.update(stage=event["message"], step=step, completed=completed, total=total,
                         progress=round(min(completed, total) / total, 3) if total else None)
            index = next((i for i, item in enumerate(steps) if item["id"] == step), None)
            if index is not None:
                for item in steps[:index]:
                    item["status"] = "done"
                steps[index].update(status="active", completed=completed, total=total)
                for item in steps[index + 1:]:
                    item["status"] = "pending"
            done = 0.0
            for item in steps:
                if item["status"] == "done":
                    done += 1
                elif item["status"] == "active" and item["total"]:
                    done += min(item["completed"] or 0, item["total"]) / item["total"]
            state["overall"] = round(done / len(steps), 3)

        if retry:
            job = submit_retry(database, course_id, retry[0], stage)
        else:
            job = (submit_upload(database, course_id, path, stage) if path else
                   submit_rebuild(database, course_id, stage))
        imports[job_id] = job, state
        if cleanup:
            job.add_done_callback(lambda _: cleanup())
        return {"job_id": job_id}, 202, {"Location": url_for("import_result", job_id=job_id)}

    @app.patch("/api/courses/<int:course_id>")
    def rename(course_id):
        name = _body().get("name")
        if not _text(name):
            abort(400, "Course name is required.")
        with closing(repo.connect(database)) as db:
            _require_course(db, course_id)
            try:
                repo.rename_course(db, course_id, name)
            except sqlite3.IntegrityError:
                abort(409, "Course name already exists.")
        return {"course_id": course_id, "name": name.strip()}

    @app.delete("/api/courses/<int:course_id>")
    @app.delete("/api/courses/<int:course_id>/sources/<int:source_id>")
    def remove(course_id, source_id=None):
        if _body().get("confirmed") is not True:
            abort(400, "Confirm removal first.")
        with lock, closing(repo.connect(database)) as db:
            require_idle()
            _require_course(db, course_id)
            related = [key for key, (cid, _, _, _) in jobs.items() if cid == course_id]
            if any(not jobs[key][2].done() for key in related):
                abort(409, "Wait for the current search to finish.")
            if source_id is not None and not 0 < source_id < 2**63:
                abort(404, "Unknown material.")
            try:
                if source_id is None:
                    repo.delete_course(db, course_id, confirmed=True)
                else:
                    repo.remove_source(db, course_id, source_id, confirmed=True)
            except ValueError:
                abort(404, "Course or material unavailable.")
            except OSError:
                abort(409, "Course is busy. Close any open material and try again.")
            for key in related:
                del jobs[key]
            return {"deleted": True} if source_id is None else queue_import(course_id)

    @app.post("/api/courses/<int:course_id>/cleanup")
    def cleanup(course_id):
        if _body().get("confirmed") is not True:
            abort(400, "Confirm removal first.")
        with lock, closing(repo.connect(database)) as db:
            require_idle()
            _require_course(db, course_id)
            folder = repo.course_folder(db, course_id)
            try:
                repo.remove_unused(folder)
            except TimeoutError:
                abort(409, "Course is busy. Try again after the current operation finishes.")
            except OSError:
                abort(409, "Course is busy. Close any open file and try again.")
            return {"removed": True}

    @app.post("/api/courses/<int:course_id>/rebuild")
    def rebuild(course_id):
        _body()
        with lock, closing(repo.connect(database)) as db:
            require_idle()
            _require_course(db, course_id)
            return queue_import(course_id)

    @app.post("/api/courses/<int:course_id>/sources/<int:source_id>/retry")
    def retry_source(course_id, source_id):
        _body()
        with lock, closing(repo.connect(database)) as db:
            require_idle()
            _require_course(db, course_id)
            row = db.execute("SELECT status, type FROM sources WHERE course_id=? AND source_id=?",
                             (course_id, source_id)).fetchone()
            if not row:
                abort(404, "Unknown material.")
            if row[0] != "failed":
                abort(409, "Only failed imports can be retried.")
            return queue_import(course_id, retry=(source_id, row[1]))

    @app.get("/api/courses/<int:course_id>/sources")
    def sources(course_id):
        with closing(repo.connect(database)) as db:
            _require_course(db, course_id)
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """SELECT source_id, file_name, type, status, progress, error_message, duration_sec, page_count
                   FROM sources WHERE course_id=? ORDER BY source_id""", (course_id,))
            items = [dict(row) for row in rows]
            folder = repo.course_folder(db, course_id)
            sizes, storage = _storage(folder, items)
        for item in items:
            item["size_bytes"] = sizes[item["source_id"]]
            if item["page_count"] is None:
                del item["page_count"]
            if item["status"] != "ready" or item["duration_sec"] is None:
                del item["duration_sec"]
            # External tools can include local paths in their diagnostic text.
            error = item["error_message"] or ""
            if "/" in error or "\\" in error:
                item["error_message"] = "Import failed. See the local status command for details."
        return {"sources": items, "storage_bytes": storage["total_bytes"], "storage": storage}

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
                require_idle()
                with closing(repo.connect(database)) as db:
                    _require_course(db, course_id)
                return queue_import(course_id, path, stage.cleanup)
        except OSError:
            stage.cleanup()
            abort(503, "Could not save the file. Check available storage.")
        except HTTPException:
            stage.cleanup()
            raise

    @app.get("/api/imports/<job_id>")
    def import_result(job_id):
        with lock:
            job, state = imports.get(job_id, (None, None))
        if job is None:
            abort(404, "Unknown import.")
        if not job.done():
            return state, 202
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
        use_cloud = data.get("use_cloud", False)
        if not isinstance(use_cloud, bool):
            abort(400, "use_cloud must be a boolean.")
        if not isinstance(allow_preview, bool):
            abort(400, "allow_preview must be a boolean.")
        if not _text(question) or len(question) > 500:
            abort(400, "Question must contain 1 to 500 characters.")
        with lock, closing(repo.connect(database)) as db:
            _require_course(db, course_id)
            if any(not job.done() for _, _, job, _ in jobs.values()):
                abort(429, "A search is already running.")
            if len(jobs) == 8:
                jobs.pop(next(iter(jobs)))
            job_id = uuid4().hex
            state = {"job_id": job_id, "stage": "Finding relevant passages…"}
            job = worker.submit(_search, database, course_id, question, allow_preview, use_cloud, state)
            jobs[job_id] = course_id, monotonic(), job, state
        return {"job_id": job_id}, 202, {"Location": url_for("search_result", job_id=job_id)}

    @app.get("/api/search/<job_id>")
    def search_result(job_id):
        with lock:
            if job_id not in jobs:
                abort(404, "Unknown or expired search.")
            course_id, started, job, state = jobs[job_id]
            if not job.done():
                jobs[job_id] = course_id, monotonic(), job, state
                return state, 202
            if monotonic() - started > 300:
                del jobs[job_id]
                abort(404, "Unknown or expired search.")
        return job.result()

    return app
