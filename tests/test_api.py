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
def client(tmp_path):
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
    assert set(client.get("/api/settings").json) == {
        "whisper_model", "embedding_model", "reranker_model"}
    for course_id, query in [(1, "first"), (2, "other"), (1, "next"), (1, "first")]:
        repo.log_search(course, course_id, query, None, "local", "local", 1, [])
    assert client.get("/api/courses/1/history").json == {"questions": ["first", "next"]}
    assert client.get("/api/courses/99/history").status_code == 404
    assert client.get("/api/courses/1/sources").json["sources"][0]["duration_sec"] == 60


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
    preview = client.post("/api/search", json=dict(course_id=1, question="lecture", allow_preview=True))
    hits = finish(client, preview.location).json
    assert hits["outcome"] == "preview" and hits["results"][0]["source_id"] == source
    assert course.execute("SELECT count(*) FROM search_log").fetchone() == (0,)
    monkeypatch.setattr(pipeline, "build_index", lambda *args: pytest.fail("duplicate reindexed"))
    assert finish(client, send("copy.pdf", content).location).json == {
        "source_id": source, "duplicate": True, "calibrated": False}
    assert course.execute("SELECT page_no FROM chunks WHERE source_id=?", (source,)).fetchall() == [(2,)]
    with client.get(f"/api/media/{source}") as pdf:
        assert pdf.mimetype == "application/pdf" and pdf.data == content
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
    assert client.get("/api/courses/1/sources").json == {"sources": []}
    assert client.get("/api/courses/99/sources").status_code == 404
    assert "Import" in finish(client, submit(client)).json["error"]


def test_source_status_is_scoped_and_private(client, course):
    with course:
        course.execute("UPDATE sources SET status='processing', progress=0.4 WHERE source_id=1")
        course.execute("UPDATE sources SET status='failed', error_message=? WHERE source_id=2",
                       (r"Access denied C:\private\notes.pdf",))
    sources = client.get("/api/courses/1/sources").json["sources"]
    assert len(sources) == 2
    assert sources[0] == dict(source_id=1, file_name="demo.mp4", type="video",
                              progress=0.4, status="processing", error_message=None)
    assert sources[1]["error_message"] and "private" not in str(sources)


def test_bad_requests_never_search(client, course):
    url = "/api/search"
    assert client.post(url, data="{", content_type="application/json").status_code == 400
    assert client.post(url, json=dict(course_id=1, question="x", allow_preview="false")).status_code == 400
    for question in (None, 5, [], " ", "x" * 501, "\0"):
        assert client.post(url, json=dict(course_id=1, question=question)).status_code == 400
    for value in (True, 1.0, -1, "1", 2**63, None):
        assert client.post(url, json=dict(course_id=value, question="x")).status_code == 400
    assert client.post(url, json=dict(course_id=99, question="x")).status_code == 404
    assert client.get(url + "/unknown").status_code == 404
    assert course.execute("SELECT count(*) FROM search_log").fetchone() == (0,)


def test_search_citations_decline_and_single_log_per_job(client, course, monkeypatch):
    monkeypatch.setattr(embed, "model_digest", lambda settings: "local")
    monkeypatch.setattr(embed, "embed", lambda texts, settings:
                        np.ones((len(texts), settings.dimensions), dtype="float32"))
    monkeypatch.setattr(rerank, "revision", lambda model: "v1")
    response = finish(client, submit(client))
    assert response.status_code == 503 and "index" in response.json["error"]
    pipeline.build_index(course, 1)
    with monkeypatch.context() as patch:
        def offline(*args):
            raise ConnectionRefusedError

        patch.setattr(embed, "model_digest", lambda settings: embed._request("/api/tags"))
        patch.setattr(embed.HTTPConnection, "connect", offline)
        response = finish(client, submit(client))
        assert response.status_code == 503 and "Ollama" in response.json["error"]
    response = finish(client, submit(client))
    assert response.status_code == 503 and "calibration" in response.json["error"]
    monkeypatch.setattr(gate, "threshold", lambda *args: 0)
    monkeypatch.setattr(rerank, "ranked_scores", lambda q, texts, *args:
                        [(1, 3 if q == "number" else -1), (0, -2)])
    url = submit(client)
    response = finish(client, url)
    assert response.status_code == 200 and response.json["outcome"] == "found"
    pdf, video = response.json["results"]
    assert pdf == dict(rank=1, score=3, chunk_id=2, source_id=2, file_name="notes.pdf",
                       source_type="pdf", page_no=3, start_sec=None, end_sec=None, snippet="syntax errors")
    assert video == dict(rank=2, score=-2, chunk_id=1, source_id=1, file_name="demo.mp4",
                         source_type="video", page_no=None, start_sec=3.2, end_sec=35.5,
                         snippet="integer conversion")
    assert client.get(url).json == response.json
    assert finish(client, submit(client, "x" * 500)).json == {
        "outcome": "not_found", "results": [], "message": "This wasn't covered in your material."}
    assert course.execute("SELECT outcome FROM search_log ORDER BY search_id").fetchall() == [
        ("found",), ("not_found",)]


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
        assert client.get(url).status_code == 202
        assert client.get("/api/courses").status_code == 200
        assert client.post("/api/search", json=dict(course_id=1, question="x")).status_code == 429
    finally:
        release.set()
    response = finish(client, url)
    assert response.status_code == 503 and "private" not in response.json["error"]
    monkeypatch.setattr(api, "monotonic", lambda: time.monotonic() + 301)
    assert client.get(url).status_code == 404
