# LectureLens — Day 14 Progress Report

## Testing and verification

The full regression suite passed 122 tests in 28.65 s. `node --check ui/static/js/workspace.js` passed.

An isolated check script ran 16 checks against a temporary database, temporary library and real local models. Results:

| Area | Result |
| --- | --- |
| Fresh setup | Missing models and `.part` resume files were reported; low disk space was flagged; failure, retry and ready states worked. |
| Download resume | An interrupted download resumed at byte 262144 with an HTTP Range request. A corrupt full-size part restarted from zero. |
| PDF import | Structured stages and overall progress were reported, calibration finished as automatic, and a duplicate upload was skipped. |
| Scanned PDF | Import failed with the no-text-layer message; retry failed the same way. |
| Failed import retry | A failed import retried from the saved original, kept its name and source ID, and a second retry returned 409. |
| Video import | A 12 s clip imported as ready with 12.0 s duration, 5 passages and automatic calibration. |
| Offline use | With network connections blocked, search found the passage, media range requests returned 206, PDF pages 1 and 3 rendered, and pages 0 and 4 returned 404. |
| Index repair | Renaming or deleting `search.zip` showed Rebuild needed; repair rebuilt the index and restored Automatic calibration. |
| Gemini | Off means no answer; a missing key explains the setting; a mocked quota error leaves sources visible. |
| Restart | Courses, history, settings and model readiness persisted. |
| Deletion | Unconfirmed deletes returned 400; a busy lock, a rename failure and an open file handle returned 409 without data loss; confirmed removal cleared files and indexes and kept external originals. |

## Defects found and fixed

1. **Stale messages after file removal.** After removing a material, the dashboard kept the old failed-import task message and showed the stale "Repair search" warning while the rebuild ran. The removal flow now uses the task panel for rebuild stages, hides the warning during the rebuild, updates readiness when the rebuild finishes and restores the warning only if repair is still needed.
2. **Stale empty state during the first import.** When the first file of a course was importing and the upload dialog was closed, the dashboard still said the course had no material. The empty note is now hidden and the header shows "Preparing material…" until the course refreshes.

Both changes are in `ui/static/js/workspace.js`.

## Manual desktop checks

Checked in the real WebView2 desktop window against the real library (read-only use plus two test searches in CS50 Python history) and against a disposable temporary library for imports and deletion:

- Empty and populated courses, welcome screen, ready banner and Go to workspace.
- PDF search, page viewer, page arrows, zoom, keyboard Left/Right, Escape, focus restoration and Open original PDF.
- Video search with timestamps, Play passage at match minus two seconds, match switching and playback.
- Gemini answer with citations, sources and Copy answer; the copied text included claim markers and source locations.
- Settings in Light and Dark themes, Escape close, and narrow-window layout with a drawer button.
- PDF import, scanned PDF failure and retry, duplicate upload notice, progress after closing the dialog, and removal confirmation.
- A sample video import with Save file, Prepare video, Transcribe lecture, Create passages, Build search index and Calibrate search stages; overall progress stayed visible after closing the dialog.
- Disposable course deletion with confirmation text and return to the welcome screen.
- Restart persistence for theme, selected course, history and model readiness.

The "Open original PDF" link checked in the desktop accessibility tree kept the first page fragment. A browser check of the live page showed the real `href` changes from `#page=3` to `#page=2`, so this is a WebView2 accessibility cache effect, not an app defect.

## Demonstration screenshots

Saved in `local-only/Documentation/` using generated sample materials: `day14-demo-pdf-search.png`, `day14-demo-pdf-viewer.png`, `day14-demo-video-search.png` and `day14-demo-video-playback.png`.

## Architecture and college documents

- Added `docs/architecture.md` with a Mermaid diagram showing the local Flask API, SQLite and course files, ONNX BGE-M3 and MiniLM models, faster-whisper with CTranslate2, and the optional Gemini path.
- Added `docs/college-project.md` and `docs/college-presentation.md`.
- Generated `LectureLens — College Project Report.docx` and `LectureLens — College Presentation.pptx` in `local-only/Documentation/`.

## Human questions and handoff

No independent human-written question set was received. `eval/human_questions_template.csv` stays empty, and `normal.md` states that completed sheets stay private. No complex bug or accuracy issue needed the intelligent-model checklist; `intelligent.md` is unchanged.

## WebView2 retest

The retest used Microsoft Edge WebView2 with a disposable database, three courses and generated materials. Delaying selected responses made the timing reproducible.

| Scenario | Expected and observed after the fix |
| --- | --- |
| Delay course A’s status, select B, then release A’s reply | B keeps its own readiness. Both switch directions passed. |
| Return to A and let an older status response arrive last | The newest status wins even when the course ID matches both requests. |
| Remove the last PDF, switch courses during the rebuild, then return | The other course keeps its own status. The original task finishes with “Material removed.” |
| Switch while the first PDF imports | The course shows the completed task when selected again, both before and after completion. |
| Switch during a failed PDF retry or search repair | The new course keeps its own status and task visibility. |

**Reproduction of the remaining defect.** Remove the last file from A. While the rebuild is pending, switch to B and back to A. The task used to show a rebuild in progress after the job completed. The workspace now checks which course owns the task panel and applies only the latest readiness response.

Right Arrow advanced the PDF viewer to page 2 and updated the original PDF link. A generated silent MP4 in a ready test record played, sought past six seconds and stopped when the viewer closed. The earlier Day 14 test covered video upload and transcription. Enter, Tab and Escape worked in Settings and focus returned to the opener. Light, dark and system themes fit the workspace and Settings at multiple zoom levels. WebView2 ran at 125%, 150% and 200% device scaling. On restart with the same local address and profile, the selected course, dark theme and ready model state persisted.

The production downloader installed all three model packages from their pinned public revisions in an empty folder. I interrupted the first transfer at 262,144 bytes and restarted setup. The app verified every file.

A local HTTP server interrupted a transfer after 524,288 bytes in an empty model directory. WebView2 offered to resume the download. Retry requested the next byte, verified the files for all three models and cleared the partial file list. A separate local server returned HTTP 429 to the answer request. The quota message appeared and the local results stayed visible.

## Remaining checks

- Verify the native file picker by hand and run a clean Windows installation on another machine during Day 19.
- The quota test used a local HTTP endpoint. A live exhausted Gemini account remains untested.
- Independent evaluation awaits human-written questions. The template remains blank.

## Development checks

After the fixes, the JavaScript syntax check passed again. The full regression suite was rerun before the commit, and remote verification was done after the push.
