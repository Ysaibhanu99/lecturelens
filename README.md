# LectureLens

LectureLens is a Windows study tool in development. The goal is to search a course's recorded lectures and text PDFs in plain English, then jump to the relevant video timestamp or PDF page. If the course has no strong match, the planned response is “This wasn't covered in your material.”

**Phase 1 — offline import.** The command line can manage courses, transcribe English videos and extract text from PDFs. It stores passages and their locations in SQLite. Search, the desktop window and optional cloud answers are still planned.

## Start here

On a configured machine, open PowerShell in the project folder and run

```powershell
.\.venv\Scripts\python.exe -m app.main
.\.venv\Scripts\python.exe -m pytest -q
```

The first command creates the local folders and SQLite tables, prints the database path and exits. Running it again preserves existing rows. Tests use temporary databases and require no network, models or course files. The media integration test uses FFmpeg and FFprobe when present.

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

Database setup, PDF import and tests require no model download. Video import loads faster-whisper from the local Hugging Face cache on CPU using INT8. The importer never downloads missing models. If Base is missing, use the following optional one-time command only when online.

```bat
python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
```

The defaults in [core/settings.py](core/settings.py) control model size, time windows, overlap and PDF length limits. Phase 1 does not use Ollama, embeddings, a reranker or an API key.

## Project map

| Path | Purpose |
| --- | --- |
| [app/](app/) | Command-line tools and a reserved module for the Flask API |
| [core/db/](core/db/) | SQLite connection and [initial schema](core/db/schema.sql) |
| [core/settings.py](core/settings.py) | Local database, course and model paths |
| [core/ingest/](core/ingest/) | Video preparation, transcription, PDF extraction, chunking and background import |
| [core/search/](core/search/) | Planned FAISS and BM25 retrieval, rank fusion, reranking and relevance checks |
| [core/llm/](core/llm/) | Planned opt-in answers and citation validation |
| [ui/](ui/) | Folders for HTML templates, CSS and JavaScript |
| [eval/](eval/) | [Question set header](eval/questions_v1.csv), future evaluation scripts and results |
| [tests/](tests/) | Automated checks and space for small synthetic fixtures |
| `data/` | Private local database, per-course files under `courses/` and cached models under `models/` |

Git ignores `.env`, `.venv/`, `data/`, `local-only/`, lecture videos, PDFs and transcript files. Keep new course materials under `data/` and personal experiments under `local-only/`. Never commit real lecture content, model weights or secrets.

## Next milestone

Verify the imported lecture against its actual slides and write labelled evaluation questions before tuning retrieval. Phase 2 builds the search indexes from the stored chunks.

See the [product requirements](PRD.md), [development rules](ProjectAgentRules.md) and [database notes](docs/database.md).
