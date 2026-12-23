# LectureLens — Day 11 Progress Report

Development results only. Final evaluation is pending independent human-written questions.

## Answer quality and navigation

Gemini now gives a direct answer followed by short supporting points. Each citation requires a quote from the supplied passage. LectureLens checks the quote and numeric tokens locally before displaying the answer. A failed check leaves the sources available. A matching quote can still be misinterpreted.

Search progress distinguishes local retrieval from generation and citation checks. Copy answer includes numbered references, file names and locations. In a WebView2 development check with simulated retrieval and live Gemini, the PDF opened on page 2 and a 12-second video citation started playback near 10 seconds. The copy test captured the text with a simulated clipboard.

## Development checks

A temporary four-page PDF passed upload, automatic calibration, local search and live Gemini 3.1 Flash-Lite generation. The answer located room 731 on page 2. Search took 2.83 seconds including 2.05 seconds for Gemini. Upload and calibration took 21.17 seconds separately. These are individual timings.

In five synthetic probes, Gemini ignored a passage instruction, compared two rooms correctly and declined conflicting and missing evidence. The validator blocked the false-premise response. No private course material went to Gemini. The automated suite passed 107 tests, including quota, timeout, course isolation and evidence checks.

## Retrieval development results

Both sets are AI drafts reused for calibration and development. The team inspected these results while refining selection. Configuration D uses BM25L, qllama/bge-m3:latest, reciprocal rank fusion and Xenova/ms-marco-MiniLM-L-6-v2. The reranker uses two CPU threads.

| Metric | Video | PDF |
| --- | --- | --- |
| Questions | 20 | 21 |
| Hit@5 | 85.7% | 85.7% |
| Passage citation accuracy | 56.5% | 37.5% |
| Not-found accuracy | 100% | 57.1% |
| False declines | 0% | 14.3% |
| Median retrieval time | 1.59 s | 3.33 s |
| 95th percentile | 2.78 s | 3.77 s |

Video used questions_v1 at −3.4361047744750977. PDF used dsa_auction_dev_v1 at −8.952386856079102. Each set has 14 answerable questions. Citation accuracy measures displayed locations against labels. It does not measure the truth of generated answers.

## What changed in retrieval

Filtering every weak alternative lost one correct video result. Keeping the same-lecture hybrid winner when both rankings placed it in the top five restored that hit. Video citation accuracy rose from 53.8% on Day 10 to 56.5%. Two answerable questions still missed the labelled interval.

PDF support now matches pages across split chunks. The filter drops secondary pages that match a strict subset of the leading passage’s query terms. PDF citation accuracy rose from 29.3% in the earlier Day 11 run to 37.5% without changing Hit@5. Three of seven unsupported questions still returned passages. The 90% Hit@5 and 85% citation targets remain unmet.

## Final evaluation pending

Use the blank human_questions_template.csv to collect 60 independently written questions, including at least 18 unanswerable ones. Keep completed sheets private. Record the source filename and page or timestamp for answerable rows. Convert the collection sheet to the evaluator’s labelled format and verify locations before scoring. Keep the independent set separate from calibration.
