# LectureLens Architecture

LectureLens is a local-first Windows study tool. The student interface talks only to a Flask service on `127.0.0.1:5000`. Local search and reranking use ONNX models, while transcription uses faster-whisper with CTranslate2 on the CPU. Google Gemini is an optional cloud path that runs only when the student ticks the consent box for one question.

## System diagram

```mermaid
flowchart TB
  user["Student on a Windows laptop"]

  subgraph display["Display layer"]
    launcher["LectureLens.pyw launcher<br/>app/desktop.py starts the local server and opens WebView2"]
    browser["Edge or Chromium tab<br/>http://127.0.0.1:5000"]
    ui["Local web interface<br/>ui/templates/index.html, ui/static/js/workspace.js, workspace.css"]
    launcher --> ui
    browser --> ui
  end

  user --> launcher
  user --> browser

  subgraph api["Local API and job control"]
    flask["Flask API<br/>app/api.py on 127.0.0.1:5000"]
    jobs["Background import, search and rebuild jobs"]
  end

  ui -->|"HTTP and JSON"| flask
  flask --> jobs

  subgraph ingest["Ingest pipeline - core/ingest"]
    importer["Importer - managed copy, duplicate check, retry, lock"]
    pdf["PDF text extraction<br/>pdf_text.py - text layer only, no OCR"]
    video["Video preparation<br/>video.py - FFmpeg and FFprobe"]
    asr["Transcription<br/>transcribe.py - Whisper Base"]
    chunk["Chunking with page or time range<br/>chunker.py"]
    importer --> pdf --> chunk
    importer --> video --> asr --> chunk
  end

  subgraph search["Local search pipeline - core/search"]
    bge["Embedding model<br/>BGE-M3 INT8 ONNX Runtime on CPU"]
    faiss["FAISS cosine index<br/>1,024-dimensional vectors"]
    bm25["BM25L keyword index"]
    rrf["Reciprocal Rank Fusion"]
    minilm["Reranker<br/>MiniLM-L6-v2 ONNX Runtime on CPU"]
    gate["Relevance gate and calibration<br/>auto_terms_v1 or labelled sweep"]
    bge --> faiss --> rrf
    bm25 --> rrf
    rrf --> minilm --> gate
  end

  jobs --> importer
  jobs --> search

  subgraph data["Local storage on this computer"]
    sqlite["SQLite database<br/>courses, sources, passages, search history, settings"]
    courses["Managed course files<br/>data/courses/course_id/source_id/"]
    index["Search index archive<br/>search.zip"]
    models["Embedded model files<br/>data/models - BGE-M3, MiniLM, Whisper Base"]
  end

  importer --> sqlite
  importer --> courses
  chunk --> sqlite
  gate --> sqlite
  search --> index
  models -.-> bge
  models -.-> asr
  models -.-> minilm

  subgraph cloud["Optional cloud path - off unless the box is ticked"]
    gemini["Google Gemini 3.1 Flash-Lite<br/>question plus up to 5 labelled passages"]
    validate["Local evidence validation<br/>verbatim excerpt check, numeric check, citations"]
  end

  flask -.->|"per-question consent"| gemini
  gemini -.-> validate
  validate -.-> flask

  flask --> sqlite
  flask --> courses
  flask -->|"MP4 byte ranges and rendered PDF page PNGs"| ui
```

## Components

| Layer | Path | Responsibility |
| --- | --- | --- |
| Desktop shell | `app/desktop.py`, `LectureLens.pyw` | Starts or reuses the local server and shows the UI in one WebView2 window. |
| Local API | `app/api.py`, `app/main.py` | Courses, uploads, jobs, search, media, setup, settings, cleanup and deletion. |
| Interface | `ui/` | Course library, question box, result cards, PDF and video viewer, Settings, dialogs and keyboard shortcuts. |
| Ingest | `core/ingest/` | Managed copies, PDF text extraction, FFmpeg preparation, Whisper transcription, chunking and background imports. |
| Search | `core/search/` | BGE-M3 embeddings, FAISS vectors, BM25L keyword search, rank fusion, MiniLM reranking and the calibrated relevance gate. |
| Answers | `core/llm/` | Optional Gemini request and local evidence validation. |
| Storage | `core/db/`, `data/` | SQLite rows, managed per-course files, `search.zip` indexes and model files. |
| Evaluation | `eval/` | Draft questions, labelled sweeps, metrics and dated JSON results. |

## Data flow

1. **Import.** The API saves an uploaded file as a managed copy, checks duplicates by SHA-256, extracts PDF text or prepares the video and transcript, creates passages with a page number or time range, rebuilds `search.zip`, and estimates a calibration cutoff. Progress is reported as stages and counts. Scanned PDFs fail with a clear no-OCR message. A failed import can retry from the saved original.
2. **Search.** Hybrid search takes up to 20 candidates from BM25L keyword search and 20 from BGE-M3 plus FAISS semantic search. Reciprocal Rank Fusion combines them, MiniLM reranks the candidates, and the calibrated cutoff decides between results and "This wasn't covered in your material." Without a current calibration the workspace returns preview suggestions, not a decision.
3. **Open a source.** PDF results open the cited page as a locally rendered PNG with page and zoom controls. Video results open the managed MP4 at the passage start minus two seconds using HTTP byte ranges. "Open original PDF" points to the managed file with a page fragment.
4. **Optional answer.** When the student ticks the Gemini box and the match is calibrated, the server sends the question and up to five labelled passages to Gemini 3.1 Flash-Lite. Claims must cite passages whose verbatim excerpts and numbers pass local checks. Missing key, quota or connection errors leave the local sources visible. The checkbox resets for each question.
5. **Deletion and repair.** Removing a file or a course needs confirmation and the import lock. A failed rename rolls back, and open files are reported as busy. External originals stay untouched. Repair rebuilds the index from saved passages without retranscribing.

## Offline boundary

The SQLite database, course files, index archives and the three model files (BGE-M3, MiniLM and Whisper Base, about 825 MB) live under the local `data/` folder. After first-run setup, importing, searching, reranking, PDF page rendering and video playback work without a network connection. Only the optional Gemini answer path uses the internet, and only for a question the student chooses to send.
