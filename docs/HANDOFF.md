# Handoff — 2026-12-25

Goal: finish Day 16 credential security and decision from `intelligent.md`.

Verified state:
- Day 16 complete; [day-16.md](day-16.md) records changes and checks. Windows: 163 tests and JavaScript syntax passed.
- Gemini keys are saved, replaced and removed in Settings → AI Answers through Windows Credential Manager, with environment and `.env` fallbacks. Masked input, Show/Hide and Test connection classify invalid key, quota, service and connection failures.
- Live checks passed: invalid key rejected, valid `.env` fallback accepted, save/replace/remove confirmed; key absent from responses, logs and SQLite. UI checked in the browser only, not WebView2.
- Accounts decision: none for this release (single local profile, all features as guest, full offline use, no sign-in or sync). Recorded as PRD A-09; Day 17 stays unchecked unless accounts are approved.

Next: repair stale course calibrations, then start Day 18 packaging. One Day 15 grounding item and human-question evaluation remain open.
