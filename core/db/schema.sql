-- Initial schema for new databases. See docs/database.md for upgrade notes.
BEGIN;

CREATE TABLE courses (
    course_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
) STRICT;

CREATE TABLE sources (
    source_id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL REFERENCES courses ON DELETE CASCADE,
    type TEXT NOT NULL CHECK (type IN ('video', 'pdf')),
    file_name TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    duration_sec REAL CHECK (type = 'video' OR duration_sec IS NULL),
    page_count INTEGER CHECK (type = 'pdf' OR page_count IS NULL),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'processing', 'ready', 'failed')),
    progress REAL NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 1),
    error_message TEXT,
    added_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (course_id, sha256)
) STRICT;

CREATE TABLE chunks (
    chunk_id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES sources ON DELETE CASCADE,
    text TEXT NOT NULL CHECK (length(trim(text)) > 0),
    start_sec REAL,
    end_sec REAL,
    page_no INTEGER,
    index_pos INTEGER,
    CHECK (
        (page_no IS NULL AND start_sec IS NOT NULL AND end_sec IS NOT NULL
            AND start_sec >= 0 AND end_sec > start_sec)
        OR
        (page_no IS NOT NULL AND page_no >= 1 AND start_sec IS NULL AND end_sec IS NULL)
    )
) STRICT;

CREATE TABLE search_log (
    search_id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL REFERENCES courses ON DELETE CASCADE,
    query_text TEXT NOT NULL CHECK (length(trim(query_text)) BETWEEN 1 AND 500),
    top_score REAL,
    outcome TEXT NOT NULL CHECK (outcome IN ('found', 'not_found')),
    reranker_model TEXT NOT NULL,
    embedding_model TEXT,
    threshold REAL NOT NULL,
    cloud_used INTEGER NOT NULL DEFAULT 0 CHECK (cloud_used IN (0, 1)),
    searched_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (outcome = 'found' OR cloud_used = 0)
) STRICT;

CREATE TABLE search_results (
    search_id INTEGER NOT NULL REFERENCES search_log ON DELETE CASCADE,
    chunk_id INTEGER NOT NULL REFERENCES chunks ON DELETE CASCADE,
    rank INTEGER NOT NULL CHECK (rank >= 1),
    score REAL NOT NULL,
    PRIMARY KEY (search_id, rank)
) STRICT;

CREATE TABLE eval_questions (
    question_id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL REFERENCES courses ON DELETE CASCADE,
    question_text TEXT NOT NULL,
    is_answerable INTEGER NOT NULL CHECK (is_answerable IN (0, 1)),
    gold_source_id INTEGER REFERENCES sources ON DELETE CASCADE,
    gold_start_sec REAL,
    gold_end_sec REAL,
    gold_page_no INTEGER,
    set_version TEXT NOT NULL
) STRICT;

CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

PRAGMA user_version = 2;
COMMIT;
