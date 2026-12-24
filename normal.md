# LectureLens tasks for the normal model

## Day 12 — Settings and onboarding

- [x] Organize Settings into Appearance, AI Answers, Search and Processing, and Storage.
- [x] Add a welcome screen that explains local search and optional Gemini answers.
- [x] Make automatic model download progress, resume and retry easier to find.
- [x] Show import stages, measurable progress and a clear course-ready message.
- [x] Improve duplicate-file notices, error messages and recovery instructions.
- [x] Show course storage usage alongside existing file management controls.
- [x] Save the Day 12 progress report as a .docx in `local-only/Documentation`.

## Day 13 — Desktop polish

- [x] Inspect every desktop screen in light, dark and system themes. Check typography, alignment, spacing and contrast.
- [x] Fix clipping, scrolling and navigation at small window sizes and higher display scaling.
- [x] Improve navigation and empty states for new courses and missing materials.
- [x] Add keyboard shortcuts and verify accessible labels, tab order, visible focus and focus restoration after dialogs close.
- [x] Add About and Help sections with setup and troubleshooting instructions.
- [x] Prepare installer artwork using the existing Page Turn branding.

### First run and Settings

- [x] Show the total download size and check free disk space before downloading. Link low-space warnings to Storage.
- [x] Show downloaded and remaining MB, overall progress and individual readiness for BGE-M3, MiniLM and Whisper.
- [x] Show when local search is ready, explain that Gemini is optional and offer a clear way into the workspace.
- [x] Offer download, resume and retry actions for missing or interrupted model files.
- [x] Show the provisioned Whisper Base model, keep the embedding model read-only and explain calibration status.
- [x] Direct missing-key errors to AI Answers and keep local sources accessible when Gemini quota runs out.

### Imports, recovery and storage

- [x] Supply structured stage, completed and total values from the backend. Stop parsing progress from message text.
- [x] Show completed, active and pending import stages. Use percentages only for measurable work and distinguish stage progress from overall progress.
- [x] Keep progress visible on the course dashboard after the import dialog closes. Distinguish full search readiness from preview mode.
- [x] Offer retry for failed imports, repair for missing indexes and text-layer instructions for scanned PDFs.
- [x] Show individual file sizes, course totals by file type, transcript and index sizes, shared model storage and free disk space.
- [x] Add an Open storage folder action. Identify incomplete downloads and confirm before removing unused managed files. Preserve originals and files needed for resume.
- [x] Retest existing desktop workflows after the UI changes.

### Day 13 follow-up

- [x] Restrict transcription to the automatically provisioned model and handle older unsupported settings safely.
- [x] Protect failed-import retry admission with the import lock.
- [x] Separate media and transcript bytes in storage totals.
- [x] Run 122 automated tests and the JavaScript syntax check. Verify welcome and Settings in an isolated WebView2 window.
- [x] Verify desktop import and playback flows during Day 14. See the [WebView2 retest](docs/day-14.md#webview2-retest).

## Day 14 — Testing and project documentation

- [x] Run the full regression suite and JavaScript syntax checks. Record failures with reproduction steps and expected and actual results.
- [x] Test fresh setup in temporary storage, including missing models, insufficient space, interrupted downloads, resume and retry.
- [x] Test video and PDF imports, duplicate uploads, scanned PDFs, failed import recovery and progress after closing the dialog.
- [x] Verify offline import, search, playback and index repair after setup. Check Gemini opt-in, missing credentials and quota fallback.
- [x] Verify PDF page navigation, video timestamps, switching matches and copying answers with references.
- [x] Test course and file deletion in a disposable library. Check cancellation, confirmation, locked files, recovery and preservation of originals.
- [x] Restart the app and verify saved preferences, selected course, history and model readiness.
- [x] Recheck keyboard navigation, accessibility, themes and responsiveness in the desktop window.
- [x] Capture demonstration screenshots using sample materials.
- [x] Update the architecture diagram to show embedded ONNX and optional Gemini.
- [x] Prepare the college project documentation and presentation.
- [ ] Organize independent human-written questions when available. Keep the
      [blank template](eval/human_questions_template.csv) empty and completed sheets private.
- [x] Hand off complex bugs and accuracy issues to the [intelligent-model checklist](intelligent.md).

### Day 14 follow-up

- [x] Retest switching away and back during removal, import, failed retry and search repair. Check delayed status responses.
- [x] Verify interrupted setup and resume in WebView2 with an empty model directory and a local HTTP server.
- [x] Check WebView2 at 125%, 150% and 200% device scaling. Reopen the same profile and check the course, theme and model readiness.
- [x] Check that a local HTTP 429 response shows the quota message while sources stay visible.
- [ ] Verify the native file picker by hand and repeat setup on a clean second Windows machine during Day 19.
- [ ] Confirm quota fallback with a genuinely exhausted test account when available.

## After the authentication design is decided

- [ ] If accounts are approved, design login and registration screens for the agreed sign-in options.

## At the end of each day

- [x] Save the Day 13 progress report as a .docx only in `local-only/Documentation`.
- [x] Save the Day 14 progress report as a .docx only in `local-only/Documentation`.
- [x] Run relevant checks, review staged files, commit, push and verify the remote commit.
