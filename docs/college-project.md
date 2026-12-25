# LectureLens — College Project Documentation

**Project:** LectureLens — a local-first study search tool for lecture videos and text PDFs

**Student:** Yedla Sai Bhanu

**Team:** 16

**Course:** BCA

**College:** Sri GCSR Degree College, Rajam

**Date:** 24 December 2026

## Abstract

Students revise from long recorded lectures and many PDF files. Finding the one place where a concept was explained means dragging a video slider or flipping through pages. File names say little about the content, and general chat assistants answer from their own training instead of the student's course.

LectureLens lets a student ask a question in plain words and find the exact video timestamp or PDF page where the topic was taught. It runs on a Windows laptop. It converts uploaded lecture videos and text PDFs into searchable passages, uses keyword and meaning-based search together, reranks the best passages and decides whether the course truly covers the question. When the material does not cover a question, it says "This wasn't covered in your material." instead of returning a weak match.

All search, transcription and indexing run on the student's computer. Search and reranking use ONNX models, and faster-whisper uses CTranslate2 for transcription. A local SQLite database stores the passages. An optional Google Gemini answer path runs only when the student ticks a consent box for an individual question. Every generated claim must cite stored passages, and missing credentials, quota or network errors never hide the local sources.

## 1. Introduction

A typical college subject has hours of recorded lectures and dozens of PDF notes. A student who remembers only the idea, not the slide number or timestamp, has no fast way to locate it. Ctrl+F searches one PDF at a time and cannot search spoken words. A web chat assistant can sound confident even when it does not know the course material.

LectureLens solves this with a local course library. The student creates a course, adds lecture videos and text PDFs, and waits while LectureLens prepares the material. The application extracts PDF text, transcribes lecture audio, splits the text into passages that keep their page number or time range, builds keyword and vector indexes, and estimates a relevance cutoff. The student then asks questions and opens the matching page or timestamp.

## 2. Objectives

- Turn a course's lecture videos and text PDFs into one searchable collection with a location for every passage.
- Find the right place using meaning and exact words together, with the best match first.
- Decline unsupported questions instead of showing an unrelated passage or inventing an answer.
- Run search, transcription and indexing fully on the student's own computer.
- Give optional AI answers with verifiable citations and keep local sources visible when the cloud path fails.
- Measure retrieval quality honestly with automated checks and a separate human-written question set.

## 3. Scope

**In scope:** courses, video and text PDF import, English transcription with Whisper Base, keyword plus semantic search, reranking, calibrated not-found decisions, optional Gemini answers with local evidence checks, PDF and video viewers, storage tools, repair and deletion, and a Windows desktop window using WebView2.

**Out of scope:** OCR for scanned PDFs, languages other than English, accounts and sharing, live recording, summaries, quizzes, flashcards, GPU acceleration and an Android app.

## 4. System Architecture

LectureLens has four layers:

1. **Display layer:** `LectureLens.pyw` starts the local service and opens one WebView2 window. The same interface also works in a browser at `http://127.0.0.1:5000`.
2. **Local API:** a Flask service handles courses, uploads, jobs, search, media ranges, rendered PDF pages, setup, settings, cleanup and deletion.
3. **Core pipelines:** the ingest pipeline extracts PDF text, prepares video, transcribes audio, chunks text and stores passages. The search pipeline builds BM25L and BGE-M3/FAISS indexes, fuses candidates, reranks with MiniLM and applies the calibrated relevance gate.
4. **Local storage:** SQLite stores courses, sources, passages, history and settings. Managed copies, index archives and the embedded model files stay in the local `data/` folder.

The generated Mermaid diagram in [architecture.md](architecture.md) shows these layers, the embedded ONNX models and the optional Gemini path.

### Embedded models and optional Gemini

| Component | Where it runs | Purpose |
| --- | --- | --- |
| BGE-M3 INT8 (ONNX Runtime) | Local CPU | 1,024-dimensional passage and question embeddings for semantic search. |
| BM25L | Local CPU | Keyword and identifier search that works without the embedding model. |
| MiniLM-L6-v2 (ONNX Runtime) | Local CPU | Reranks hybrid candidates and gives the score used by the relevance gate. |
| Whisper Base | Local CPU | Transcribes lecture audio on import. |
| Gemini 3.1 Flash-Lite | Optional cloud | Generates cited answer claims only for a question with consent. |

The three model files total about 825 MB. First-run setup verifies local files, checks free disk space, downloads missing files with resume support and retries failed transfers. After setup, import, search, playback and repair work offline. Gemini is off by default. Save a key in Settings → AI Answers (Windows Credential Manager), or set `GEMINI_API_KEY` in the environment or local `.env` file.

## 5. Methodology

- **Data preparation:** PDF pages with a text layer are split at paragraph boundaries; blank pages keep their position; pages with fewer than 20 characters are skipped. Videos are converted to a playback copy with FFmpeg when needed and transcribed in windows with overlap. Scanned PDFs are rejected with a clear message because OCR is not supported.
- **Retrieval:** hybrid search combines up to 20 BM25L candidates and up to 20 semantic candidates with Reciprocal Rank Fusion. MiniLM reranks up to 20 passages.
- **Not-found decision:** a cutoff is estimated on device with `auto_terms_v1`, or set from a labelled sweep. A search only returns a final decision when calibration is current; otherwise the workspace shows preview suggestions and labels search as not ready.
- **Answer validation:** every Gemini claim needs a verbatim excerpt from a cited passage, and numeric tokens are checked against that excerpt. Failure leaves the sources visible with a short message.
- **Evaluation:** `eval/run_eval.py` measures Hit@5, MRR@5, citation accuracy, decline rates and latency. AI-draft development questions are kept separate from the independent human-written set.

## 6. Main Features

- Course library with create, rename and confirmed delete.
- Drag-free file picker upload for MP4, MOV, AVI, MKV, WebM and text PDF files.
- Structured import stages with current and overall progress, duplicate detection, failed-import retry and progress that stays visible after the dialog closes.
- PDF viewer with cited page, page arrows, zoom controls and "Open original PDF".
- Video viewer with passage timestamps and playback starting two seconds before the match.
- Search results grouped by PDF or lecture, with match switching and recent question history.
- Optional AI answers with numbered clickable citations, local evidence checks and Copy answer with file names and locations.
- Settings with Appearance (System, Light, Dark), AI Answers, Search and Processing, Storage, Help and About.
- Storage breakdown, shared model usage, free disk space, cleanup of temporary files and repair of the search index.
- Keyboard access with `/` and Ctrl+K for the search box, arrow keys for PDF pages, Escape to close dialogs and focus restoration after dialogs close.
- Responsive layout: the sidebar becomes a drawer on narrow windows.

## 7. Testing and Verification

The automated suite covers database setup, PDF and video import, transcription configuration, chunking, indexing, search modes, reranking, calibration, evidence validation, the local API, setup status and storage tools.

| Check | Result |
| --- | --- |
| Full regression suite (`pytest -q`) | 122 passed |
| JavaScript syntax check (`node --check ui/static/js/workspace.js`) | Passed |
| Day 14 isolated backend checks (16 checks in temporary storage) | 16 passed |
| Real desktop workflow checks | Completed in WebView2 on Windows, including narrow layout and themes |
| Browser preview checks | Keyboard shortcuts, focus restoration, PDF link updates and 420 px layout confirmed |

Day 14 checks covered fresh setup states, download resume, corrupt partial download restart, PDF and scanned PDF import, video import, duplicate upload, failed import retry, offline search and media, Gemini opt-in, missing key and mocked quota fallback, index repair, restart persistence, and deletion with confirmation, lock, rollback and preservation of originals. Two UI defects found during the checks were fixed: stale task and repair messages after file removal, and a stale empty-state message during the first import of a course.

## 8. Results and Evaluation Status

The development evaluation flow is implemented. `eval/questions_v1.csv` contains AI-written draft questions for the CS50 Python lecture used during development. These are not suitable for final scoring. The independent evaluation remains pending until at least 60 human-written questions with source labels, including at least 30% unanswerable questions, are collected. The blank collection template is `eval/human_questions_template.csv`. Author names and completed sheets stay private.

## 9. Limitations

- Scanned PDFs are not supported because there is no OCR.
- English is the only supported language in this version.
- Automatic calibration is approximate. A labelled sweep gives a better cutoff for a course snapshot.
- The first setup downloads about 825 MB of models and needs internet.
- Optional Gemini answers depend on network access, a valid key and quota.
- The Windows executable and installer are planned for later project days.
- A possible irrelevant secondary citation or miss on ambiguous questions must be checked against the independent human set.

## 10. Future Scope

- Independent human evaluation and retrieval tuning from those results.
- Encrypted storage of the Gemini key in Windows Credential Manager, with a key test in AI Answers.
- Packaging as a signed Windows executable and installer using the Page Turn artwork.
- Clean-machine testing on Windows without Python installed.
- OCR for scanned PDFs, multilingual support and an Android companion in later versions.

## 11. Conclusion

LectureLens gives students a practical way to search their own lectures and PDFs in plain language. Local ONNX models, SQLite and a local Flask service keep the material on the student's computer, while optional Gemini answers add explanations with citations that can be checked. The project now has a working desktop workflow, a tested backend and a clear path to independent evaluation and packaging.

## References

1. LectureLens Product Requirements Document, version 0.1, `PRD.md`.
2. LectureLens project README, `README.md`.
3. LectureLens architecture diagram, `docs/architecture.md`.
4. Day 14 progress report, `docs/day-14.md`.
5. Day 13 progress report, `docs/day-13.md`.
