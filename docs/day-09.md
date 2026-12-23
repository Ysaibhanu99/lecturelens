# LectureLens — Day 9 Progress Report

**Phase 3 — Windows desktop workspace**

Team 16, BCA, Sri GCSR Degree College, Rajam, 20–21 December 2026

## What changed for students

[Day 8](day-08.md) introduced browser search. Day 9 let students open LectureLens from Windows, manage course materials, check search readiness and follow citations without starting Flask in a terminal. The desktop window and browser share the same course library and search history. Each remembers its own theme and last selected course.

Day 9 displayed cited passages from the course. [Day 10](day-10.md) added opt-in Gemini answers. Local answer generation remained pending.

## How to demonstrate the desktop app

1. On a [configured Windows machine](../README.md#set-up-a-fresh-checkout), start Ollama and double-click [LectureLens.pyw](../LectureLens.pyw). If Windows has no Python file association, run `.\.venv\Scripts\python.exe -m app.desktop` from the project folder in PowerShell.
2. Create a practice course. Under **Settings → Appearance**, choose **Light** or **Dark**, or keep **System** to follow Windows. Close and reopen the window to check the saved course and theme.
3. Choose **Add material** and import a text PDF or lecture video. Follow extraction or transcription, passage creation, indexing and calibration. Wait for **Search is ready** before demonstrating a calibrated search.
4. Ask a question covered by the material. Choose **Open page** or **Play passage**. If several results appear, use **Next match** to compare their evidence. Press Escape to return.
5. Open **Settings** to see the model names, Ollama connection, indexed passage count, calibration and course storage.

## Following a citation

| Control | What it does |
| --- | --- |
| **Previous page** and **Next page** | Move through adjacent pages of the open PDF. The excerpt appears only on the cited page. |
| **Zoom out**, **Zoom in** and the percentage button | Adjust the page from 50% to 300% in 25-point steps. Select the percentage to return to 100% and fit the width. |
| **Open original PDF** | Open the document directly when the rendered page is difficult to read or unavailable. |
| **Play passage** | Start up to two seconds before the cited timestamp, with the matching transcript excerpt beside the player. |
| **Previous match** and **Next match** | Follow search results in rank order, including nonadjacent pages and other files. |

For example, if a list begins on page 1 and continues on page 6, **Next page** takes the reader to page 2. **Next match** jumps to page 6 when it is the second result.

## Managing courses and files

Open **…** beside the course name, edit the name and select **Save changes**. The same menu offers **Delete course**. Confirming deletion removes that course’s managed files, index and search history.

To remove just one file, select **Remove** beside it and confirm. LectureLens removes its managed copy and passages, clears cached search results for that course and prepares search again for the remaining material. If the course is empty, add a new source. Original files outside LectureLens stay untouched.

The app blocks removal during course preparation or an active search in that course. If Windows locks a file during removal, close the file and retry. The [storage code](../core/db/repo.py) restores files moved before a failed transaction.

## Diagnosing search problems

**Check Ollama first.** The desktop window can open even when Ollama is stopped. Start Ollama, confirm the configured embedding model is installed and reopen Settings. Stored passages remain available for repair.

| Calibration status | Meaning and next action |
| --- | --- |
| No material | There are no searchable passages. Add a supported file or check the import error. |
| Rebuild needed | The index is missing or out of date. Choose **Repair search index and calibration**. |
| Reranker unavailable | Check the [MiniLM setup](../README.md#search-an-imported-course). Restore the missing model files, reopen Settings and check calibration again. |
| Preview only | The index exists but no valid cutoff is available. Check suggested passages manually. Previews do not enter search history. Retry repair or add more material. |
| Automatic | Course-generated questions supplied a provisional cutoff. Verify important matches against the source. |
| Labelled | A labelled question set supplied the cutoff for this course and model configuration. |

Repair rebuilds the keyword and vector indexes from saved passages without retranscribing videos. It preserves a valid calibration and retries missing calibration. The button requires a working embedding model and at least one passage.

## How the desktop window works

The [launcher](../app/desktop.py) allows one desktop window at a time. It checks `/api/health` before reusing a LectureLens server on `127.0.0.1:5000`. Otherwise it starts a local server if the port is free. Closing the window stops only the server it started. An unrelated service on that port prevents launch.

The [workspace](../ui/static/js/workspace.js) polls the [import worker](../core/ingest/importer.py) for progress through the [local API](../README.md#local-api). The [PDF reader](../core/ingest/pdf_text.py) renders one page at a time with PyMuPDF. The Page Turn symbol appears in the sidebar, compact header, browser tab and Windows window. The [logo kit](LectureLens-Page-Turn.zip) includes the artwork and usage guide.

## Verification and remaining work

The Day 9 suite passed **89 tests**. The [desktop tests](../tests/test_desktop.py) cover startup, server ownership and duplicate windows. The [API tests](../tests/test_api.py) cover confirmation, repair progress, offline status and recovery from a locked file.

- In a temporary WebView2 course with simulated search matches, a citation opened page 3 of a four-page PDF. The video player started at 1:58 for a 2:00 match and sought to 43:30 in a 45-minute test video. These checks verified navigation.
- A separate local retrieval preview returned pages 1 and 6 of a six-page PDF. Both page requests rendered successfully.
- Light and dark themes, the Windows icon and the compact layout were checked. The sidebar drawer fit a 320-pixel viewport.

The launcher still required a configured Python environment and WebView2. A standalone installer, a fully disconnected end-to-end run and independent evaluation on college lectures were still pending. The navigation checks did not measure overall citation accuracy.
