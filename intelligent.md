# LectureLens tasks for the intelligent model

## Day 15 — Retrieval accuracy and answer quality

- [ ] Investigate irrelevant PDF citations while preserving split pages, exact identifiers and multi-page answers.
- [ ] Improve video passage selection and verify timestamps against labelled intervals.
- [ ] Improve rejection of unsupported questions. Track not-found accuracy and false declines together.
- [ ] Test whether each cited passage supports the claim. Check misleading questions, conflicting evidence and instructions embedded in documents.
- [ ] Reproduce and fix complex bugs recorded during the [normal-model tasks](normal.md). Add regression tests.
- [ ] Compare retrieval changes against the optimized ONNX baseline. Label all tuning runs as development results.

## After the quota reset — Credentials and authentication

- [ ] Store Gemini keys in Windows Credential Manager. Test saving, replacing and removing keys, including the development environment fallback.
- [ ] Decide whether accounts are needed before packaging. Agree on guest access, offline use, sign-in methods and whether users need synchronization.

### Only if accounts are approved

- [ ] Design authentication, session expiry, logout and account recovery.
- [ ] Migrate existing local data to user profiles with a verified backup and rollback plan.
- [ ] Test isolation of courses, files, indexes, history, settings and credentials between users.
- [ ] Integrate Google OAuth if selected and test cancelled sign-ins and expired sessions.
- [ ] If cross-device synchronization is approved, define what leaves the device and how to handle conflicts, deletions and offline edits.

## Windows packaging and release checks

- [ ] Build the Windows executable with PyInstaller and resolve native library and asset dependencies.
- [ ] Build the Inno Setup installer. Verify WebView2, FFmpeg, FFprobe and automatic model downloads on a clean Windows machine without Python or Ollama.
- [ ] Test interrupted setup, offline use, upgrades and course preservation. Measure peak RAM on an 8 GB laptop.
- [ ] Audit credential handling, cloud consent, local API access, file boundaries and model integrity before release.

## Final evaluation — Pending independent human-written questions

- [ ] Finish retrieval tuning and freeze the configuration before scoring the independent set.
- [ ] Verify at least 60 human-written questions and their source labels, including at least 30% unanswerable questions. Exclude AI drafts and calibration probes.
- [ ] Measure retrieval, citation accuracy, answer grounding, rejection rates and latency. Save reproducible results separately from development runs.
