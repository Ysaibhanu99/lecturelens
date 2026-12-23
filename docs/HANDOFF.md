# Handoff — 2026-12-23

Goal: finish Day 12 Settings grouping and onboarding items from `normal.md`.

Verified state:
- Settings dialog has Appearance, AI Answers, Search and Processing, and Storage sections. AI Answers shows whether the Gemini key is set.
- No-course view is a welcome screen that explains local search and optional Gemini answers.
- Model setup progress and retry appear in the workspace banner and Settings. Setup stays clickable only while idle or failed.
- Upload dialog shows stage text and a progress bar from job progress. PDF sources now report progress.
- Duplicate and failed-file notices include recovery steps. Course-ready messages are explicit.
- Course storage appears in the header summary; `/api/courses/<id>/sources` returns `storage_bytes`.
- `normal.md` Day 12 boxes are checked.

Checks: `.venv/Scripts/python.exe -m pytest -q` passed 117 tests. `node --check ui/static/js/workspace.js` passed. UI was not viewed in a browser or desktop window.

Next: Day 13 desktop polish.
