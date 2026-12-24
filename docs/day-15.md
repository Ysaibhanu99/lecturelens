# LectureLens — Day 15 development report

Date: 2026-12-24. Base: `9cb8895` (Day 14). Development results only.

## Confirmed defects and fixes

- Exact PDF identifiers could borrow a high score from an unrelated passage, fall back to a partial identifier when the exact passage was below cutoff or absent, or miss a better exact passage in another PDF. Select exact candidates across PDFs (including adjacent letter/number tokens), and decline missing single letter-number labels. The cutoff, search history and evaluation now use the first eligible score, not the unrelated raw leader. Multi-code and formula questions use ordinary selection to preserve evidence spanning pages.
- Secondary PDF citations could match only common terms or a disjoint field rather than the requested subject. Filter weak alternatives while preserving equal meaningful coverage and compound questions across pages. Treat one page as one citation even when different chunks corroborate it.
- Exact duplicate video intervals could occupy multiple citation slots. Deduplicate by source and interval, keeping distinct overlapping windows. The same-lecture hybrid-winner exception is retained; reranker ordering is unchanged.
- Calibration did not distinguish a missing eligible candidate from a low score. Missing candidates now decline at every cutoff, and an infeasible false-decline budget reports a clear error instead of applying a misleading threshold. Invalidate old calibration by decision-rule version.
- Citation validation accepted fragments inside words or numeric tokens. Require quote boundaries and preserve decimal, negative and percent qualifiers. The Gemini prompt requires each cited passage to support part of its claim, including conditions and negation. This does not establish semantic entailment.

## Reproduced before and after (synthetic candidates)

The same constructed candidates and cutoff were passed to the Day 14 and Day 15 selectors. The following are regression examples, not representative accuracy estimates:

| Case | Day 14 | Day 15 |
| --- | --- | --- |
| Exact code in a different PDF | Incorrect partial-code page | Correct exact-code page |
| Missing code with a similar code in material | Returned near-match page | Declined |
| Single-subject PDF question | Two pages, one about another subject | Only subject page |
| Repeated video interval with another relevant window | Three citations (one duplicate) | Two distinct intervals |
| Quote `safe` from `unsafe` | Accepted | Rejected |

A mocked-model integration test also runs automatic calibration and a labelled sweep over a two-question synthetic set, checking that both achieve one correct decline and zero false declines, with the eligible score recorded in SQLite and no history created by evaluation. A separate case verifies rejection when the false-decline budget cannot be met. The small controlled fixture is not an estimate of production performance.

## Saved optimized ONNX baseline

These were read from the previously saved `local-only/bge-compare-4de132/ram2-lean-1.json` and `ram2-lean-2.json` on the original Windows workspace before it disconnected. Both sets are reused development drafts. They are not independent or new Day 15 results.

| Metric | Video (20 questions) | PDF (21 questions) |
| --- | ---: | ---: |
| Hit@5 | 85.7% | 85.7% |
| MRR@5 | 0.738 | 0.857 |
| Location citation accuracy | 54.2% | 37.5% |
| Not-found accuracy | 100% (6/6) | 57.1% (4/7) |
| False-decline rate | 0% (0/14) | 14.3% (2/14) |
| P50 search latency | 0.83 s | 2.05 s |
| P95 search latency | 0.99 s | 2.30 s |

## Windows ONNX development results

The Windows run used the staging database at the Day 15 benchmark commit. Both question digests and both index manifests matched the saved baseline. The runner measured 20 video questions and 21 PDF questions, plus 13 automatic probes per course. It reused the same measured candidates for both cutoffs. Labelled calibration tuned and scored on the same questions, so these figures are development results. The source library keeps its existing calibration.

| Course and cutoff | Hit@5 | MRR@5 | Precision@5 | Correct locations | Unsupported questions declined | Answerable questions declined | P50 / P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Video automatic (-8.93660) | 85.7% | 0.738 | 20.0% | 14/32 (43.8%) | 4/6 | 0/14 | 3.06 / 4.02 s |
| Video labelled (-3.43610) | 85.7% | 0.738 | 18.6% | 13/24 (54.2%) | 6/6 | 0/14 | 3.06 / 4.02 s |
| PDF automatic (-10.36022) | 92.9% | 0.929 | 18.6% | 13/33 (39.4%) | 2/7 | 1/14 | 5.35 / 14.18 s |
| PDF labelled (-8.95239) | 85.7% | 0.857 | 17.1% | 12/25 (48.0%) | 4/7 | 2/14 | 5.35 / 14.18 s |

At the same labelled thresholds, the PDF selector kept 12 correct locations while reducing displayed citations from 32 to 25. Citation accuracy rose from 37.5% to 48.0%. Three unsupported PDF questions still returned sources, and two answerable questions were declined despite matching passages at ranks 1 and 2. Automatic calibration recovered one answerable PDF question and accepted two additional unsupported questions.

Video results matched the labelled baseline. The two missed intervals ranked 8th and 12th before display selection. Automatic calibration admitted two unsupported questions. The elapsed times include concurrent CPU work during the run. A sequential timing comparison is needed to isolate the effect of the code changes.

## Live Gemini review

All five synthetic cases passed manual review. Gemini cited the passage naming the correct room for the supported question, corrected a false premise and ignored the embedded instruction. It declined the conflicting passages and the question lacking evidence. These cases test a narrow set of behaviours. Independent evaluation still requires human-written questions.

## Verification

- `python -m pytest -q --disable-warnings`: 138 passed (122 prior tests + 16 additional cases) in the Linux cloud environment, with mocked models and provider responses and existing temporary fixtures. The Windows UI itself was not launched.
- `node --check ui/static/js/workspace.js`: passed.
- API, local history, calibration, split-page, multi-page, timestamp interval, model setup, preview and existing fallback regressions passed. Misleading and conflicting questions, embedded instructions and invalid quotations were tested with mocked Gemini responses only.
- No changes to the database schema, model weights, user data, authentication or cloud consent.

## Upgrade and next checks

The threshold version changed. On the original Windows machine, existing courses will show preview only until a fresh automatic calibration (Settings → Storage → Repair search index and calibration) or labelled sweep is applied. Course material is not deleted. Existing user-authored local changes must be preserved when pulling.

Follow up on the two low-ranked video intervals and the PDF false declines. Check any threshold changes on separate labels. Keep the question sheets, passage IDs, synthetic response logs and per-question reports under `local-only/`.

## Resumable Windows benchmark runner

The local workspace disconnected repeatedly during the real benchmark. `eval/day15_benchmark.py` now compares automatic and labelled cutoffs over the same measured hybrid/reranked candidates, checkpoints each completed query, and reports location accuracy, paired rejection/false-decline rates, latency and raw/retained ranks per labelled question. It uses the same automatic probes and threshold-selection budget as `eval/run_eval.py`. Both evaluated cutoffs are development results; the labelled one is measured on its calibration labels.

From the project root on Windows, use the original ONNX staging database to match the saved development baseline:

```powershell
.\.venv\Scripts\python.exe -m eval.day15_benchmark --database local-only/onnx-staging/lecturelens.db --course 1 --questions eval/questions_v1.csv
.\.venv\Scripts\python.exe -m eval.day15_benchmark --database local-only/onnx-staging/lecturelens.db --course 2 --questions local-only/dsa_auction_dev_v1.csv --gemini
```

Omit `--database` to use the current course library only if it contains the same label locations. The runner opens the original database read-only and copies the database and selected index to disposable storage. Models remain local. It never replaces the original index, applies a calibration, or writes student history. Candidate IDs, scores and warm retrieval timings are saved atomically under `local-only/day15-benchmark/course-<id>-<fingerprint>/`; `report.json` contains the completed comparison. Re-run the same command after interruption; changing questions, course/index, relevant code or model identity starts a new cache. A resumed run may combine timings from separate sessions, so compare latency under similar hardware conditions.

The optional `--gemini` flag sends only five synthetic examples (supported, false premise, conflict, embedded instruction, unsupported) using the configured local key and saves `local-only/day15-benchmark/gemini-synthetic.json` for manual grounding review. It never sends the benchmark course material. Missing credentials, quota or connection failures are not successful grounding checks. If retrieval fails first, the synthetic test can be run separately with `.\.venv\Scripts\python.exe -c "from eval.day15_benchmark import gemini_probes, OUTPUT; gemini_probes(OUTPUT)"`.

The Windows regression run passed all 140 tests and the JavaScript syntax check. The two completed reports and the synthetic Gemini responses stay in the ignored benchmark directory.
