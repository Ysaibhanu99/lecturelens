# Handoff — 2026-12-23

Goal: replace Ollama embeddings with pinned local ONNX BGE-M3 and add one-time model setup.

Verified state:
- `core/models.py` downloads and verifies BGE-M3, MiniLM and Whisper Base from pinned Hugging Face revisions.
- `core/search/embed.py` embeds on CPU with ONNX Runtime, CLS pooling and unit vectors; `core/ingest/transcribe.py` uses verified local Whisper files.
- `core/ingest/importer.py` `prepare_models` installs models and rebuilds outdated course indexes.
- `app/api.py` adds `GET/POST /api/setup`; `app/main.py` adds `setup`; Settings UI shows model status and a download button.
- README updated for setup.

Checks: `.venv/Scripts/python.exe -m pytest -q` passed 117 tests. Live `embed.embed` on the local BGE-M3 model returned two normalized 1024-d vectors. The workspace now starts setup automatically.

The clean model download and resume check passed. Three local indexes were rebuilt and recalibrated from saved passages.
