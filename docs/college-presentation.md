# LectureLens — College Presentation

A slide-by-slide outline for a 10 to 12 minute project presentation. The matching PowerPoint file is saved in `local-only/Documentation/LectureLens — College Presentation.pptx`.

## Slide 1 — Title

- **LectureLens:** Search your lectures and PDFs in plain English
- Yedla Sai Bhanu, Team 16, BCA
- Sri GCSR Degree College, Rajam
- 2026

**Speaker note:** Introduce the project in one sentence: a study search tool that finds the exact video timestamp or PDF page for a question.

## Slide 2 — The problem

- Lectures run for hours; PDFs have many pages.
- Ctrl+F searches one PDF only and cannot search spoken words.
- Chat assistants answer from general training, not the course material.
- Students waste time dragging sliders and flipping pages.

**Speaker note:** Give a short example: "Where did the lecturer explain ValueError?" You usually remember the idea, not the timestamp.

## Slide 3 — The solution

- Create a course and add lecture videos and text PDFs.
- Ask a question in your own words.
- Get the matching passage, PDF page or video time.
- If the course lacks the topic: "This wasn't covered in your material."

**Speaker note:** Stress that the answer comes from the student's own material and always links back to the source.

## Slide 4 — Objectives

- Search videos and PDFs together with one question.
- Combine exact words and meaning.
- Decline questions that the material does not cover.
- Run locally and offline on a Windows laptop.
- Offer optional AI answers with checked citations.

## Slide 5 — Scope

- **In scope:** courses, PDF and video import, English transcription, local search, reranking, not-found checks, PDF and video viewers, optional Gemini answers.
- **Out of scope:** OCR, other languages, accounts, summaries and quizzes.
- **Future:** installer, Windows executable, human evaluation, OCR.

**Speaker note:** Say plainly that scanned PDFs are refused with a clear message because the project does not do OCR.

## Slide 6 — System architecture

Show the diagram from `docs/architecture.md`:

- Display layer: WebView2 desktop window or browser.
- Local Flask API on `127.0.0.1:5000`.
- Ingest pipeline: PDF text, FFmpeg video preparation, Whisper Base transcription, chunking.
- Search pipeline: BGE-M3 embeddings with FAISS, BM25L keywords, reciprocal rank fusion, MiniLM reranking, calibrated gate.
- Storage: SQLite, managed course files, `search.zip`, embedded model files.
- Optional Gemini path: only with per-question consent.

**Speaker note:** Point at the local boundary. BGE-M3 and MiniLM use ONNX Runtime on the CPU. Whisper Base uses CTranslate2 through faster-whisper. Gemini is drawn with a dotted line because it is optional.

## Slide 7 — How import works

- Managed copy keeps originals outside the app untouched.
- Duplicate files are detected by SHA-256.
- PDF text keeps page numbers; video text keeps timestamps.
- Progress shows stages, counts and overall progress.
- Scanned PDFs and failed imports explain the recovery step; retry reuses the saved original.

## Slide 8 — How search works

- Keyword search: BM25L with identifier splitting for words like ValueError.
- Meaning search: BGE-M3 vectors ranked by FAISS.
- Fusion: Reciprocal Rank Fusion takes the best candidates from both lists.
- Reranking: MiniLM scores up to 20 candidates.
- Relevance gate: cutoff from automatic calibration or a labelled sweep.
- No current calibration: preview mode, not a final decision.

## Slide 9 — Optional AI answers

- Off by default. The student ticks the Gemini box for one question.
- Sends the question and up to five labelled passages to Gemini 3.1 Flash-Lite.
- Local checks require a verbatim supporting excerpt and correct numbers.
- Citations open the exact PDF page or video timestamp.
- Copy answer includes file names and locations.
- Missing key, quota or connection problems leave the local sources visible.

## Slide 10 — Desktop experience

- One WebView2 window started by `LectureLens.pyw`.
- Light, Dark and System themes.
- PDF viewer with page arrows, zoom and Open original PDF.
- Video playback starts two seconds before the match.
- Keyboard shortcuts: `/` or Ctrl+K for search, arrow keys for PDF pages, Escape closes dialogs.
- Narrow windows turn the sidebar into a drawer.

## Slide 11 — Storage, repair and privacy

- All files and history stay in the local `data/` folder.
- Settings shows indexed passages, calibration, storage by type, model size and free disk space.
- Repair rebuilds the index from saved passages without retranscribing.
- Cleanup removes only temporary files and retired folders.
- Delete course or remove file needs confirmation; locked files stop safely and originals stay.

## Slide 12 — Testing and evidence

- 122 automated tests pass.
- JavaScript syntax check passes.
- 16 isolated Day 14 checks pass in temporary storage.
- Manual checks in the desktop window cover imports, search, PDF and video viewers, settings, restart and deletion.
- Demonstration screenshots use sample materials, not private course files.

**Speaker note:** Mention two defects found and fixed during Day 14 checks: stale task and repair messages after file removal, and a stale empty-course message during the first import.

## Slide 13 — Limitations and future work

- No OCR for scanned PDFs; English only.
- Automatic calibration is approximate; labelled data is better.
- Internet needed for first model download and optional Gemini answers.
- Pending: independent human evaluation, secure key storage, Windows executable and installer.
- Final scoring requires at least 60 human-written questions, with at least 30% unanswerable.

## Slide 14 — Conclusion

- LectureLens finds the right moment in a lecture or page in a PDF.
- It keeps the student's material on their own computer.
- It refuses to guess when the material does not cover the question.
- Optional AI answers stay grounded in cited passages.
- Thank you. Questions?

**Speaker note:** End with a short live demonstration if the venue allows it: open the sample course, search "What do enzymes do?", open page 3, then play a video passage.
