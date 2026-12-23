# Day 10 — Gemini answers

Check the Gemini box for a single question. Local retrieval runs first. Only calibrated matches go to Gemini 3.1 Flash-Lite, with up to five labelled passages. Each claim must cite at least one supplied label. Open the numbered links to check the evidence. Label validation cannot establish factual accuracy.

## Connection delay

The earlier search took 172.78 seconds. On this machine DNS returned eight IPv6 addresses before IPv4. None connected within a two-second probe. IPv4 connected in 0.38–0.39 seconds. The previous client tried each address sequentially with a fresh timeout. The original run had no per-address trace.

HTTPX with AnyIO now overlaps IPv6 and IPv4 attempts and applies one 30-second deadline to the Gemini exchange. Local indexing and retrieval have separate timings. A local server that sent one byte per second triggered the timeout fallback after 30.63 seconds including setup and cleanup. Sources remain available.

## Verification

- Two direct live requests with synthetic passages took 5.28 and 1.92 seconds. Both identified room 731 and cited the Orchid passage.
- In a separate WebView2 desktop run, Gemini took 9.47 seconds. The consent box cleared after submission and clicking the citation opened the rendered second page of four.
- A temporary four-page PDF went through upload, BGE-M3 indexing, automatic calibration, hybrid retrieval, MiniLM reranking and Gemini. The search took 13.33 seconds including 11.95 seconds for generation. The answer cited page 2. Upload and calibration took 52 seconds separately.
- Local re-extraction reproduced all 51 stored passages across two PDFs and matched their page numbers. First and last cited pages rendered for both files. No private passages went to Gemini.
- The automated suite passed 101 tests. It covers consent, previews, declined searches, malformed citations, quota errors, cancellation and source fallback.

The [saved retrieval run](../eval/results/day7-20261223T083912292809Z.json) used configuration D with BM25L, qllama/bge-m3:latest, RRF and Xenova/ms-marco-MiniLM-L-6-v2 at cutoff −3.4361047744750977. It found a labelled match for 12 of 14 answerable questions. Not-found accuracy was 6/6 with 0/14 false declines. Passage citation accuracy was 53.8%, so check the displayed evidence.

The same AI-drafted questions_v1 set was used for calibration and evaluation. Independent human-written questions with verified source locations are still needed to measure generalization. Local answer generation remains deferred.
