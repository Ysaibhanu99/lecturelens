# <img src="ui/static/brand/favicon.svg" width="34" height="34" alt=""> LectureLens

LectureLens is a Windows study tool in development. Search a course's recorded lectures and text PDFs in plain English to find a video timestamp or PDF page. If the course has no strong match, the response is “This wasn't covered in your material.”

**Day 16 — Gemini key safety (development).** The desktop and browser share the same local Flask API and course library. Search returns passages by default. Local answer generation is deferred. Local ONNX BGE-M3 provides embeddings after a one-time model setup.

For a generated answer, open **Settings → AI Answers** and save a Gemini key. It stays in Windows Credential Manager, outside the project and its database. Use **Show/Hide** to check typing, **Test connection** to check the key with one small fixed request, and **Remove key** to delete the saved entry. A `GEMINI_API_KEY` process environment variable takes precedence; a plain line in the ignored project `.env` file is used as a development fallback. Check the Gemini box below the question for each search. A calibrated match sends the question and up to five labelled passages to Gemini 3.1 Flash-Lite. Google may use free-tier submissions to improve products. Keep sensitive material local.

Select a numbered citation to open the page or timestamp. LectureLens requires a verbatim supporting excerpt for every cited passage and checks numeric tokens against those excerpts. **Copy answer** includes the cited filenames and locations. Check the source to confirm the claim itself. Missing credentials, rejected keys, invalid replies, timeouts and quota or connection errors leave Sources available. Previews and declined searches never call Gemini.

The [Page Turn logo kit](docs/LectureLens-Page-Turn.zip) includes the vector artwork, screen and print exports, icons and a one-page usage guide. The app loads its icons locally from [ui/static/brand](ui/static/brand).

## Start here

On a configured Windows machine, **double-click [LectureLens.pyw](LectureLens.pyw)**. The launcher uses the project's virtual environment and Microsoft Edge WebView2. It opens one desktop window and starts the local service, or reuses a running LectureLens development server. Closing the window stops only the server started by that window. If Windows has no Python file association, run `.\.venv\Scripts\python.exe -m app.desktop` from the project folder.

The workspace automatically verifies local files on startup and downloads missing models on first run (about 825 MB for a fresh installation). Use **Retry setup** after an interruption. The CLI equivalent is `.\.venv\Scripts\python.exe -m app.main setup`. Setup downloads and verifies BGE-M3, MiniLM and Whisper Base into `data/models`, then rebuilds course indexes that need it. Once the files are cached, search and transcription run offline. Optional Gemini answers still require a connection.

**Settings → Appearance** follows Windows by default. Choose Light or Dark to override it. The desktop profile remembers the theme and last selected course across launches. Browser preferences are separate.

For development checks, open PowerShell in the project folder and run

```powershell
.\.venv\Scripts\python.exe -m app.main
.\.venv\Scripts\python.exe -m pytest -q
```

The first command creates the local folders and SQLite tables, prints the database path and exits. Running it again preserves existing rows. Tests use temporary databases and require no network, models or course files. The media integration test uses FFmpeg and FFprobe when present.

## Local API

From the project folder, start the development server in PowerShell. Stop it with Ctrl+C.

```powershell
.\.venv\Scripts\python.exe -m app.main serve
```

Open [LectureLens](http://127.0.0.1:5000/) in Edge. The server listens only on `127.0.0.1:5000`. The API accepts same-origin browser requests and local command-line clients. Any program running locally can access it.

- Pick a course in the sidebar or below the question box. Use the plus beside **My courses** to create one. On small screens, select **LectureLens** to open the sidebar.
- Use **Add material** to import a local video or text PDF. The upload job rebuilds both course indexes and automatically calibrates search in the background. Wait for **Search is ready**. Local models must be set up first.
- If calibration cannot finish, **Search preview** shows suggestions without recording a decision. Choosing the same file again retries incomplete setup and reuses stored passages. A duplicate with a current calibration skips the sweep.
- Ask a question at the bottom. Enter submits, Shift+Enter adds a line. Selecting a recent question fills the box for editing. Only a submitted search updates history.
- Select a timestamp, timeline marker or **Play passage** to start up to two seconds before the match. PDF citations open on the cited page. Use the page arrows and zoom controls to explore the PDF, or open the original for text selection. Match arrows move between search results. Escape closes the viewer.
- Open **…** beside the course name to rename or delete the course. **Remove** beside a file deletes its managed copy and passages, then rebuilds search for the remaining material. Both destructive actions require confirmation. Original files outside LectureLens stay untouched.
- **Settings** shows local model readiness, model names, indexed passages, calibration and storage for the selected course. Use **Download local models** to fetch and verify missing model files. Use **Repair search index and calibration** to rebuild from saved passages and retry incomplete calibration without retranscribing. A current calibration is preserved.

| Request | JSON body | Response |
| --- | --- | --- |
| GET `/api/courses` | | `courses` with `course_id` and `name` |
| POST `/api/courses` | `{"name":"Python"}` | 201 with the new course ID and trimmed name |
| PATCH `/api/courses/1` | `{"name":"Algorithms"}` | Renamed course |
| DELETE `/api/courses/1` | `{"confirmed":true}` | Removes the course, its managed files, indexes and history |
| DELETE `/api/courses/1/sources/2` | `{"confirmed":true}` | 202 with a rebuild job ID |
| POST `/api/courses/1/rebuild` | `{}` | 202 with a rebuild job ID |
| GET `/api/courses/1/sources` | | `sources` with file names, IDs, types, status, progress, error messages and ready video durations |
| POST `/api/courses/1/sources` | One multipart `file` with header `X-LectureLens: upload` | 202 with import `job_id` |
| GET `/api/imports/{job_id}` | | 202 with the current stage, then `calibrated`. Uploads also return `source_id` and `duplicate`. An empty rebuild returns `empty: true`. |
| GET `/api/media/{source_id}` | | Managed MP4 or PDF with byte ranges |
| GET `/api/media/{source_id}/pages/3` | | Locally rendered PNG for page 3 of a ready PDF |
| GET `/api/health` | | Plain text service name for the launcher |
| GET `/api/status?course_id=1` | | Local embedding model status, index and calibration status and course storage in bytes |
| GET `/api/setup` | | Setup `status` (`idle`, `running`, `ready` or `failed`) and `stage` |
| POST `/api/setup` | `{}` | Starts local model download and index update in the background |
| GET `/api/courses/1/history` | | Up to eight recent distinct questions for the selected course |
| GET `/api/settings` | | Configured local model names, Gemini configured flag and key source (`environment`, `credential manager`, `.env` or empty) |
| POST `/api/gemini/key` | `{"key":"..."}` | Saves or replaces the key in Windows Credential Manager; returns the configured flag and source, never the key |
| DELETE `/api/gemini/key` | `{}` | Removes the saved key; returns the configured flag and source |
| POST `/api/gemini/test` | `{}` | Tests the configured key with one small fixed request; returns `status` (`ok`, `missing`, `invalid_key`, `quota`, `service` or `connection`) and a message. No course data or history. |
| POST `/api/search` | `{"course_id":1,"question":"What is ValueError?","use_cloud":false}` | 202 with `job_id` and a `Location` header. Set `use_cloud` to true only with consent for this question. |
| GET `/api/search/{job_id}` | | 202 with the current `stage` while running, then 200 with `outcome` and `results`. Gemini adds an `answer` array of claims with `text` and `citations` or a failure `message`. |

The workspace sends `"allow_preview": true` on search. With missing or outdated calibration this returns `outcome: "preview"` without a found or not-found decision. Other clients default to requiring calibration. A ready source has stored chunks. Wait for the upload job to finish before searching. [CLI imports](#import-a-course) still use a separate [index command](#search-an-imported-course) after the batch.

To try a prepared course, run the following in another PowerShell window. Replace `1` with the course ID. This records one search in local history.

```powershell
$api = 'http://127.0.0.1:5000/api'
$body = @{course_id = 1; question = 'What is ValueError?'} | ConvertTo-Json
$job = Invoke-RestMethod -Uri "$api/search" -Method Post -ContentType 'application/json' -Body $body
do {
    Start-Sleep -Milliseconds 250
    $result = Invoke-RestMethod -Uri "$api/search/$($job.job_id)"
} while ($result.job_id)
$result | ConvertTo-Json -Depth 4
```

Each `found` result contains `rank`, `score`, `chunk_id`, `source_id`, `file_name`, `source_type`, `snippet` and either `start_sec` and `end_sec` or a one-based `page_no`. Unused location fields are null. A `not_found` response has empty results and the message “This wasn't covered in your material.”

Poll the same job until it finishes. The server accepts one active search and retains up to eight jobs. Results expire five minutes after submission or the last pending poll, or on restart. Polling never adds a history entry.

Errors return an `error` message. HTTP 400 covers invalid input including empty questions or questions over 500 characters. HTTP 404 means an unknown course or unavailable job. HTTP 409 indicates a duplicate course name or a busy course. HTTP 429 means a search is already running. HTTP 503 means search or storage is unavailable. Check the message for missing setup steps.

## Import a course

From the project root, run `.\start.bat` to open an activated Command Prompt. Create a course once, then use its numeric ID. Replace the example paths with your files. For an existing course, start with `list`.

```bat
python -m app.main create "Python"
python -m app.main list
python -m app.main import 1 "D:\Lectures\week 1.mp4" "D:\Lectures\slides.pdf"
python -m app.main status 1
```

Imports run one file at a time on a worker thread. The command waits for the batch to finish. Run `status` in a second activated terminal to see progress, errors and chunk counts. A failed file does not stop the next file. A batch with failures exits with status 1.

Run the same import command after an interruption. Completed files with the same SHA-256 hash in the same course are skipped. An unfinished source retries from its original file and reuses a completed transcript for the same model. An interrupted transcription restarts from the beginning of that video.

- **Videos** require FFprobe, local Whisper Base weights and a working audio track. MP4, MOV, AVI, MKV and WebM are accepted. FFmpeg makes a separate H.264/AAC playback copy when needed. The original input stays unchanged.
- **PDFs** need an unlocked text layer. Blank pages retain their position. The importer skips pages with fewer than 20 characters and splits long pages at paragraph boundaries where possible. There is no OCR.
- **Storage** lives under `data/courses/<course_id>/<source_id>/`. Each source has a managed original. Video transcripts use `transcript.<model>.json`. The database stores passages with either a time range in seconds or a one-based page number.

Use `python -m app.main rename 1 "Python programming"` to rename a course. The command `python -m app.main delete 1` asks for confirmation before removing the course, its records and its managed copies. Keep your own originals outside the managed folder.

## Search an imported course

Embeddings run on the local CPU with BGE-M3 INT8 from `data/models/bge-m3` through ONNX Runtime. Imports and searches never download models; setup must run first. Run the following in the shell opened by `start.bat`, substituting the ID from `list`.

```bat
python -m app.main index 1
python -m app.main search 1 "How do I handle invalid input?" --mode hybrid
python -m app.main search 1 "How do I handle an invalid number?" --mode semantic
python -m app.main search 1 "ValueError" --mode keyword
```

Run the index command after a CLI import batch or an embedding model change. Workspace uploads already run it in the background. The indexer reads existing SQLite passages without retranscribing. It stores both indexes in `data/courses/<course_id>/search.zip`. After indexing, keyword search works without the embedding model.

- **Hybrid** takes up to 20 candidates per method. Reciprocal Rank Fusion adds `1 / (60 + rank)` for each list in which a passage appears. Ranks start at 1. Each chunk appears once, with ties settled by ascending chunk ID. The pipeline keeps 20 candidates and the CLI shows the first five by default.
- **Semantic** uses normalized 1,024-dimensional BGE-M3 vectors and FAISS cosine ranking. It can return close neighbours for unrelated questions.
- **Keyword** uses BM25L and returns passages with matching terms. The tokenizer splits identifiers like `ValueError` into words to match speech transcripts.

The separate modes show up to 20 candidates each. Each result includes a rank, chunk ID, source file, location, score and passage. Scores use different scales across modes. The preview can return irrelevant passages. It does not generate answers, decide whether a topic was covered or populate the final answer log.

### Rerank and decline weak matches

The workspace automatically verifies local files on startup and downloads missing models on first run (about 825 MB for a fresh installation). Use **Retry setup** after an interruption. The CLI equivalent is `.\.venv\Scripts\python.exe -m app.main setup`. Setup downloads and verifies BGE-M3, MiniLM and Whisper Base into `data/models`, then rebuilds course indexes that need it. Once the files are cached, search and transcription run offline. Optional Gemini answers still require a connection.

Workspace uploads automatically estimate a course cutoff with `auto_terms_v1`. The app samples up to eight distinct terms from passages spread across the course. It pairs these lookups with up to five questions whose main topic word is absent from the entire course, preferring questions that share other words with the material. The same hybrid search, reranker and threshold sweep as the CLI run locally. No probe text or results enter student history. If too few terms are available or the sweep cannot distinguish the two groups, the course stays in preview.

These automatic labels are approximate. A topic may be covered under a synonym, and word lookups can be easier than student questions. Use a labelled sweep to replace the estimate for the current course snapshot and a separate human-written set for evaluation. A new upload that changes the course triggers a fresh estimate.

For the indexed CS50 course only, use the development commands below. For another course, substitute its ID and a labelled CSV with both answerable and unsupported questions.

```bat
python -m eval.run_eval --course 1 --questions eval/questions_v1.csv --sweep --apply
python -m app.main search 1 "What is ValueError?" --mode reranked
```

The sweep scores up to 20 hybrid passages per question on CPU. It tests cutoffs between distinct eligible best scores and includes both extremes. Missing exact identifier evidence is a decline at every cutoff. It maximizes the fraction of unsupported questions declined while keeping false declines at or below 15%. Ties favor fewer false declines. The report measures the same questions used to select the cutoff. Use an independent set to assess generalization.

Omit `--apply` to write the dated sweep report without replacing the course's calibration. Applying stores the cutoff, question set, date, index identity and model revision locally. Repeat calibration after changing the course content, model snapshot, retrieval settings or gate decision rule. After the Day 15 update, existing courses require a fresh calibration: repair search in Settings or run a labelled sweep with `--apply`. Missing weights or calibration produce an error. Hybrid preview remains available.

Reranked mode splits identifiers such as `ValueError` into words for MiniLM, keeping the original question and passages intact. If the highest eligible score falls below the cutoff, or a required exact identifier is missing, it prints “This wasn't covered in your material.” Otherwise it cites the best passage and includes shared alternatives when the rankings disagree. Secondary passages must pass the cutoff except for the hybrid winner from the same video when both rankings place it in their top five. Raw scores can be negative.

PDF citations count each page once per file; identical video intervals count once per lecture. Other pages of the leading PDF can appear even when both rankings agree on the first passage. The page must appear in both top-five lists after deduplication. Its best reranked passage must pass the cutoff and contribute meaningful query terms rather than only common words. For a single letter-number label such as `B12`, exact PDF matches (including `B 12` in a passage) take priority across the full reranked candidate list. A missing label is declined; multi-code and formula questions use ordinary selection. Results still have a five-citation default limit.

Completed reranked searches store the question, eligible best score (or null), decision, models, cutoff and displayed chunk IDs in local SQLite history. Evaluation and preview commands leave that history unchanged.

### Check retrieval on the CS50 example

The [development questions](eval/questions_v1.csv) are AI-written drafts for the CS50 Python exceptions lecture named `lecture.mp4`. The timestamps come from its transcript. The formal evaluation requires human-written questions and independent verification.

```bat
python -m eval.run_eval --course 1 --questions eval/questions_v1.csv
```

The script compares all three modes on the same questions and saves a dated JSON file in `eval/results/`. A match requires the same file and an overlapping time interval or the labelled PDF page. The top-five hit rate counts questions with at least one match in the first five. Mean reciprocal rank (MRR) averages the reciprocal of the first matching rank, counting misses as zero. The report includes MRR over the retained list and MRR@5 over the first five. Only answerable questions count toward these metrics. All queries count toward 95th percentile retrieval time.

### Resumable calibration comparison

Use `python -m eval.day15_benchmark --course 1 --questions eval/questions_v1.csv` to compare automatic and labelled reranked retrieval on a disposable database/index copy. Results are checkpointed under ignored `local-only/day15-benchmark/`; rerunning the same command resumes completed queries. See the [Day 15 Windows commands](docs/day-15.md#resumable-windows-benchmark-runner) for matching the optimized development baseline and optional synthetic-only Gemini checks.

### Compare all four search modes

Once the course has a saved calibration, run the same CSV through keyword (A), semantic (B), hybrid (C) and gated reranking (D).

```bat
python -m eval.run_eval --course 1 --questions eval/questions_v1.csv --all
```

The table and dated `day15-dev-*.json` file use the first five displayed slots for every mode. Declines score zero for answerable questions. Hit@5 counts questions with a labelled match. MRR@5 rewards earlier matches. Precision@5 counts matching passages across five slots per answerable question. Citation accuracy uses all shown passages, allowing video starts within 30 seconds of the labelled interval. Repeated explanations outside a single label may count as misses.

For each mode, an empty list counts as a decline. A–C have no calibrated gate. The unsupported-answer rate measures unsupported questions with any passage shown. No generated answer is evaluated. P50, P95 and P99 use nearest-rank timings in seconds for all questions. The JSON includes candidate and displayed chunk IDs, first matching ranks, model versions, calibration source and question digest. It excludes question text and passage text.

Keep calibration and independent evaluation sets separate. Rows marked AI draft identify development data. Other files require authorship verification. Use student wording and check the source and timestamp or page for every answerable question. Include at least 30% unsupported questions, mostly close to covered topics. Run twice and compare all fields except latency.

## Set up a fresh checkout

Use 64-bit Windows 10 or 11 with Python 3.12. Put FFmpeg and FFprobe on PATH before importing videos. Run these commands once from the repository root.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe check.py
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Then run the two commands under **Start here**. The pinned environment includes `av==16.1.0` for compatibility with faster-whisper.

## Development shell and model downloads

Run `.\start.bat` from PowerShell or double-click it. It opens Command Prompt in this folder, activates the virtual environment and loads the three Hugging Face download settings from `.env`. It copies [.env.example](.env.example) when the local file is missing. Use plain, unquoted `KEY=value` lines. Direct Python commands inherit the current shell's environment and do not load this file.

The workspace automatically verifies local files on startup and downloads missing models on first run (about 825 MB for a fresh installation). Use **Retry setup** after an interruption. The CLI equivalent is `.\.venv\Scripts\python.exe -m app.main setup`. Setup downloads and verifies BGE-M3, MiniLM and Whisper Base into `data/models`, then rebuilds course indexes that need it. Once the files are cached, search and transcription run offline. Optional Gemini answers still require a connection.

The defaults in [core/settings.py](core/settings.py) control model size, time windows, overlap and PDF length limits. Phase 1 does not use embeddings, a reranker or an API key.

## Project map

| Path | Purpose |
| --- | --- |
| [app/](app/) | Command-line tools and the local Flask API |
| [core/db/](core/db/) | SQLite connection and [initial schema](core/db/schema.sql) |
| [core/settings.py](core/settings.py) | Local database, course and model paths |
| [core/models.py](core/models.py) | Pinned model downloads and file verification |
| [core/ingest/](core/ingest/) | Video preparation, transcription, PDF extraction, chunking and background import |
| [core/search/](core/search/) | BGE-M3, FAISS, BM25L, rank fusion, MiniLM reranking and relevance gate |
| [core/llm/](core/llm/) | Gemini answers and local evidence validation |
| [ui/](ui/) | Local search workspace, course navigation and media viewer |
| [eval/](eval/) | Draft questions, candidate retrieval checks and dated results |
| [tests/](tests/) | Automated checks and space for small synthetic fixtures |
| `data/` | Private local database, per-course files under `courses/` and cached models under `models/` |

Git ignores `.env`, `.venv/`, `data/`, `local-only/`, lecture videos, PDFs and transcript files. Keep new course materials under `data/` and personal experiments under `local-only/`. Never commit real lecture content, model weights or secrets.

## Next milestone

**Final evaluation pending.** See the [Day 11 development report](docs/day-11.md) and [blank human question collection template](eval/human_questions_template.csv). The six-column collection sheet needs conversion to the evaluation schema before scoring. Keep author names and completed sheets private.

**Progress reports** — [Day 8 · Browser workspace](docs/day-08.md) · [Day 9 · Windows desktop and search repair](docs/day-09.md) · [Day 10 · Gemini answers](docs/day-10.md)

See the [product requirements](PRD.md), [development rules](ProjectAgentRules.md) and [database notes](docs/database.md).
