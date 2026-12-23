# ProjectAgentRules.md — Rules for AI coding assistants on LectureLens

Read this file fully before changing anything. The product requirements are in `PRD.md`. If this file and the PRD disagree, stop and ask the owner. Do not choose silently.

## 1. What this project is

LectureLens is an offline Windows desktop app. A student adds lecture videos and text PDFs to a course, asks a question in plain words, and gets the exact video timestamp or PDF page where the topic was taught. If nothing relevant exists, it says exactly: `This wasn't covered in your material.`

The pipeline runs transcription or PDF extraction, chunking, hybrid search, fusion, reranking and the not-found check before answer generation. **An LLM must generate every answer from retrieved course evidence.** Use local generation by default and require consent for cloud processing. Validate citations before showing an answer. If generation fails, label the passages as sources and show that the answer is unavailable (FR-27 to FR-31).

Owner: Yedla Sai Bhanu. The owner is a BCA student who knows Flask, vanilla HTML/CSS/JavaScript and SQL, so keep code simple and readable.

## 2. Non-negotiable rules

Never break these. If a task seems to require breaking one, stop and explain.

1. **Not-found comes first.** The decision to say "not covered" is made from the reranker score before any text is generated. Skip answer generation for not-found results and uncalibrated previews.
2. **Citations come from the database.** A citation (source, time range or page) is always read from chunk metadata. A language model never writes, edits or guesses a citation.
3. **Nothing invented.** Every source is a stored chunk. Ground each generated answer in those sources. Never add placeholder or sample results to the real code path.
4. **Offline by default.** The search preview may contact local Ollama only at `127.0.0.1:11434` with an installed local embedding model. External calls are limited to first-run model downloads and explicitly consented cloud mode. No telemetry, analytics or update checks.
5. **No secrets in the repo.** API keys never go in code, config files in the repo, logs, the database, or test fixtures.
6. **A chunk has exactly one kind of location:** a time range (`start_sec`, `end_sec`) or a `page_no`. Never both, never neither.
7. **Originals are untouched.** Never modify or delete a user's video or PDF except when the user explicitly deletes that source or course.
8. **Never fabricate results.** Do not invent evaluation numbers, test outcomes, timings or file contents. If you did not run it, say you did not run it.
9. **The database is the source of truth.** FAISS and BM25 indexes must be rebuildable from it.
10. **The server listens on 127.0.0.1 only.**

## 3. Tech stack (do not swap without asking)

- Python 3.12, Windows 10/11, CPU only (no CUDA assumptions).
- Backend: Flask. Database: SQLite (`sqlite3`, foreign keys ON).
- Speech to text: `faster-whisper` (CPU, int8). Audio decoding uses the `av` package, which is pinned to 16.x. Do not upgrade it.
- PDF text: PyMuPDF (`import pymupdf`).
- Embeddings use local Ollama BGE-M3. MiniLM reranking uses cached `fastembed` weights on CPU (ONNX). Standalone embeddings remain planned. Vector index: `faiss-cpu`. Keyword search: BM25L from `rank_bm25`.
- Frontend: plain HTML, CSS and JavaScript. No React, Vue, npm build step or CSS framework unless the owner asks.
- Desktop: `pywebview`. Packaging: PyInstaller, then Inno Setup.
- Do NOT add PyTorch, sentence-transformers, LangChain, LlamaIndex, Chroma or any vector database. Installer size and simplicity matter.
- Before adding any new dependency: say why, name the lighter alternative you rejected, wait for approval, then add it with a pinned version to `requirements.txt`.

## 4. Planned repository layout

Keep to this layout. Update this section when it changes.

```
lecturelens/
  AGENTS.md
  ProjectAgentRules.md
  PRD.md
  README.md
  .env.example            # start.bat creates the ignored .env when missing
  .gitignore
  pytest.ini              # collect tests under tests/
  requirements.txt        # pinned, from pip freeze
  start.bat               # opens the venv
  LectureLens.pyw         # Windows launcher using the project venv
  docs/database.md        # schema history
  docs/day-08.md          # local workspace and automatic calibration
  docs/day-09.md          # Windows desktop, citation navigation and search repair
  docs/day-11.md          # development results and pending independent evaluation
  docs/day-10.md          # opt-in Gemini answers and live checks
  docs/LectureLens-Page-Turn.zip  # logo kit and usage guide
  local-only/             # ignored experiments, reports and sample materials
  app/                    # Flask app and routes
    main.py               # course, import, search and local server CLI
    desktop.py            # local server lifecycle and WebView2 window
    api.py                # Flask workspace, courses, imports, media, history and search
  core/
    ingest/               # video.py, transcribe.py, pdf_text.py, chunker.py, importer.py
    search/               # embed.py, bm25.py, fusion.py, rerank.py, gate.py, pipeline.py
    llm/                  # cloud.py (provider-agnostic generate), validate.py
    db/                   # schema.sql, repo.py
    settings.py
  ui/                     # templates/index.html, templates/icons.html, static/css/workspace.css and static/js/workspace.js
    static/brand/         # Page Turn symbol, favicon, touch icon and Windows icon
  eval/                   # questions_v1.csv, run_eval.py, metrics.py, results/
  tests/
  data/                   # gitignored: lecturelens.db, courses/, models/, webview/
```

## 5. Commands

These are the intended commands. Keep this list accurate as code appears. Do not claim a command works unless you ran it.

```
cd C:\Projects\lecturelens
.venv\Scripts\activate
pytest -q                                   # run all tests
python -m app.main                          # initialize local storage
python -m app.main serve                    # local workspace and API at 127.0.0.1:5000
python -m app.desktop                       # Windows desktop workspace
python -m app.main list                     # show course IDs
python -m app.main create "Python"           # create a course
python -m app.main import 1 lecture.mp4      # use an existing course ID and local file
python -m app.main status 1                  # inspect source progress and errors
python -m app.main index 1                   # rebuild both course indexes
python -m app.main search 1 "ValueError" --mode keyword
python -m app.main search 1 "How do I handle invalid input?" --mode semantic
python -m app.main search 1 "How do I handle invalid input?" --mode hybrid
python -m eval.run_eval --course 1 --questions eval/questions_v1.csv
python -m eval.run_eval --course 1 --questions eval/questions_v1.csv --sweep --apply
python -m app.main search 1 "What is ValueError?" --mode reranked

python -m eval.run_eval --course 1 --questions eval/questions_v1.csv --all
pip freeze > requirements.txt               # only after a verified working install
```

## 6. Defaults from the PRD (settings, not hard-coded constants)

- Video chunks: whole Whisper phrases, 30 to 60 s windows, about 10 s overlap. Never cut a phrase.
- PDF chunks: one per page; skip pages under 20 characters; split pages over 2,000 characters at paragraph breaks, same `page_no`.
- Retrieval: 20 from each search, RRF k = 60, rerank 20, consider up to 5. Use the shared citation selection in `pipeline.displayed` for live search, sweeps and evaluation.
- Video jump: start 2 s before `start_sec`, never below 0.
- Times stored as seconds (one decimal), shown as `mm:ss` or `h:mm:ss`. Pages are 1-based.
- The not-found threshold belongs to one reranker model. If the model changes, the threshold is invalid until recalibrated.

## 7. Coding conventions

- Small functions, clear names, type hints on public functions, short docstrings that say what and why.
- Use `pathlib.Path` for every path. Windows paths contain spaces and backslashes, so never build paths by string concatenation.
- Open text files with `encoding="utf-8"`.
- SQL: parameterised queries only. Never build SQL with f-strings.
- Validate user input at the API boundary (file type, question length of 500 characters or fewer, course exists).
- Validate media paths so a request can never read a file outside the data folder.
- Log with the `logging` module. Never log API keys or full course text.
- Long work (transcribing, embedding) runs in a background thread. Never block a Flask request on it.
- Workspace uploads index and run a provisional course-specific sweep in the background. Keep a valid calibration on duplicate uploads. Retain saved passages and allow retries after failure. CLI batches still index separately.
- POST /api/search submits one reranked search. Poll its Location with GET. Only the worker runs the pipeline and writes the decision. With explicit allow_preview, missing or stale calibration permits only a labelled preview with no history or decision. PDF citations follow FR-16 across distinct pages. Require a matching excerpt per citation and check numbers before returning any generated claim.
- Each source is written to the database in one transaction so a crash leaves no half-written chunks.
- Frontend JavaScript: plain `fetch`, no inline secrets, no external CDN (the app must work offline).
- Comments explain why, not what. Do not leave dead code or commented-out blocks.

## 8. Testing rules

- Every module in `core/` gets a test file in `tests/`. Write the test with the change, not later.
- Required tests include: chunker output (one location type per chunk, no cut phrases, overlap), RRF ordering, the not-found gate (unrelated questions must return not_found), cloud citation validation (an unknown `[C<id>]` rejects the answer), and a mock cloud provider that fails if called on a not-found result.
- Use small fixture files (a few seconds of audio, a 2-page PDF). Never commit real lecture videos or PDFs.
- Run `pytest -q` before saying a task is done, and report the actual output.
- Never delete or weaken a failing test to make it pass. Fix the code or explain why the test is wrong.

## 9. Evaluation integrity

- Evaluation results are produced only by `eval/run_eval.py`. Never edit a result file by hand.
- Never tune the threshold, chunk size or any parameter by looking at the final results and then reporting those same results as if untouched. If parameters were tuned on a question set, say so.
- Always report not-found accuracy together with the false-decline rate.
- Keep AI drafts and synthetic checks labelled as development results. The blank eval/human_questions_template.csv is for collection only.
- Every reported number carries its configuration, model names, threshold and question-set version.
- Do not write evaluation questions that copy transcript sentences. Questions must use student wording.
- Automatic term probes are provisional calibration inputs only. Keep them out of history and separate from human-written evaluation.

## 10. Data rules

- Schema changes go through `core/db/schema.sql` plus a migration note. Do not edit the live database by hand.
- Chunk text is trimmed and whitespace-collapsed only. Never summarise, reword or correct it.
- Deleting a course deletes its records, files and indexes together.
- `data/` is gitignored. Do not commit databases, media, models or indexes.

## 11. How to work

- Work in small steps. One logical change per commit, with a message that says what and why.
- Before a big change, state the plan in a few lines and wait for approval.
- Ask when a requirement is ambiguous. Do not guess on anything that affects the rules in section 2.
- Do not refactor, rename or reformat code unrelated to the task.
- Do not add features that are not in the PRD. Android, OCR, multilingual support, accounts and summaries are out of scope.
- If you hit an error, show the real error text, explain the cause, and fix the cause. Do not hide it with a broad `except`.
- When you finish, report: what changed, which files, what you ran and its real output, and anything left undone or uncertain.
- Never claim something works because it should. Say what you actually verified.

## 12. Definition of done for any change

1. It satisfies the PRD requirement it targets (name the ID, for example FR-09).
2. Tests for it exist and `pytest -q` passes.
3. None of the rules in section 2 is broken.
4. No new dependency was added without approval.
5. This file and the PRD are updated if behaviour or layout changed.

## 13. Things never to do

- Keep course text and questions on the device unless the student explicitly enables cloud mode.
- Never hard-code a threshold, model name, API key or absolute path.
- Never use `eval`, `exec` or `shell=True` with user-supplied values. Call FFmpeg with an argument list.
- Never upgrade pinned packages "to be safe".
- Never generate or insert sample data into the user's real database.
