# LectureLens — Day 13 Progress Report

## Desktop polish

Settings now has **Help** and **About** sections. Help gives first-run, scanned PDF, preview-mode, repair and Gemini steps. About explains local search, optional Gemini answers and the local data folder.

The course view has a clear empty state for a new course and a message when no material is ready. The header shows **Full search ready**, **Preview only**, **No material yet** or **Set up models**. A preview or missing index shows a Repair search banner that runs the same repair action as Settings → Storage.

Keyboard shortcuts: `/` or Ctrl+K focuses the search box, and Left/Right arrows turn PDF pages in the viewer. Dialogs now restore focus to the control that opened them, with a fallback to the course heading. Focus outlines, labels and `aria-keyshortcuts` are present. Dialog content scrolls on short windows, dialogs have a height limit and action rows wrap. Input borders and surfaces use theme-aware colors.

Installer artwork is in `installer/`: a 164 × 314 wizard image, a 55 × 58 wizard image and a setup icon. The bitmaps use the Page Turn Midnight and soft white colors from the tracked logo kit. `installer/README.md` lists the Inno Setup directives. The installer script itself is planned for Day 18.

## First run and Settings

`/api/setup` now reports each model (BGE-M3, MiniLM, Whisper Base) with readiness and downloaded/total bytes, plus overall downloaded and remaining MB, free disk space, enough-space status and any `.part` files kept for resume. Setup checks free disk space before downloading and warns before a download starts. Low-space warnings link to Settings → Storage. The setup button shows Download, Resume or Retry by state. When local search is ready, the banner says that Gemini answers are optional and offers a Go to workspace button.

Settings → Search and Processing lets the user select a supported Whisper model and saves it through `PATCH /api/settings`. The embedding model is marked read-only. Storage explains each calibration state.

Missing Gemini key errors point to Settings → AI Answers. Search results show an Open AI Answers button for those errors. Local sources stay visible when Gemini has no key or quota runs out.

## Imports, recovery and storage

Import jobs now return structured values: `step`, `completed`, `total`, stage `progress`, `overall` progress and a `steps` list with pending, active and done states. The UI no longer parses percentages from message text. It shows completed, active and pending stages, shows a percentage only for measurable work, and keeps stage progress separate from overall progress. The dashboard task panel keeps the stages and final message after the upload dialog closes.

Failed imports have a Retry action. It reuses the saved managed original and keeps the original file name. Scanned PDF errors explain that LectureLens has no OCR and suggest a text PDF or typed notes.

Course sources return each file's managed size and a storage breakdown: videos, PDFs, transcripts, search index and unused temporary files. `/api/status` adds shared model storage and free disk space. Settings → Storage shows the breakdown, an **Open storage folder** action and a confirmed **Remove unused files** action. Incomplete model downloads are listed and kept for resume. Cleanup removes only temporary files and retired `.del-*` folders. Originals, indexes and resume files stay.

## Development checks

`.venv/Scripts/python.exe -m pytest -q` passed 121 tests (117 before; added checks for model status, disk-space preflight, settings update, failed-import retry, storage breakdown, cleanup and Open storage folder). `node --check ui/static/js/workspace.js` passed.

The UI was not viewed in a browser or WebView2 desktop window. Theme contrast, tab order, focus restoration, small-window layout, keyboard shortcuts and the desktop workflows still need manual inspection. The installer artwork was not yet used by an Inno Setup script.
