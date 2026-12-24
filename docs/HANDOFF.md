# Handoff — 2026-12-24

Goal: finish Day 15 retrieval accuracy and answer quality from `intelligent.md`.

Verified state:
- Day 14 completed; see [day-14.md](day-14.md) for the 122-test Windows and WebView2 checks, documentation, and remaining external checks.
- Day 15 resumed in a Linux cloud workspace from the remote Day 14 commit `9cb8895`. Local course files, indexes, model weights and credentials are not present there.
- Implemented exact PDF identifier decisions (including cross-file and spaced codes), secondary PDF evidence filtering, exact video interval deduplication, shared decision scores for calibration and search, and stricter quote boundaries plus grounding prompt guidance.
- 138 automated tests and JavaScript syntax check passed. Synthetic before/after cases and limitations are in [day-15.md](day-15.md). No real ONNX accuracy or latency improvement is claimed.
- Existing course thresholds become stale after the decision-rule change. Repair search or apply a fresh labelled sweep on the local machine; material and indexes are preserved.
- A resumable local runner (`eval/day15_benchmark.py`) is available; it snapshots the original database/index, checkpoints each query, and compares automatic/labelled cutoffs without replacing the original calibration. The runner passed 140 tests including simulated interruption and synthetic-only Gemini probes. Run the Windows commands in [day-15.md](day-15.md#resumable-windows-benchmark-runner).
- No independent human-written set was received. `eval/human_questions_template.csv` remains empty; do not use development probes for final evaluation.

Next: run `eval.day15_benchmark` on the original Windows workspace to compare automatic and labelled calibration on the same private development labels and course indexes. Re-run optimized ONNX A–D metrics, inspect the two video rank misses and PDF near-misses, investigate regressions, and verify live Gemini on synthetic material if authorized and available. Do not begin Day 16 until the remaining Day 15 criteria have been reviewed.
