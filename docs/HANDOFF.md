# Handoff — 2026-12-24

Goal: finish Day 15 retrieval accuracy and answer quality from `intelligent.md`.

Verified state:
- Remote `main` is `b512f93`, matching local. Windows checks: 146 tests and JavaScript syntax passed.
- [day-15.md](day-15.md) records the sequential ONNX development comparison. With automatic cutoffs, both courses reached 14/14 top-five locations and declined every unsupported question; citation accuracy was 64.0% video and 93.3% PDF. Labels guided tuning, so these are development results only.
- Five live synthetic Gemini cases passed review: supported, false premise, conflict, embedded instruction and missing evidence.
- The decision-rule version changed; existing calibrations are stale. Run Settings → Storage → Repair search index and calibration for each Windows course.

Open: claim support is checked only on synthetic cases and quotes, not full entailment. Video first-result accuracy is 9/14. No independent human questions exist; `eval/human_questions_template.csv` stays empty.

Next: recalibrate each course, then start Day 16 credential security and authentication decision.
