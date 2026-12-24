# LectureLens — Day 15 development report (partial)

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

## Existing optimized ONNX baseline (not rerun)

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

Two video misses had the labelled passages at reranked positions 8 and 12. Two PDF answerable questions were declined and three unsupported ones returned passages. After the local environment disconnected, the cloud environment contained only the GitHub source, no local course data, private question set, ONNX weights or credentials. Therefore no fresh model retrieval metrics, real automatic-vs-labelled comparison, or live Gemini results are available; the ranking misses remain open.

## Verification

- `python -m pytest -q --disable-warnings`: 138 passed (122 prior tests + 16 additional cases) in the Linux cloud environment, with mocked models and provider responses and existing temporary fixtures. The Windows UI itself was not launched.
- `node --check ui/static/js/workspace.js`: passed.
- API, local history, calibration, split-page, multi-page, timestamp interval, model setup, preview and existing fallback regressions passed. Misleading and conflicting questions, embedded instructions and invalid quotations were tested with mocked Gemini responses only.
- No changes to the database schema, model weights, user data, authentication or cloud consent.

## Upgrade and next checks

The threshold version changed. On the original Windows machine, existing courses will show preview only until a fresh automatic calibration (Settings → Storage → Repair search index and calibration) or labelled sweep is applied. Course material is not deleted. Existing user-authored local changes must be preserved when pulling.

Use the existing local data, models and question files on a disposable database/index copy. Run automatic calibration first and `evaluate_all` against the private development labels; then `preview(..., sweep=True)`, `apply_calibration`, and `evaluate_all` on the same labels. Record both thresholds, settings, question-set digests, Hit@5, MRR, location citation accuracy, paired not-found/false-decline rates and P50/P95 latency. Compare both against the optimized baseline. Inspect the two video rank misses and any new misses, split pages, identifier variants and related-but-unsupported PDF questions. Retain or revise the filters based on those results, not on hand-picked cases. A single letter-number label can also be a paraphrased term; the conservative exact-code rule may decline it. Validate claim grounding with a live Gemini request on synthetic material only if authorized and available; quote checks alone cannot prove claim truth. Final independent evaluation remains pending the human-written question set.
