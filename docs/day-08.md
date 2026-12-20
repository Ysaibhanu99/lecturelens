# LectureLens — Day 8 Progress Report

**Phase 3 — Local search workspace**

Team 16, BCA, Sri GCSR Degree College, Rajam, 20 December 2026

## What changed for students

Day 7 compared how well the search methods found relevant passages. Day 8 connected that search pipeline to a browser workspace. Students can now create a course, upload material, ask a question and open the original PDF page or video timestamp. The workspace shows excerpts from the source. Generating written answers remains future work.

## How to demonstrate the workspace

On a configured Windows machine, start Ollama and run this command from the project folder in PowerShell. Keep the terminal open during the demonstration.

```powershell
.\.venv\Scripts\python.exe -m app.main serve
```

1. Open [LectureLens](http://127.0.0.1:5000/). Select the plus beside **My courses** and create a course.
2. Select **Add material** and choose a text PDF or lecture video. Wait for **Search is ready**. A file can appear in the library while the course index and calibration are still being prepared.
3. Ask a question in the box at the bottom. For a lecture on Python exceptions, try “Why does converting text to an integer sometimes fail?”
4. Select **Open page** to inspect the cited PDF page, or **Play passage** to start a video up to two seconds before the match. Press Escape to return.

## How to interpret a search

| Outcome | What the student sees | Saved in history |
| --- | --- | --- |
| Found | A passage with its source and location, plus supporting matches when available. | Yes |
| Not found | “This wasn't covered in your material.” The best score fell below the course cutoff. | Yes |
| Preview | Suggested passages while calibration is unavailable. Check them against the source. | No |

The workspace lists the eight most recent distinct questions for each course. Selecting a question puts it back in the input box for editing. A missing model or failed index produces a setup error, so students can distinguish a technical problem from a declined question.

## What happens after an upload

The [Flask API](../app/api.py) accepts one file and returns a job ID. The browser checks that job for progress. The [import worker](../core/ingest/importer.py) saves passages in SQLite with a page number or a time range, then rebuilds the course’s keyword and vector indexes. If indexing fails, choosing the same file again reuses the saved passages.

**Automatic calibration.** The [calibration code](../eval/run_eval.py) selects up to eight terms from the course and up to five questions whose main topic word is absent. It tests candidate cutoffs and chooses the one that declines the most unsupported probes while keeping false declines at or below 15% on those probes. The 15% limit applies only to the calibration questions.

A changed course triggers a new sweep. A duplicate keeps a valid calibration. If there are too few probes or their scores fail to separate the two groups, the workspace offers preview results. Calibration questions never enter student history.

## Why a second PDF page used to disappear

In a six-page test PDF, a group began on page 1 and continued on page 6. Page 6 ranked second in hybrid retrieval and fourth after reranking. Both methods agreed on page 1, so the old display rule stopped after that first match.

The [search pipeline](../core/search/pipeline.py) combines BM25L keyword matches with BGE-M3 vector matches using reciprocal rank fusion. MiniLM then scores up to 20 candidates. Day 8 changed how the workspace selects citations from those candidates.

- Each PDF page counts once per file, even if it contains several matching passages.
- Other pages of the leading PDF can appear when both rankings support the passage and its score meets the cutoff. Exact identifiers such as `B12` take priority over partial matches such as `AB12`.
- The default display limit remains five citations. A result list can still omit relevant pages.

## Verification and remaining work

The project test suite passed **82 tests**. The [API tests](../tests/test_api.py) cover upload retries, recalibration and history. The [search tests](../tests/test_pipeline.py) cover page selection, exact codes and weak matches. In a temporary course, a fresh upload of the six-page PDF indexed all 23 passages and returned pages 1 and 6. A separate two-file check confirmed that a duplicate preserved calibration and a new file triggered a fresh sweep.

The automatic labels are provisional. A course may cover a topic using different words. The next evaluation needs independent, human-written questions and real lecture slides. Scanned PDFs still require a text layer. Desktop packaging and optional cloud answers remain planned.

See the [setup and API guide](../README.md#local-api) and [database notes](database.md) for implementation details.
