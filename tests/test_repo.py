import sqlite3
from contextlib import closing

import pytest

from core.db.repo import connect, save_chunks
from core.ingest.chunker import Chunk


def test_setup_preserves_courses_on_reopen(tmp_path):
    path = tmp_path / "course.db"
    with closing(connect(path)) as db, db:
        db.execute("INSERT INTO courses(name) VALUES ('Python')")
    with closing(connect(path)) as db:
        assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT name FROM courses").fetchall() == [("Python",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_upgrade_preserves_v1_history_and_rolls_back_failed_log(tmp_path):
    from core.db.repo import log_search

    path = tmp_path / "old.db"
    with closing(connect(path)) as db, db:
        db.execute("ALTER TABLE search_log DROP COLUMN embedding_model")
        db.execute("PRAGMA user_version = 1")
        db.execute("INSERT INTO courses(name) VALUES ('Python')")
        db.execute("""INSERT INTO search_log(course_id,query_text,outcome,reranker_model,threshold)
                      VALUES (1,'old','not_found','previous',1)""")
    with closing(connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        with pytest.raises(sqlite3.IntegrityError):
            log_search(db, 1, "new", 3, "embed", "rank", 1, [(999, 3)])
        assert db.execute("""SELECT name,query_text,embedding_model FROM courses
                             JOIN search_log USING(course_id)""").fetchall() == [("Python", "old", None)]


def test_chunk_locations_and_course_deletion(tmp_path):
    with closing(connect(tmp_path / "course.db")) as db:
        db.execute("INSERT INTO courses(name) VALUES ('Python')")
        db.executemany(
            """INSERT INTO sources(course_id, type, file_name, stored_path, sha256)
               VALUES (1, ?, ?, ?, ?)""",
            [("video", "a.mp4", "a.mp4", "a" * 64), ("pdf", "b.pdf", "b.pdf", "b" * 64)],
        )
        insert = """INSERT INTO chunks(source_id, text, start_sec, end_sec, page_no)
                    VALUES (?, 'Example passage', ?, ?, ?)"""
        db.execute(insert, (1, 0, 10.5, None))
        db.execute(insert, (2, None, None, 1))
        for row in [
            (1, None, None, None), (1, 0, 10, 1), (1, 0, None, None),
            (1, None, 10, None), (1, 10, 5, None), (2, None, None, 0),
        ]:
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(insert, row)
        db.execute("DELETE FROM courses WHERE course_id = 1")
        assert db.execute("SELECT count(*) FROM sources").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM chunks").fetchone() == (0,)


def test_chunk_write_rollback(tmp_path):
    with closing(connect(tmp_path / "course.db")) as db:
        with db:
            db.execute("INSERT INTO courses(name) VALUES ('Python')")
            db.execute("""INSERT INTO sources(course_id, type, file_name, stored_path, sha256)
                          VALUES (1, 'video', 'a.mp4', 'a.mp4', ?)""", ("a" * 64,))
        with pytest.raises(sqlite3.IntegrityError):
            save_chunks(db, 1, [Chunk("Hello", 0, 2), Chunk("Invalid", 5, 4)], 8, None)
        assert db.execute("SELECT count(*) FROM chunks").fetchone() == (0,)
        assert db.execute("SELECT status FROM sources").fetchone() == ("pending",)
