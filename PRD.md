# LectureLens — Product Requirements Document

Version 0.1 (draft) · Owner: Yedla Sai Bhanu · Team 16 · BCA, Sri GCSR Degree College, Rajam · 12 December 2026

## 1. Purpose of This Document

This PRD defines what LectureLens must do, the rules it must follow and the data it stores, so that development can start without guessing. It is the single source of truth: if the code and this document disagree, one of them is wrong and must be fixed. A companion file, AGENTS.md, holds the working rules for AI coding assistants and lives in the project repository. Every requirement has an ID so that tests, commits and the evaluation report can point to it.

Priority key: **Must** means the project is not done without it. **Should** is planned but is cut first if time runs out. **Could** is only done if everything else is finished.

## 2. Product Overview

### 2.1 Problem

A student revising for an exam has hours of recorded lectures and many PDF files. Finding the one place where a concept was explained means dragging a video slider or flipping through pages. File names say little about the content, Ctrl+F covers one PDF at a time and ignores the spoken lecture, and general chat assistants answer from their own training rather than from the student's course, so they can sound sure and still be wrong.

### 2.2 Vision

A student asks a question in plain words and receives an LLM-generated answer grounded in their course, with links to the exact video timestamps or PDF pages. If the course lacks evidence, LectureLens says so.

### 2.3 Users

The primary user is a student revising from recorded lectures, slides and notes on a Windows laptop, often with limited internet. The secondary user is the project mentor, who judges the system by its measured results.

### 2.4 Goals

- G1. Turn a course's videos and text PDFs into one searchable collection with a location stored for every piece of text.
- G2. Find the right place using meaning and exact words together, with the best match first.
- G3. Say "This wasn't covered in your material." instead of producing a wrong or invented answer.
- G4. Run fully on the student's own computer, offline, as an installable Windows application.
- G5. Prove the claims with numbers: retrieval accuracy, correct not-found rate and citation accuracy.

### 2.5 Non-Goals

- Not a general chatbot. It never answers from outside the student's material.
- No accounts, sharing or cloud hosting.
- No scanned-PDF text recognition (OCR) and no languages other than English in the first version.
- No Android app in this version. It stays in future scope.
- No summaries, quizzes or flashcards.

## 3. Success Metrics

| Metric | Definition | Initial target |
|---|---|---|
| Recall@5 | Answerable questions where a correct chunk is among the top 5, divided by all answerable questions | 0.80 or higher |
| MRR | Average of 1 divided by the rank of the first correct chunk (0 if none) | 0.60 or higher |
| Not-found accuracy | Unanswerable questions correctly declined, divided by all unanswerable questions | 0.80 or higher |
| False-decline rate | Answerable questions wrongly declined, divided by all answerable questions | 0.15 or lower |
| Citation accuracy | Shown citations that match the labelled location (video: overlaps the labelled range or starts within 30 seconds of it; PDF: same page), divided by citations shown | 0.85 or higher |
| Unsupported-answer rate | Unanswerable questions that still receive an answer, divided by all unanswerable questions | Reported for configurations A, B and C; no target |
| Import speed | Transcription time divided by audio length, base model, reference laptop | 0.5 or lower (first test: 0.21) |
| Search time | Question submitted to results shown, 95th percentile, reranking 20 candidates | 3 seconds or less |

The targets are starting points chosen before any measurement. Revise them after the baseline (configuration A) is measured and record the change. A result is never edited to meet a target. Not-found accuracy and false-decline rate are always reported together, because a system that rejects everything scores perfectly on the first and fails on the second.

## 4. User Stories

| ID | As a student I want to... | So that... | Requirements |
|---|---|---|---|
| US-01 | Create a course and add its videos and PDFs | Everything for one subject is searched together | FR-01 to FR-05 |
| US-02 | See import progress and failures | I know when the course is ready and which file has a problem | FR-03, FR-08, FR-11 |
| US-03 | Ask a question in my own words | I can find a topic without remembering the exact term | FR-13 to FR-16 |
| US-04 | See where the topic was taught and jump there | I do not scrub or flip through files | FR-18, FR-21, FR-22 |
| US-05 | Be told when something is not in my material | I do not waste time on an unrelated passage | FR-17, FR-23 |
| US-06 | Use it without internet | I can study anywhere | FR-38, NFR-03 |
| US-07 | Get an LLM-generated answer with citations for every supported question | I can understand the answer and check its sources | FR-27 to FR-31 |
| US-08 | (Evaluator) run the evaluation and see the metrics | The system is judged by numbers | FR-32 to FR-35 |

## 5. Scope

**In scope (MVP)** includes courses, video and text PDF import, English transcription, hybrid search, reranking, the not-found check, LLM-generated answers with timestamp or page citations, optional cloud processing, evaluation scripts and a Windows installer.

**Out of scope for the MVP:** OCR, other languages, accounts and sharing, live recording, summaries and quizzes, GPU acceleration, editing media, hosting.

**Future scope:** Android companion over the local network, OCR for scanned PDFs, multilingual lectures, shared indexed courses.

## 6. Functional Requirements

### 6.1 Courses and sources

| ID | Requirement | Priority | Acceptance check |
|---|---|---|---|
| FR-01 | Create, rename and delete a course | Must | Deleting asks for confirmation and removes the course's records, files and indexes (R-21) |
| FR-02 | Add videos (MP4, MKV, AVI, MOV, WebM) and PDFs to a course | Must | Other file types are rejected with a clear message; the original is copied into the course folder unchanged |
| FR-03 | Show each source with its status (pending, processing, ready, failed), progress and error text | Must | Status updates without restarting the app; a failed source shows the reason |
| FR-04 | Remove a source and its chunks | Should | Its chunks no longer appear in results once indexes are rebuilt |
| FR-05 | Skip a file already in the course (same SHA-256 hash) | Should | The user is told it is a duplicate |

### 6.2 Ingestion

| ID | Requirement | Priority | Acceptance check |
|---|---|---|---|
| FR-06 | Convert videos a browser cannot play to MP4 with FFmpeg on import | Must | The converted copy plays in the interface; the original is kept |
| FR-07 | Transcribe audio with faster-whisper (CPU, int8; model set in settings, default base, English) | Must | Output is phrases with start and end seconds, saved as JSON (section 9.4) |
| FR-08 | Extract text per page from PDFs with PyMuPDF | Must | Pages are 1-based; a PDF with almost no text is marked failed with the message "no text layer; scanned PDFs are not supported" |
| FR-09 | Build chunks following rules R-05 to R-08 | Must | A unit test confirms every chunk has exactly one location type |
| FR-10 | Embed chunks into a FAISS index and build the BM25 index | Must | Workspace uploads rebuild both indexes in the background. Index size equals the ready chunk count. A retry reuses stored chunks (R-22). |
| FR-11 | Run import in the background with progress | Must | The interface stays usable; re-running an import never duplicates chunks |
| FR-12 | Resume an interrupted import from the last finished source | Should | Kill the app mid-import, restart, and finished sources are not redone |

### 6.3 Search

The Day 6 CLI keeps keyword, semantic and hybrid previews alongside reranked search. Hybrid search combines BM25L and FAISS results by rank. Semantic retrieval uses local BGE-M3 INT8 with ONNX Runtime. Reranked mode scores the fused candidates with cached MiniLM weights on CPU, applies the course's calibrated threshold and records the decision and displayed results locally. Preview and evaluation runs are excluded from student search history.

| ID | Requirement | Priority | Acceptance check |
|---|---|---|---|
| FR-13 | Accept a question of up to 500 characters, scoped to one course | Must | Empty or over-long input shows a message and does not search |
| FR-14 | Run meaning search and BM25 search, each returning its top 20 | Must | Both lists are visible in debug output |
| FR-15 | Merge both lists with Reciprocal Rank Fusion (k = 60) | Must | A chunk ranked high in both lists outranks one ranked high in only one |
| FR-16 | Rerank the merged top 20 and consider up to five citations | Must | After the gate accepts, cite the best result and shared top-five alternatives on disagreement. Gate shared alternatives except the same-video hybrid winner. Count PDF pages once per file and omit weaker same-file alternatives matching a strict subset of the leading page’s query terms. Include corroborated pages of the leading PDF above or at the cutoff even on agreement. Prefer qualifying exact alphanumeric identifiers in that PDF. |
| FR-17 | Not-found check: if the best reranker score is below the threshold, return the outcome not_found and no results | Must | R-01; tested with at least 5 deliberately unrelated questions |
| FR-18 | Return for each result the source name, type, location (time range or page), snippet and score | Must | All fields come from chunk metadata (R-02) |
| FR-19 | Log every search with question, outcome, best score, model names and threshold | Must | One row in search_log per search |

### 6.4 Interface

| ID | Requirement | Priority | Acceptance check |
|---|---|---|---|
| FR-20 | Search screen with course picker, question box and results list | Must | Pressing Enter submits the question |
| FR-21 | Clicking a video result opens the player 2 seconds before the chunk start | Must | R-15; the snippet is shown beside the player |
| FR-22 | Clicking a PDF result opens the PDF at the cited page | Must | Verified inside the desktop window, not only in a browser |
| FR-23 | Not-found shows exactly "This wasn't covered in your material." | Must | R-16 |
| FR-24 | Import screen listing sources and progress | Must | Same data as FR-03 |
| FR-25 | Settings screen: model size, threshold (advanced), cloud mode and masked API key entry with Show/Hide, Save key, Remove key and Test connection | Must | Changing the reranker model warns that the threshold must be recalibrated (R-10). The saved key goes to Windows Credential Manager, is never shown again and never enters the database. |
| FR-26 | Video playback that supports seeking | Must | Dragging the slider works on a 45-minute video (range requests) |

### 6.5 LLM-generated answers

| ID | Requirement | Priority | Acceptance check |
|---|---|---|---|
| FR-27 | An LLM must generate every answer from the retrieved course evidence. Use a local model by default. Cloud processing requires explicit consent. | Must | A supported question produces a cited answer offline. No cloud request occurs without consent (R-04, R-19). |
| FR-28 | Send only the question and the top 3 to 5 chunks, each labelled with an ID | Must | A test inspects the request: no other course text is included |
| FR-29 | Validate every answer against the supplied chunk IDs before display | Must | Reject missing or unknown citations, quotes absent from cited passages and unsupported numeric tokens (R-17). Show search progress and allow copying the answer with source locations. |
| FR-30 | If generation or validation fails, show an answer-unavailable status and keep the passages under Sources | Must | No passage or invalid output appears as the answer. Cloud requests follow R-18. |
| FR-31 | Skip generation for not-found results and uncalibrated previews | Must | Neither local nor cloud generation runs. FR-23 still applies to not-found results. |

### 6.6 Evaluation tools

| ID | Requirement | Priority | Acceptance check |
|---|---|---|---|
| FR-32 | Load the question set from a CSV file | Must | Format in section 9.3; invalid rows are reported with line numbers |
| FR-33 | Compare keyword (A), semantic (B), hybrid (C) and gated reranking (D) on identical questions and print the metric table | Must | Output includes model names, threshold and question-set version (R-26). All modes use the first five displayed results for ranking metrics. |
| FR-34 | Threshold sweep: for each candidate value report not-found accuracy and false-decline rate | Must | Uploads automatically estimate a provisional threshold with the same sweep. A labelled sweep can replace it (R-11). |
| FR-35 | Save every run as a dated result file | Should | Results are written by script only (R-23) |

### 6.7 Packaging

| ID | Requirement | Priority | Acceptance check |
|---|---|---|---|
| FR-36 | Run as a desktop window with pywebview; the server listens on 127.0.0.1 only | Must | Another computer on the network cannot reach the app |
| FR-37 | Windows installer (PyInstaller and Inno Setup); models download on first run with progress, retry and resume | Must | Install on a clean Windows 11 machine succeeds |
| FR-38 | With cloud mode off, import, search and playback work offline after the first run | Must | Disconnect the network and run all three |

## 7. Non-Functional Requirements

| ID | Area | Requirement | How it is checked |
|---|---|---|---|
| NFR-01 | Performance | Transcription takes no more than 0.5 times the audio length with the base model on the reference laptop (Core 5 210H, 16 GB RAM, no dedicated GPU) | Time the import of a full lecture |
| NFR-02 | Performance | Search returns in 3 seconds or less at the 95th percentile for a course of about 10 lectures | Time 50 searches |
| NFR-03 | Offline | All core functions work with no internet; only cloud mode needs it | Turn the network off and repeat the main tasks |
| NFR-04 | Privacy | No telemetry; no course data leaves the computer unless cloud mode is on | Code review for outbound calls and a network monitor during a session |
| NFR-05 | Security | The server listens on 127.0.0.1 only; media paths are validated so a request cannot read other files; uploaded file types are checked; the API key is stored in Windows Credential Manager and kept out of the repository, logs and database | Tests and code review |
| NFR-06 | Reliability | A crash during import leaves no half-written chunks: each source is saved in one database transaction | Kill the process mid-import and inspect the database |
| NFR-07 | Resources | Peak memory 3 GB or less during import and 1.5 GB or less during search | Measure in Task Manager |
| NFR-08 | Compatibility | Windows 10 and 11, 64-bit | Run on both where possible |
| NFR-09 | Size | Installer 500 MB or less, not counting the models downloaded on first run | Check the build output |
| NFR-10 | Usability | A new user can import one lecture and run a first search in under 5 minutes without instructions | Watch one other person try |
| NFR-11 | Maintainability | Code follows the layout in AGENTS.md and every module has a test file | Code review |
| NFR-12 | Reproducibility | Versions are pinned in requirements.txt; re-running the evaluation on the same data gives the same numbers | Run twice and compare |
| NFR-13 | Accessibility | Search and results can be used with the keyboard; text is 14 px or larger | Manual check |

The numeric limits in NFR-07 and NFR-09 are first estimates and should be corrected after the first measurements.

## 8. Rules

These rules apply to the whole system. Tests and code review check them, and AGENTS.md repeats the ones an AI assistant must never break.

| ID | Area | Rule |
|---|---|---|
| R-01 | Integrity | The not-found decision is made from the reranker score before any text is generated |
| R-02 | Integrity | A citation is always read from chunk metadata (source, time range or page). A language model never writes or edits a citation |
| R-03 | Integrity | Everything shown as a result is a stored chunk. Nothing is shown that is not in the database |
| R-04 | Integrity | Cloud mode is off by default. When it is off, no course text, question or file leaves the computer |
| R-05 | Chunking | Video chunks are built from whole Whisper phrases into windows of 30 to 60 seconds with about 10 seconds of overlap. A phrase is never cut. start_sec is the first phrase's start and end_sec is the last phrase's end |
| R-06 | Chunking | A PDF page is one chunk. Pages with fewer than 20 characters are skipped. A page over 2,000 characters is split at a paragraph break, and every part keeps the same page number |
| R-07 | Chunking | Chunk text is trimmed and whitespace is collapsed, but it is never summarised, reworded or corrected |
| R-08 | Chunking | A chunk has exactly one source and exactly one kind of location: a time range or a page number, never both and never neither |
| R-09 | Search | Configurable defaults are 20 results from each search, RRF k = 60, rerank 20 and consider up to 5 for display under FR-16. |
| R-10 | Search | The threshold belongs to one reranker model. Changing the model makes the old threshold invalid until it is recalibrated |
| R-11 | Search | Choose the cutoff by a course-specific sweep. Store the date and question-set version. Automatic term probes give a provisional cutoff and are excluded from formal evaluation under R-24. |
| R-12 | Search | The same question on the same index gives the same results. No randomness in retrieval |
| R-13 | Display | Times are stored as seconds with one decimal and shown as mm:ss, or h:mm:ss from one hour up |
| R-14 | Display | Page numbers are stored and shown 1-based, matching the PDF viewer |
| R-15 | Display | A video jump lands 2 seconds before the chunk start, never before 0:00 |
| R-16 | Display | The not-found message is exactly: This wasn't covered in your material. |
| R-17 | Answers | Each supplied chunk is labelled [C<chunk_id>]. The model must cite those labels, and the application maps them back to real citations. Reject missing or unknown labels. |
| R-18 | Cloud | Timeout 30 seconds, at most one retry. On failure follow FR-30. |
| R-19 | Cloud | Consent is shown before first use. The API key is stored in Windows Credential Manager (environment or `.env` only as a development fallback) and is never written to code, logs, exports or the database |
| R-20 | Data | The app never modifies or deletes an original file except when the user deletes the source or course |
| R-21 | Data | Deleting a course deletes its records, files and indexes together |
| R-22 | Data | The database is the source of truth. FAISS and BM25 indexes can always be rebuilt from it |
| R-23 | Evaluation | Result files are produced by scripts and never edited by hand |
| R-24 | Evaluation | Questions are written by a person in student wording, not copied from the transcript. At least 30% are unanswerable, and most of those are near-misses on topics the course does not cover |
| R-25 | Evaluation | Not-found accuracy is always reported together with the false-decline rate |
| R-26 | Evaluation | No number is reported without the configuration, model names, threshold and question-set version that produced it |
| R-27 | Evaluation | Configurations A, B and C are always run on the identical question set |

## 9. Data Requirements

### 9.1 Database tables

SQLite, UTF-8, foreign keys switched on. Timestamps in columns are ISO 8601 text in UTC.

| Table | Fields and constraints |
|---|---|
| courses | course_id (integer, primary key); name (text, required, unique); created_at (text) |
| sources | source_id (primary key); course_id (foreign key, delete cascades); type (video or pdf); file_name; stored_path; sha256; duration_sec (video only); page_count (PDF only); status (pending, processing, ready or failed); progress (0 to 1); error_message; added_at |
| chunks | chunk_id (primary key); source_id (foreign key, delete cascades); text (required); start_sec and end_sec (video chunks only); page_no (PDF chunks only); index_pos (row in the FAISS index). A check constraint enforces R-08 |
| search_log | search_id (primary key), course_id (foreign key), query_text, top_score, outcome (found or not_found), embedding_model, reranker_model, threshold, cloud_used (0 or 1), searched_at |
| search_results | search_id and chunk_id (foreign keys); rank; score. Primary key is search_id plus rank |
| eval_questions | question_id (primary key); course_id (foreign key); question_text; is_answerable (0 or 1); gold_source_id (foreign key, may be empty); gold_start_sec, gold_end_sec, gold_page_no (may be empty); set_version |
| settings | key (primary key) and value. Holds model names, window and overlap seconds, retrieval depth, RRF k, top_k, threshold with its calibration date, and the cloud on or off flag. It never holds the API key |

### 9.2 Storage layout

- During development, local storage uses `data/lecturelens.db`, `data/courses/` and `data/models/` inside the project. Git ignores the entire `data/` folder. In the installed app this storage lives in the user's local application-data folder under LectureLens.
- One database file for the whole app.
- One folder per course, holding the original videos, converted MP4 copies, PDFs, the transcript JSON files and that course's FAISS and BM25 index files.
- Model files are cached separately and are not part of a course.

During Phase 1 the [development CLI](README.md#import-a-course) uses numeric course and source folders to keep Windows paths short. Source paths are relative to the data directory. Each source retains its SHA-256 in SQLite. Transcripts are keyed by Whisper model, and video import reads the local faster-whisper cache only. Repeating a batch skips completed sources and retries unfinished ones. A source becomes ready for indexing once its chunks are committed. Search indexing follows in P2.

### 9.3 Evaluation question file (CSV)

One file per question set, UTF-8, with a header row. This supersedes the simpler layout suggested earlier in the project.

| Column | Meaning | Rule |
|---|---|---|
| id | Unique number within the set | Required |
| question | The question in student wording | Required, up to 500 characters |
| answerable | yes or no | Required |
| source | File name of the video or PDF holding the answer | Required when answerable is yes |
| start_sec, end_sec | Correct range for a video answer | Both required for video; end must be greater than start |
| page | Correct page for a PDF answer | Required for a PDF answer, 1-based |
| notes | Why the question is unanswerable, or which near-miss topic it tests | Required when answerable is no |

The file also carries a version name, for example v1, which is stored with every result.

### 9.4 Transcript file

One JSON file per video: a list of objects with start (seconds), end (seconds) and text. It is written once after transcription and is the input to chunking, so a chunk can be rebuilt without transcribing again.

### 9.5 Test data plan

The current `eval/questions_v1.csv` contains AI-drafted development probes. Their labels are based on the transcript. Keep these checks separate from the human-written evaluation required by R-24 and use a new version for that set.

- Lecture 1: the 44-minute CS50 lecture already downloaded, plus its slides PDF. Clean studio audio, so it flatters the system.
- At least one lecture from the student's own college with real classroom audio and its notes PDF. Without it the evaluation cannot be called realistic.
- Starter set: 20 questions (14 answerable, 6 unanswerable) before any code is tuned. Final set: 60 to 100 questions.
- Ask one other person to write about 10 of the questions, so the set is not shaped by the author's own wording.
- Videos and PDFs are never committed to Git. Only the question files, scripts and results are.

### 9.6 Validation and retention

- Accept only the file types in FR-02. Reject empty files and files whose content does not match their extension.
- A transcript with no speech makes the source failed, with a message.
- Questions and search history stay local. The user can clear the search log from settings.

## 10. Internal Interface (Flask)

| Method and path | Purpose |
|---|---|
| GET / | Local search workspace with a bottom question box and course picker |
| GET and POST /api/courses | List and create courses |
| PATCH /api/courses/{id} | Rename a course |
| GET /api/courses/{id}/history | List up to eight distinct recent questions in that course |
| DELETE /api/courses/{id} | Confirm deletion of a course and its local data |
| DELETE /api/courses/{id}/sources/{source_id} | Confirm removal of one material and refresh search |
| POST /api/courses/{id}/rebuild | Start search index and calibration repair |
| POST /api/courses/{id}/sources | Upload one file per request and start background import |
| GET /api/imports/{job_id} | Poll for completion, duplicate or import failure |
| GET /api/courses/{id}/sources | List sources with status and progress |
| POST /api/search | Validate course_id and question, start background search and return HTTP 202 with job_id and a Location header |
| GET /api/search/{job_id} | Return HTTP 202 while running, then HTTP 200 with outcome and cited results or a separate error status |
| GET /api/media/{source_id} | Stream the video or PDF with range support |
| GET /api/media/{source_id}/pages/{number} | Render a single PDF page for the reader |
| GET /api/health | Identify the local LectureLens server |
| GET /api/status?course_id={id} | Check embedded BGE-M3 and course search readiness |
| GET /api/settings | Read local model settings and the Gemini key configured flag and source |
| POST /api/gemini/key | Save or replace the Gemini key in Windows Credential Manager |
| DELETE /api/gemini/key | Remove the saved Gemini key |
| POST /api/gemini/test | Test the configured Gemini key with a fixed small request |

The [local workspace](README.md#local-api) runs in a browser or a Windows WebView2 window. The desktop launcher reuses a running LectureLens server or starts its own on 127.0.0.1. Appearance defaults to System and the workspace remembers Light or Dark overrides and the last selected course locally. The sidebar and compact header pair the Page Turn symbol with the LectureLens name. Browser and Windows window icons use the same locally bundled symbol.

Course and material deletion require confirmation. Uploads index and calibrate automatically. If calibration is incomplete, the workspace requests labelled preview suggestions without a decision or history entry. Polling must never rerun the search or add another history entry. A setup failure must never return a not_found outcome.

## 11. Milestones

Effort is in working days for one developer and is an estimate.

| Phase | Deliverable | Exit criterion | Estimate |
|---|---|---|---|
| P0 Setup | Environment, tools, first transcription test | Done | Done |
| P1 Ingestion | Transcription, PDF text, chunker, database schema, requirements.txt | The full CS50 lecture and its slides become correct chunks in the database; chunker tests pass | 3 to 4 |
| P2 Search and evaluation | Embeddings, FAISS, BM25, fusion, reranker, not-found check, evaluation scripts, 60+ questions | Configurations A, B and C produce a metric table and the threshold is chosen by sweep | 4 to 5 |
| P3 Interface | Flask API, search screen, video and PDF jump, import screen | A student can import and search without a terminal | 3 to 4 |
| P4 LLM answers | Local generation, citation validation, optional cloud provider, consent and settings | FR-27 to FR-31 tests pass | Re-estimate |
| P5 Packaging | pywebview window, PyInstaller build, Inno Setup installer, first-run download | Install and use on a clean machine, offline | 3 to 4 |
| P6 Report | Final evaluation including the college lecture, final documentation | Every number in the report comes from a saved result file | 2 to 3 |

Order rules: do not start P4 before P2 has real numbers, and do not start P5 before P3 works end to end. Plan about 17 to 22 working days plus a buffer.

## 12. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Classroom audio transcribes much worse than studio audio | High | Test a college lecture in P2, report the error rate, try the small model |
| Evaluation questions copy the transcript's wording and flatter keyword search | High | Rule R-24, and have someone else write some questions |
| The threshold fails on a different course | High | Keep the sweep script, recalibrate per course, state this limit in the report |
| Scope creep (Android, summaries, extra screens) | High | Non-goals in section 2.5; no new feature until every Must is done |
| Opening a PDF at a page may not work inside the desktop window | Medium | Test in the first week of P3; fall back to rendering pages as images with PyMuPDF |
| PyInstaller misses hidden imports or the installer is too large | Medium | Build a throwaway installer early in P3, not only at the end |
| A library update breaks the code (the audio library did on day 1) | Medium | Pin versions in requirements.txt |
| Slow transcription | Medium | Background import with progress and a smaller model option |
| Model downloads fail on a slow connection | Medium | Resume and retry; written manual-download steps |

## 13. Assumptions and Open Decisions

| ID | Item | Status |
|---|---|---|
| A-01 | Lectures and notes are in English | Assumed; mixed-language lectures are out of scope |
| A-02 | Reference laptop: Core 5 210H, 16 GB RAM, no dedicated GPU | Fact |
| A-03 | Python 3.12 with versions pinned | Decided |
| A-04 | Reranker: start with the small MiniLM model, then compare with bge-reranker-base. The abstract names BGE, so update the abstract if MiniLM is what ships | Open |
| A-05 | Chunk size, overlap and retrieval depth are starting values to tune in P2 on the evaluation set | Open |
| A-06 | Effort estimates assume one active developer, although the abstract lists eight team members | Noted |
| A-07 | Day 10 uses Gemini 3.1 Flash-Lite with per-search consent. Local generation in FR-27 is deferred. | Decided |
| A-08 | Verified a citation jump to page 3 of a four-page test PDF in Windows WebView2 | Verified |
| A-09 | No accounts in this release: single local profile, guest access to all local features, full offline use, no sign-in method and no synchronization. Day 17 stays skipped unless accounts are approved. | Decided (Day 16) |

## 14. Definition of Done

The project is done when all of the following are true:

1. Every Must requirement passes its acceptance check.
2. The evaluation report was produced from saved result files and includes configurations A, B and C, the false-decline rate and one college lecture.
3. The installer works on a clean Windows machine with the network off.
4. requirements.txt, a README with install and usage steps, this PRD and AGENTS.md are in the repository.
5. All tests pass and no known bug can lose or corrupt user data.
6. The project abstract is updated to match what was actually built.
