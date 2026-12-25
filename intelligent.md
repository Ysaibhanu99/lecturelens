# LectureLens tasks for the intelligent model

## Day 15 — Retrieval accuracy and answer quality

- [x] Investigate irrelevant PDF citations while preserving split pages, exact identifiers and multi-page answers (synthetic regressions and real ONNX comparison complete).
- [x] Improve video passage selection and verify timestamps against labelled intervals (all labelled locations recovered in the top five; extra evidence reviewed on the development set).
- [x] Investigate unsupported PDF questions and near-misses. Compare automatic and labelled calibration and track not-found accuracy and false declines together (all unsupported questions declined with no false declines at the automatic thresholds).
- [x] Check keyword and identifier matching, irrelevant secondary citations and evidence spanning multiple pages or timestamps (synthetic regression checks).
- [ ] Test whether each cited passage supports the claim. Check misleading questions, conflicting evidence and instructions embedded in documents (five live synthetic Gemini cases passed manual review; per-citation support is not verified automatically).
- [x] Review complex bugs recorded during the [normal-model tasks](normal.md). No unresolved complex bug was handed off from Day 14; added retrieval and citation regressions.
- [x] Compare retrieval changes against the optimized ONNX baseline. Label all tuning runs as development results.

The [Day 15 development report](docs/day-15.md) records two sequential ONNX comparisons with automatic and labelled thresholds, 146 automated tests and five reviewed live synthetic Gemini cases. With automatic thresholds, both development sets recovered all labelled locations within five results, declined every unsupported question and made no false declines. Video first-result accuracy is 9/14, and per-citation support, secondary citation quality and broader grounding remain open on independent questions.

## Day 16 — Credential security and authentication decision

- [x] Add masked Gemini key entry, Show/Hide and Test connection in AI Answers. Distinguish invalid credentials, quota exhaustion and connection failures (live valid and invalid key checks passed; quota and connection classes covered with mocked responses).
- [x] Store Gemini keys in Windows Credential Manager. Test saving, replacing and removing keys, including the development environment fallback (real Windows round trip plus environment and `.env` fallback checks).
- [x] Verify that key values stay out of logs, SQLite, exports and Git. Keep per-question cloud consent and limit requests to the question and selected passages (API and unit checks; no export feature exists).
- [x] Decide whether accounts are needed before packaging. Agree on guest access, offline use, sign-in methods and whether users need synchronization (decision: no accounts in this release; recorded in PRD A-09 and the Day 16 report).

The [Day 16 development report](docs/day-16.md) records Credential Manager key storage, masked key controls, connection test results and the no-accounts decision. Day 17 remains skipped unless accounts are approved.

## Day 17 — Authentication only if accounts are approved

- [ ] Implement the approved sign-in methods, session expiry, logout, account recovery and agreed offline behaviour.
- [ ] Migrate existing local data to user profiles with a verified backup and rollback plan.
- [ ] Test isolation of courses, files, indexes, history, settings and credentials between users.
- [ ] Integrate Google OAuth if selected and test cancelled sign-ins and expired sessions.
- [ ] If cross-device synchronization is approved, define what leaves the device and how to handle conflicts, deletions and offline edits.

## Day 18 — Windows executable and installer

- [ ] Build the Windows executable with PyInstaller and resolve native library and asset dependencies.
- [ ] Build the Inno Setup installer using the Page Turn artwork. Resolve dependency and installation failures.

## Day 19 — Clean-machine testing and security audit

- [ ] Verify WebView2, FFmpeg, FFprobe and automatic model downloads on a clean Windows machine without Python or Ollama.
- [ ] Test interrupted setup, offline use, upgrades and course preservation. Measure peak RAM on an 8 GB laptop.
- [ ] Audit credential handling, cloud consent, local API access, file boundaries and model integrity before release.

## Day 20 — Release preparation and final evaluation

Final evaluation remains pending until independent human-written questions are available.

- [ ] Finish retrieval tuning and freeze the configuration before scoring the independent set.
- [ ] Verify at least 60 human-written questions and their source labels, including at least 30% unanswerable questions. Exclude AI drafts and calibration probes.
- [ ] Measure retrieval, citation accuracy, answer grounding, rejection rates and latency. Save reproducible results separately from development runs.
- [ ] Review release blockers, known limitations, backup and rollback instructions, installer checks and demonstration readiness.
