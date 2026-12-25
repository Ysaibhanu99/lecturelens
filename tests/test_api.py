from contextlib import closing
from io import BytesIO
from threading import Event
import time

import numpy as np
import pymupdf
import pytest

from app import api, main
from core.db import repo
from core.ingest.chunker import Chunk
from core.search import embed, gate, pipeline, rerank


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "placeholder")
    monkeypatch.setattr(api.models, "MODELS_DIR", tmp_path / "models")
    return api.create_app(tmp_path / "test.db").test_client()


@pytest.fixture
def course(client, tmp_path):
    response = client.post("/api/courses", json={"name": " Python  "})
    assert response.status_code == 201 and response.json == {"course_id": 1, "name": "Python"}
    with closing(repo.connect(tmp_path / "test.db")) as db:
        repo.create_course(db, "Other")
        with db:
            db.executemany(
                """INSERT INTO sources(course_id,type,file_name,stored_path,sha256)
                   VALUES (?,?,?,'private/path',?)""",
                [(1, "video", "demo.mp4", "a"), (1, "pdf", "notes.pdf", "b"),
                 (2, "pdf", "other.pdf", "c")])
        repo.save_chunks(db, 1, [Chunk("integer conversion", 3.2, 35.5)], 60, None)
        repo.save_chunks(db, 2, [Chunk("syntax errors", page_no=3)], None, 5)
        yield db


def submit(client, question="number"):
    response = client.post("/api/search", json={"course_id": 1, "question": question})
    assert response.status_code == 202
    assert response.location == "/api/search/" + response.json["job_id"]
    return response.location


def finish(client, url):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        response = client.get(url)
        if response.status_code != 202:
            return response
        time.sleep(0.01)
    pytest.fail("Search did not finish")


def test_serve_loopback_only(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATABASE", tmp_path / "test.db")
    monkeypatch.setattr(main, "COURSES_DIR", tmp_path / "courses")
    monkeypatch.setattr(main, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr("sys.argv", ["app.main", "serve"])
    calls = []
    monkeypatch.setattr(api.Flask, "run", lambda app, **kwargs: calls.append(kwargs))
    main.main()
    assert calls == [dict(host="127.0.0.1", port=5000, debug=False, use_reloader=False)]


def test_workspace_assets_history_and_settings(client, course):
    page = client.get("/")
    assert page.status_code == 200 and b'id="question"' in page.data
    assert b"demo.mp4" not in page.data
    for path in ("/static/js/workspace.js", "/static/css/workspace.css"):
        assert client.get(path).status_code == 200
    for asset in ("page-turn.svg", "favicon.svg", "apple-touch-icon.png", "LectureLens.ico"):
        url = f"/static/brand/{asset}"
        assert url.encode() in page.data
        assert client.get(url).status_code == 200
    assert set(client.get("/api/settings").json) == {
        "whisper_model", "whisper_models", "embedding_model", "reranker_model",
        "gemini_configured", "gemini_source"}
    assert client.get("/api/settings").json["gemini_configured"] is True
    assert client.get("/api/settings").json["gemini_source"] == "environment"
    assert client.get("/api/settings").json["whisper_models"] == ["base"]
    assert client.patch("/api/settings", json={"whisper_model": "base"}).json["whisper_model"] == "base"
    assert client.patch("/api/settings", json={"whisper_model": "small"}).status_code == 400
    assert client.patch("/api/settings", json={"whisper_model": "huge"}).status_code == 400
    assert client.patch("/api/settings", json={"other": 1}).status_code == 400
    for course_id, query in [(1, "first"), (2, "other"), (1, "next"), (1, "first")]:
        repo.log_search(course, course_id, query, None, "local", "local", 1, [])
    assert client.get("/api/courses/1/history").json == {"questions": ["first", "next"]}
    assert client.get("/api/courses/99/history").status_code == 404
    assert client.get("/api/courses/1/sources").json["sources"][0]["duration_sec"] == 60


def test_gemini_key_routes_never_expose_or_store_key(client, tmp_path, monkeypatch):
    store = {}
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(api.cloud, "ENV", tmp_path / ".env")
    monkeypatch.setattr(api.cloud, "_read_credential", lambda: store.get("key", ""))
    monkeypatch.setattr(api.cloud, "_write_credential", lambda key: store.__setitem__("key", key))

    def delete():
        return store.pop("key", None) is not None

    monkeypatch.setattr(api.cloud, "_delete_credential", delete)
    settings = client.get("/api/settings").json
    assert settings["gemini_configured"] is False and settings["gemini_source"] == ""
    for body in ({}, {"key": ""}, {"key": "   "}, {"key": "two words"}, {"key": "bad\nkey"},
                 {"key": "x" * 257}, {"key": 5}, {"key": "x", "other": 1}):
        assert client.post("/api/gemini/key", json=body).status_code == 400
    assert store == {}
    denied = client.post("/api/gemini/key", json={"key": "secret-one"},
                         headers={"Origin": "https://outside.example"})
    assert denied.status_code == 403 and "secret-one" not in denied.get_data(as_text=True)
    saved = client.post("/api/gemini/key", json={"key": "  secret-one  "})
    assert saved.status_code == 200
    assert saved.json == {"gemini_configured": True, "gemini_source": "credential manager"}
    assert "secret-one" not in saved.get_data(as_text=True) and store == {"key": "secret-one"}
    replaced = client.post("/api/gemini/key", json={"key": "secret-two"})
    assert replaced.json == {"gemini_configured": True, "gemini_source": "credential manager"}
    assert store == {"key": "secret-two"}
    settings = client.get("/api/settings")
    assert settings.json["gemini_source"] == "credential manager"
    assert "secret-two" not in settings.get_data(as_text=True)

    tested = []

    def check(key):
        tested.append(key)
        return {"status": "ok", "message": "Connection OK."} if key else {
            "status": "missing", "message": "Save a Gemini key before testing the connection."}

    monkeypatch.setattr(api.cloud, "test_connection", check)
    result = client.post("/api/gemini/test", json={})
    assert result.json == {"status": "ok", "message": "Connection OK."} and tested == ["secret-two"]
    assert "secret-two" not in result.get_data(as_text=True)
    removed = client.delete("/api/gemini/key", json={})
    assert removed.json == {"gemini_configured": False, "gemini_source": ""} and store == {}
    missing = client.post("/api/gemini/test", json={})
    assert missing.json["status"] == "missing" and tested[-1] == ""
    with closing(repo.connect(tmp_path / "test.db")) as db:
        assert db.execute("SELECT count(*) FROM search_log").fetchone() == (0,)
    database = (tmp_path / "test.db").read_bytes()
    assert b"secret-one" not in database and b"secret-two" not in database

    monkeypatch.setattr(api.cloud, "_write_credential",
                        lambda key: (_ for _ in ()).throw(OSError("private/path")))
    failed = client.post("/api/gemini/key", json={"key": "secret-three"})
    assert failed.status_code == 503 and "private" not in failed.get_data(as_text=True)
    (tmp_path / ".env").write_text("HF_HUB_DISABLE_XET=1\nGEMINI_API_KEY=file-secret\n")
    fallback = client.get("/api/settings").json
    assert fallback["gemini_source"] == ".env" and "file-secret" not in str(fallback)
    monkeypatch.setenv("GEMINI_API_KEY", "env-secret")
    environment = client.get("/api/settings").json
    assert environment["gemini_source"] == "environment" and "env-secret" not in str(environment)


def test_media_serves_only_managed_ready_files_and_supports_seeking(client, course):
    folder = repo.course_folder(course, 1) / "1"
    folder.mkdir(parents=True)
    (folder / "original.mp4").write_bytes(b"abcdefgh")
    url = "/api/media/1"
    assert client.get(url).status_code == 404
    with course:
        course.execute("UPDATE sources SET stored_path=? WHERE source_id=1",
                       ("courses/1/1/original.mp4",))
    with client.get(url, headers={"Range": "bytes=2-4"}) as response:
        assert response.status_code == 206 and response.data == b"cde"
        assert response.headers["Content-Range"] == "bytes 2-4/8"
    (folder / "playback.mp4").write_bytes(b"converted")
    with client.get(url) as response:
        assert response.data == b"converted"
    with course:
        course.execute("UPDATE sources SET status='failed' WHERE source_id=1")
    assert client.get(url).status_code == 404
    assert client.get("/api/media/999").status_code == 404


def test_background_upload_duplicate_and_validation(client, course, monkeypatch):
    monkeypatch.setattr(embed, "model_digest", lambda settings: "local")
    monkeypatch.setattr(embed, "embed", lambda texts, settings:
                        np.ones((len(texts), settings.dimensions), dtype="float32"))
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    monkeypatch.setattr(rerank, "ranked_scores", lambda *args: [(0, 3), (1, 1), (2, -1)])
    pipeline.build_index(course, 1)
    url = "/api/courses/1/sources"
    headers = {"X-LectureLens": "upload"}

    def send(name, content):
        return client.post(url, data={"file": (BytesIO(content), name)}, headers=headers)

    assert client.post(url).status_code == 400
    for name in ("../fake.pdf", r"C:\private\notes.pdf", "wrong.exe", "test:stream.pdf"):
        assert send(name, b"x").status_code == 400
    assert send("empty.pdf", b"").status_code == 400
    assert finish(client, send("fake.pdf", b"not a PDF").location).status_code == 422
    with pymupdf.open() as doc:
        doc.new_page()
        doc.new_page().insert_text((72, 72), "A passage from the second page of the lecture.")
        content = doc.tobytes()
    response = send("lecture notes.PDF", content)
    assert response.status_code == 202
    result = finish(client, response.location)
    assert result.status_code == 200 and not result.json["duplicate"]
    assert not result.json["calibrated"]  # All probe scores tied, so preview is safer.
    source = result.json["source_id"]
    assert pipeline.search(course, 1, "lecture", "keyword")[0].passage.source_id == source
    monkeypatch.setattr(api.cloud, "generate", lambda *_: pytest.fail("preview sent to cloud"))
    preview = client.post("/api/search", json=dict(course_id=1, question="lecture",
                                                  allow_preview=True, use_cloud=True))
    hits = finish(client, preview.location).json
    assert hits["outcome"] == "preview" and hits["results"][0]["source_id"] == source
    assert course.execute("SELECT count(*) FROM search_log").fetchone() == (0,)
    monkeypatch.setattr(pipeline, "build_index", lambda *args: pytest.fail("duplicate reindexed"))
    assert finish(client, send("copy.pdf", content).location).json == {
        "source_id": source, "duplicate": True, "calibrated": False}
    assert course.execute("SELECT page_no FROM chunks WHERE source_id=?", (source,)).fetchall() == [(2,)]
    with client.get(f"/api/media/{source}") as pdf:
        assert pdf.mimetype == "application/pdf" and pdf.data == content
    first = client.get(f"/api/media/{source}/pages/1")
    second = client.get(f"/api/media/{source}/pages/2")
    assert first.mimetype == second.mimetype == "image/png"
    assert first.data != second.data
    for number in (0, 3):
        assert client.get(f"/api/media/{source}/pages/{number}").status_code == 404
    assert client.get("/api/imports/missing").status_code == 404


def test_upload_retries_failed_index_without_reimporting(client, course, monkeypatch):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Chromosomes carry genetic information.")
        content = doc.tobytes()

    def upload():
        job = client.post("/api/courses/1/sources", headers={"X-LectureLens": "upload"},
                          data={"file": (BytesIO(content), "biology.pdf")})
        return finish(client, job.location)

    def failed(*args):
        raise OSError("private/path")

    with monkeypatch.context() as patch:
        patch.setattr(embed, "model_digest", failed)
        response = upload()
        assert response.status_code == 503 and "File saved" in response.json["error"]
        assert "private" not in response.json["error"]
    monkeypatch.setattr(embed, "model_digest", lambda settings: "local")
    monkeypatch.setattr(embed, "embed", lambda texts, settings:
                        np.ones((len(texts), settings.dimensions), dtype="float32"))
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    with monkeypatch.context() as patch:
        patch.setattr(rerank, "ranked_scores", failed)
        result = upload().json
        assert result["duplicate"] and not result["calibrated"]
    monkeypatch.setattr(rerank, "ranked_scores", lambda q, texts, *args:
                        [(0, 3 if q.startswith("Where is ") else -2)])
    assert upload().json["calibrated"]
    assert len(pipeline.search(course, 1, "chromosomes", "keyword")) == 1


def test_new_upload_calibrates_and_replaces_stale_cutoff_without_logging(client, monkeypatch):
    assert client.post("/api/courses", json={"name": "Science"}).status_code == 201
    monkeypatch.setattr(embed, "model_digest", lambda settings: "local")
    monkeypatch.setattr(embed, "embed", lambda texts, settings:
                        np.ones((len(texts), settings.dimensions), dtype="float32"))
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    probes = []

    def scores(question, texts, *args):
        probes.append(question)
        term = question.split()[2] if question.startswith("Where is ") else question
        return sorted(enumerate(4 if term in t.lower() else -2 for t in texts), key=lambda x: -x[1])

    monkeypatch.setattr(rerank, "ranked_scores", scores)

    def upload(name, text):
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72, 72), text)
            job = client.post("/api/courses/1/sources", headers={"X-LectureLens": "upload"},
                              data={"file": (BytesIO(doc.tobytes()), name)})
        assert finish(client, job.location).json["calibrated"]

    upload("biology.pdf", "Chlorophyll absorbs sunlight during photosynthesis.")
    assert probes and len(probes) == len(set(probes))
    assert "How do plants use water during photosynthesis?" not in probes
    probes.clear()
    upload("physics.pdf", "Gravity influences planetary orbits.")
    assert any("planetary" in q for q in probes)
    assert client.get("/api/courses/1/history").json["questions"] == []
    assert finish(client, submit(client, "Where is gravity mentioned?")).json["outcome"] == "found"
    assert finish(client, submit(client, "Where is calculus mentioned?")).json["outcome"] == "not_found"


def test_course_validation_and_browser_isolation(client):
    url = "/api/courses"
    assert client.get(url).json == {"courses": []}
    for body in ([], {}, {"name": " "}, {"name": 5}, {"name": "X\0Y"}, {"name": "\ud800"}):
        assert client.post(url, json=body).status_code == 400
    assert client.get(url, headers={"Host": "outside.example"}).status_code == 400
    assert client.get(url, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    for origin in ("null", "https://outside.example", "http://localhost:8080"):
        assert client.post(url, json={"name": "X"}, headers={"Origin": origin}).status_code == 403
    assert client.post(url, json={"name": "X"}, headers={"Origin": "http://localhost"}).status_code == 201
    assert client.post(url, json={"name": " X "}).status_code == 409
    response = client.get(url)
    assert response.json == {"courses": [{"course_id": 1, "name": "X"}]}
    assert response.headers["Cache-Control"] == "no-store"
    empty = client.get("/api/courses/1/sources").json
    assert empty["sources"] == [] and empty["storage_bytes"] == 0
    assert empty["storage"] == {"total_bytes": 0, "video_bytes": 0, "pdf_bytes": 0,
        "transcript_bytes": 0, "index_bytes": 0, "unused_files": 0, "unused_bytes": 0}
    assert client.get("/api/courses/99/sources").status_code == 404
    assert "Import" in finish(client, submit(client)).json["error"]


def test_course_management_requires_confirmation_and_rejects_cross_origin(client, course):
    url = "/api/courses/1"
    assert client.patch(url, json={"name": " "}).status_code == 400
    assert client.patch(url, json={"name": "Other"}).status_code == 409
    assert client.patch(url, json={"name": " Algorithms "}).json["name"] == "Algorithms"
    assert client.delete(url, json={"confirmed": 1}).status_code == 400
    assert client.delete(url, json={"confirmed": True}, headers={"Origin": "https://outside.example"}).status_code == 403
    assert client.delete(url + "/sources/3", json={"confirmed": True}).status_code == 404
    assert client.get(url + "/sources").status_code == 200
    assert client.delete(url, json={"confirmed": True}).json == {"deleted": True}
    assert client.get(url + "/sources").status_code == 404
    assert client.get("/api/courses/2/sources").status_code == 200


def test_rebuild_status_and_material_removal(client, course, monkeypatch):
    monkeypatch.setattr(embed, "model_digest", lambda settings: "local")
    monkeypatch.setattr(embed, "embed", lambda texts, settings:
                        np.ones((len(texts), settings.dimensions), dtype="float32"))
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    monkeypatch.setattr(rerank, "ranked_scores", lambda q, *args:
                        [(0, 3 if q.startswith("Where is ") else -2)])
    url = "/api/courses/1"
    folder = repo.course_folder(course, 1)
    (folder / "1").mkdir(parents=True)
    (folder / "1/original.mp4").write_bytes(b"file")
    (folder / "2").mkdir()
    assert client.get("/api/status?course_id=bad").status_code == 400
    assert client.post(url + "/rebuild").status_code == 400
    assert finish(client, client.post(url + "/rebuild", json={}).location).json["calibrated"]
    info = client.get("/api/status?course_id=1").json
    assert info["indexed"] == info["passages"] == 2 and info["storage_bytes"] > 4
    assert info["calibration"] == "Automatic"
    search_job = submit(client, "integer")
    assert finish(client, search_job).status_code == 200
    assert client.delete(url + "/sources/1", json={"confirmed": False}).status_code == 400
    assert (folder / "1").is_dir()
    job = client.delete(url + "/sources/1", json={"confirmed": True})
    assert finish(client, job.location).json["calibrated"]
    assert client.get(search_job).status_code == 404
    assert not (folder / "1").exists() and (folder / "2").exists()
    assert pipeline.search(course, 1, "integer", "keyword") == []
    assert client.get("/api/status?course_id=1").json["indexed"] == 1
    job = client.delete(url + "/sources/2", json={"confirmed": True})
    assert finish(client, job.location).json["empty"]
    assert not (folder / "search.zip").exists()
    assert not course.execute("SELECT 1 FROM settings WHERE key='calibration:1'").fetchone()
    assert client.get("/api/status?course_id=1").json["passages"] == 0


def test_source_status_is_scoped_and_private(client, course):
    with course:
        course.execute("UPDATE sources SET status='processing', progress=0.4 WHERE source_id=1")
        course.execute("UPDATE sources SET status='failed', error_message=? WHERE source_id=2",
                       (r"Access denied C:\private\notes.pdf",))
    data = client.get("/api/courses/1/sources").json
    sources = data["sources"]
    assert data["storage_bytes"] == 0 and len(sources) == 2
    assert sources[0] == dict(source_id=1, file_name="demo.mp4", type="video",
                              progress=0.4, status="processing", error_message=None, size_bytes=0)
    assert sources[1]["error_message"] and "private" not in str(sources)


def test_repair_reports_progress_and_blocks_removal(client, course, monkeypatch):
    started, resume = Event(), Event()

    def build(db, course_id, progress):
        progress(4, 9)
        started.set()
        assert resume.wait(10)

    monkeypatch.setattr(pipeline, "build_index", build)
    monkeypatch.setattr("core.ingest.importer.auto_calibrate", lambda *args: True)
    job = client.post("/api/courses/1/rebuild", json={})
    try:
        assert started.wait(5)
        response = client.get(job.location)
        state = response.json
        assert response.status_code == 202 and "4 of 9" in state["stage"]
        assert (state["completed"], state["total"], state["progress"]) == (4, 9, 0.444)
        assert state["overall"] == 0.222
        assert [step["status"] for step in state["steps"]] == ["active", "pending"]
        assert client.delete("/api/courses/1/sources/1", json={"confirmed": True}).status_code == 429
    finally:
        resume.set()
    assert finish(client, job.location).json == {"calibrated": True}


def test_offline_status_retains_local_material(client, course, monkeypatch):
    def offline(settings):
        raise api.SearchSetupError("BGE-M3 unavailable")

    monkeypatch.setattr(embed, "model_digest", offline)
    info = client.get("/api/status?course_id=1").json
    assert not info["available"] and info["embedding_status"] == "BGE-M3 unavailable"
    assert info["passages"] == 2 and info["indexed"] == 0
    assert client.get("/api/health").data == b"LectureLens"


def test_material_removal_restores_files_on_lock_error(client, course, monkeypatch):
    from pathlib import Path

    folder = repo.course_folder(course, 1)
    (folder / "1").mkdir(parents=True)
    (folder / "1/original.mp4").write_bytes(b"video")
    index = folder / "search.zip"
    index.write_bytes(b"index")
    rename = Path.rename

    def locked(path, dest):
        if path == index:
            raise PermissionError()
        return rename(path, dest)

    monkeypatch.setattr(Path, "rename", locked)
    assert client.delete("/api/courses/1/sources/1", json={"confirmed": True}).status_code == 409
    assert (folder / "1/original.mp4").read_bytes() == b"video"
    assert index.read_bytes() == b"index"
    assert len(repo.passages(course, 1)) == 2


def test_bad_requests_never_search(client, course):
    url = "/api/search"
    assert client.post(url, data="{", content_type="application/json").status_code == 400
    assert client.post(url, json=dict(course_id=1, question="x", use_cloud="false")).status_code == 400
    assert client.post(url, json=dict(course_id=1, question="x", allow_preview="false")).status_code == 400
    for question in (None, 5, [], " ", "x" * 501, "\0"):
        assert client.post(url, json=dict(course_id=1, question=question)).status_code == 400
    for value in (True, 1.0, -1, "1", 2**63, None):
        assert client.post(url, json=dict(course_id=value, question="x")).status_code == 400
    assert client.post(url, json=dict(course_id=99, question="x")).status_code == 404
    assert client.get(url + "/unknown").status_code == 404
    assert course.execute("SELECT count(*) FROM search_log").fetchone() == (0,)


def test_search_citations_decline_and_single_log_per_job(client, course, monkeypatch):
    monkeypatch.setattr(api.cloud, "generate", lambda *_: pytest.fail("unexpected cloud request"))
    monkeypatch.setattr(embed, "model_digest", lambda settings: "local")
    monkeypatch.setattr(embed, "embed", lambda texts, settings:
                        np.ones((len(texts), settings.dimensions), dtype="float32"))
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    response = finish(client, submit(client))
    assert response.status_code == 503 and "index" in response.json["error"]
    pipeline.build_index(course, 1)
    with monkeypatch.context() as patch:
        patch.setattr(embed, "model_digest",
                      lambda settings: (_ for _ in ()).throw(api.SearchSetupError("BGE-M3 unavailable")))
        response = finish(client, submit(client))
        assert response.status_code == 503 and "BGE-M3" in response.json["error"]
    response = finish(client, submit(client))
    assert response.status_code == 503 and "calibration" in response.json["error"]
    monkeypatch.setattr(gate, "threshold", lambda *args: 0)
    monkeypatch.setattr(rerank, "ranked_scores", lambda q, texts, *args:
                        [(1, 3), (0, 0)] if q == "number" else [(1, -1), (0, -2)])
    url = submit(client)
    response = finish(client, url)
    assert response.status_code == 200 and response.json["outcome"] == "found"
    pdf, video = response.json["results"]
    assert pdf == dict(rank=1, score=3, chunk_id=2, source_id=2, file_name="notes.pdf",
                       source_type="pdf", page_no=3, start_sec=None, end_sec=None, snippet="syntax errors")
    assert video == dict(rank=2, score=0, chunk_id=1, source_id=1, file_name="demo.mp4",
                         source_type="video", page_no=None, start_sec=3.2, end_sec=35.5,
                         snippet="integer conversion")
    assert client.get(url).json == response.json
    decline = client.post("/api/search", json=dict(course_id=1, question="x" * 500, use_cloud=True))
    assert finish(client, decline.location).json == {
        "outcome": "not_found", "results": [], "message": "This wasn't covered in your material."}
    assert course.execute("SELECT outcome FROM search_log ORDER BY search_id").fetchall() == [
        ("found",), ("not_found",)]
    monkeypatch.setattr(api.cloud, "generate", lambda q, hits, key: {"message": "Answer unavailable."})
    job = client.post("/api/search", json=dict(course_id=1, question="number", use_cloud=True))
    fallback = finish(client, job.location).json
    assert fallback == {**response.json, "message": "Answer unavailable."}
    monkeypatch.setenv("GEMINI_API_KEY", "")
    job = client.post("/api/search", json=dict(course_id=1, question="number", use_cloud=True))
    finish(client, job.location)
    assert course.execute("SELECT cloud_used FROM search_log ORDER BY search_id").fetchall() == [
        (0,), (0,), (1,), (0,)]


def test_busy_worker_does_not_block_requests_or_expose_errors(client, course, monkeypatch):
    started, release = Event(), Event()

    def delayed(*args):
        started.set()
        assert release.wait(10)
        raise OSError("private/path")

    monkeypatch.setattr(pipeline, "search", delayed)
    try:
        url = submit(client)
        assert started.wait(5)
        pending = client.get(url)
        assert pending.status_code == 202 and pending.json["stage"] == "Finding relevant passages…"
        assert client.get("/api/courses").status_code == 200
        assert client.post("/api/search", json=dict(course_id=1, question="x")).status_code == 429
        assert client.delete("/api/courses/1", json={"confirmed": True}).status_code == 409
    finally:
        release.set()
    response = finish(client, url)
    assert response.status_code == 503 and "private" not in response.json["error"]
    monkeypatch.setattr(api, "monotonic", lambda: time.monotonic() + 301)
    assert client.get(url).status_code == 404


def test_model_setup_runs_in_background_and_blocks_changes(client, course, monkeypatch):
    started, release = Event(), Event()
    stages = []

    def prepare(database, stage):
        stages.append(database.name)
        stage({"message": "Downloading BGE-M3…"})
        started.set()
        assert release.wait(10)

    monkeypatch.setattr(api, "prepare_models", prepare)
    idle = client.get("/api/setup").json
    assert (idle["status"], idle["stage"]) == ("idle", "Local models are not installed yet.")
    assert [item["name"] for item in idle["components"]] == ["BGE-M3", "MiniLM", "Whisper Base"]
    assert idle["downloaded_bytes"] == 0 and idle["total_bytes"] > 800_000_000
    assert idle["partial_files"] == [] and idle["free_bytes"] > 0 and idle["enough_space"]
    assert client.post("/api/setup", json=[]).status_code == 400
    response = client.post("/api/setup", json={})
    try:
        assert response.status_code == 200 and started.wait(5)
        running = client.get("/api/setup").json
        assert (running["status"], running["stage"]) == ("running", "Downloading BGE-M3…")
        assert client.post("/api/setup", json={}).json["status"] == "running"
        assert client.delete("/api/courses/1", json={"confirmed": True}).status_code == 409
    finally:
        release.set()
    deadline = time.monotonic() + 5
    while client.get("/api/setup").json["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    ready = client.get("/api/setup").json
    assert (ready["status"], ready["stage"]) == ("ready", "Local models ready.")
    assert client.post("/api/setup", json={"automatic": True}).json["status"] == "ready"
    assert stages == ["test.db"]


def test_model_setup_failure_hides_private_error_paths(client, monkeypatch):
    def fail(message):
        return lambda database, stage: (_ for _ in ()).throw(message)

    def wait():
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = client.get("/api/setup").json
            if state["status"] != "running":
                return state
            time.sleep(0.01)
        pytest.fail("Setup did not finish")

    monkeypatch.setattr(api, "prepare_models", fail(api.SearchSetupError("Not enough space.")))
    client.post("/api/setup", json={})
    state = wait()
    assert (state["status"], state["stage"]) == ("failed", "Not enough space.")
    monkeypatch.setattr(api, "prepare_models", fail(OSError(r"C:\private\models\model.bin")))
    client.post("/api/setup", json={})
    state = wait()
    assert state["status"] == "failed" and "private" not in state["stage"]


def test_retry_failed_import_uses_saved_original(client, course, monkeypatch):
    assert client.post("/api/courses", json={"name": "Retry"}).status_code == 201
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Chromosomes carry genetic information.")
        content = doc.tobytes()
    headers = {"X-LectureLens": "upload"}

    def upload():
        job = client.post("/api/courses/3/sources", headers=headers,
                          data={"file": (BytesIO(content), "biology.pdf")})
        assert job.status_code == 202 and job.location
        return finish(client, job.location)

    def broken(path):
        raise ValueError("simulated extraction failure")

    with monkeypatch.context() as patch:
        patch.setattr("core.ingest.importer.extract_pages", broken)
        assert upload().status_code == 422
    source = course.execute("SELECT source_id, file_name, status FROM sources WHERE course_id=3").fetchone()
    assert source[1:] == ("biology.pdf", "failed")
    monkeypatch.setattr(embed, "model_digest", lambda settings: "local")
    monkeypatch.setattr(embed, "embed", lambda texts, settings:
                        np.ones((len(texts), settings.dimensions), dtype="float32"))
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    monkeypatch.setattr(rerank, "ranked_scores", lambda *args: [(0, 1)])
    response = client.post(f"/api/courses/3/sources/{source[0]}/retry", json={})
    assert response.status_code == 202 and response.location
    result = finish(client, response.location).json
    assert result["source_id"] == source[0] and not result["duplicate"]
    assert course.execute("SELECT file_name, status FROM sources WHERE source_id=?",
                          (source[0],)).fetchone() == ("biology.pdf", "ready")
    assert client.post(f"/api/courses/3/sources/{source[0]}/retry", json={}).status_code == 409
    assert client.post("/api/courses/3/sources/999/retry", json={}).status_code == 404


def test_storage_breakdown_cleanup_and_open_folder(client, course, monkeypatch, tmp_path):
    folder = repo.course_folder(course, 1)
    (folder / "1").mkdir(parents=True)
    (folder / "1/original.mp4").write_bytes(b"video!")
    (folder / "1/transcript.base.json").write_bytes(b"{}")
    (folder / "1/original.partial").write_bytes(b"temp")
    (folder / "1/old.tmp").write_bytes(b"temp")
    (folder / ".del-old").mkdir()
    (folder / ".del-old/leftover.bin").write_bytes(b"old")
    (folder / "search.zip").write_bytes(b"zipdata")
    data = client.get("/api/courses/1/sources").json
    assert data["sources"][0]["size_bytes"] == 16
    assert data["storage"] == {"total_bytes": 26, "video_bytes": 6, "pdf_bytes": 0,
        "transcript_bytes": 2, "index_bytes": 7, "unused_files": 3, "unused_bytes": 11}
    opened = []
    monkeypatch.setattr(api, "_open_folder", opened.append)
    assert client.post("/api/storage/open", json={"course_id": 1}).json == {"opened": True}
    assert client.post("/api/storage/open", json={"course_id": 99}).status_code == 404
    assert opened == [folder]
    assert client.post("/api/courses/1/cleanup", json={}).status_code == 400
    assert client.post("/api/courses/1/cleanup", json={"confirmed": True}).json == {"removed": True}
    assert (folder / "1/original.mp4").read_bytes() == b"video!"
    assert (folder / "1/transcript.base.json").exists() and (folder / "search.zip").exists()
    assert not (folder / "1/old.tmp").exists() and not (folder / ".del-old").exists()
    assert client.get("/api/courses/1/sources").json["storage"]["unused_files"] == 0
