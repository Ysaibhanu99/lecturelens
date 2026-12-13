from contextlib import closing
import hashlib
from threading import Event

import pymupdf
import pytest

from core.db import repo
from core.ingest.importer import submit_import


@pytest.fixture
def course(tmp_path):
    database = tmp_path / "test.db"
    with closing(repo.connect(database)) as db:
        course_id = repo.create_course(db, "  Python  ")
        yield database, db, course_id


def make_pdf(path, text="Try and except handle runtime exceptions."):
    with pymupdf.open() as doc:
        doc.new_page()
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
        doc.save(path)


def test_copy_duplicate_and_delete(course, tmp_path):
    database, db, course_id = course
    slides = tmp_path / "slides.PDF"
    make_pdf(slides)
    original = slides.read_bytes()
    source_id, skipped = submit_import(database, course_id, slides).result()
    assert not skipped
    another = tmp_path / "other.pdf"
    another.write_bytes(original)
    assert submit_import(database, course_id, another).result() == (source_id, True)
    assert db.execute("SELECT status, progress, page_count FROM sources").fetchall() == [
        ("ready", 1, 2)]
    assert db.execute("SELECT page_no, start_sec, end_sec FROM chunks").fetchall() == [
        (2, None, None)]
    stored, digest = db.execute("SELECT stored_path, sha256 FROM sources").fetchone()
    assert (tmp_path / stored).read_bytes() == original
    assert hashlib.sha256(original).hexdigest() == digest

    repo.rename_course(db, course_id, "Revised")
    assert db.execute("SELECT name FROM courses").fetchone() == ("Revised",)
    with pytest.raises(ValueError, match="confirmation"):
        repo.delete_course(db, course_id, confirmed=False)
    assert (tmp_path / stored).is_file()
    repo.delete_course(db, course_id, confirmed=True)
    assert not (tmp_path / stored).exists()
    assert db.execute("SELECT count(*) FROM chunks").fetchone() == (0,)
    assert slides.read_bytes() == original


def test_failed_and_interrupted_imports_can_resume(course, tmp_path, monkeypatch):
    database, db, course_id = course
    path = tmp_path / "test.pdf"
    make_pdf(path)
    with monkeypatch.context() as patch:
        def fail(_):
            raise RuntimeError("simulated extraction failure")
        patch.setattr("core.ingest.importer.extract_pages", fail)
        with pytest.raises(RuntimeError, match="extraction"):
            submit_import(database, course_id, path).result()
    assert db.execute("SELECT status, error_message FROM sources").fetchall() == [
        ("failed", "simulated extraction failure")]
    assert db.execute("SELECT count(*) FROM chunks").fetchone() == (0,)
    assert submit_import(database, course_id, path).result() == (1, False)
    with db:
        db.execute("UPDATE sources SET status='processing', progress=0.2")
    assert submit_import(database, course_id, path).result() == (1, False)
    assert db.execute("SELECT status, error_message FROM sources").fetchall() == [("ready", None)]
    assert db.execute("SELECT count(*) FROM chunks").fetchone() == (1,)


def test_invalid_inputs(course, tmp_path):
    database, db, course_id = course
    for name, data in [("empty.pdf", b""), ("bad.exe", b"x"), ("fake.pdf", b"text")]:
        path = tmp_path / name
        path.write_bytes(data)
        with pytest.raises(ValueError):
            submit_import(database, course_id, path).result()
    path = tmp_path / "scan.pdf"
    make_pdf(path, "")
    with pytest.raises(ValueError, match="no text layer"):
        submit_import(database, course_id, path).result()
    with pytest.raises(ValueError, match="Unknown course"):
        submit_import(database, 99, path).result()
    assert db.execute("SELECT count(*) FROM chunks").fetchone() == (0,)


def test_video_progress_is_visible_during_background_work(course, tmp_path, monkeypatch):
    database, db, course_id = course
    path = tmp_path / "short.mp4"
    path.write_bytes(b"mocked media")
    started, proceed = Event(), Event()

    def recognize(video, duration, settings, progress):
        assert duration == 5
        progress(0.5)
        started.set()
        assert proceed.wait(20)
        return [{"start": 2.5, "end": 4.1, "text": "A single phrase."}]

    monkeypatch.setattr("core.ingest.importer.prepare_video", lambda stored: (stored, 5))
    monkeypatch.setattr("core.ingest.importer.transcribe", recognize)
    job = submit_import(database, course_id, path)
    try:
        assert started.wait(20)
        state, progress = db.execute("SELECT status, progress FROM sources").fetchone()
        assert state == "processing" and 0 < progress < 1
        with pytest.raises(TimeoutError):
            repo.delete_course(db, course_id, confirmed=True)
    finally:
        proceed.set()
    assert job.result() == (1, False)
    assert db.execute("SELECT start_sec, end_sec, page_no FROM chunks").fetchall() == [
        (2.5, 4.1, None)]
