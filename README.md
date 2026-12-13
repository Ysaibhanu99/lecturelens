# LectureLens

LectureLens is a Windows study tool in development. The goal is to search a course's recorded lectures and text PDFs in plain English, then jump to the relevant video timestamp or PDF page. If the course has no strong match, the planned response is “This wasn't covered in your material.”

**Current milestone — local storage and project setup.** The database and development environment are ready. Course import, search, the desktop window and optional cloud answers are still planned.

## Start here

On a configured machine, open PowerShell in the project folder and run

```powershell
.\.venv\Scripts\python.exe -m app.main
.\.venv\Scripts\python.exe -m pytest -q
```

The first command creates the local folders and SQLite tables, prints the database path and exits. Running it again preserves existing rows. The tests use temporary databases and require no network, models or course files.

## Set up a fresh checkout

Use 64-bit Windows 10 or 11 with Python 3.12. Install FFmpeg before working on video conversion. Run these commands once from the repository root.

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

No API key, Ollama service or model download is needed for database setup or tests. Keep credentials outside the project.

## Project map

| Path | Purpose |
| --- | --- |
| [app/](app/) | Storage startup and a reserved module for the Flask API |
| [core/db/](core/db/) | SQLite connection and [initial schema](core/db/schema.sql) |
| [core/settings.py](core/settings.py) | Local database, course and model paths |
| [core/ingest/](core/ingest/) | Planned transcription, PDF extraction, chunking and background import |
| [core/search/](core/search/) | Planned FAISS and BM25 retrieval, rank fusion, reranking and relevance checks |
| [core/llm/](core/llm/) | Planned opt-in answers and citation validation |
| [ui/](ui/) | Folders for HTML templates, CSS and JavaScript |
| [eval/](eval/) | [Question set header](eval/questions_v1.csv), future evaluation scripts and results |
| [tests/](tests/) | Automated checks and space for small synthetic fixtures |
| `data/` | Private local database, per-course files under `courses/` and cached models under `models/` |

Git ignores `.env`, `.venv/`, `data/`, `local-only/`, lecture videos, PDFs and transcript files. Keep new course materials under `data/` and personal experiments under `local-only/`. Never commit real lecture content, model weights or secrets.

## Next milestone

Build the ingestion pipeline against [FR-07 through FR-09](PRD.md#62-ingestion). Start with tests that turn complete transcript phrases into overlapping passages and preserve the page number on every PDF passage. Each stored passage needs exactly one location type. Keep the original course files unchanged.

See the [product requirements](PRD.md), [development rules](ProjectAgentRules.md) and [database notes](docs/database.md).
