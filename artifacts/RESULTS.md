# Measured results

## Functional verification

- 17 pytest cases passed, including duplicate reference resolution, out-of-order ingestion, receipt-cutoff replay, competing-inflow bounds, cycle and tie handling, depth, breadth and result caps, duplicate and partial reversals, future feature leakage and persistence after process restart.
- The draft verifier blocked all 7 deliberately fabricated claims. The test covered altered amounts, incorrect counterparts and times, incorrect references, a late receipt, an unsupported assertion and an invented event.
- The exported showcase fixture reproduced the same run ID and full trace payload.
- The Vite production build passed. Browser checks covered duplicate-reference disambiguation, replay presets, evidence inspection, draft saving, case review overrides, scale threshold exploration and threshold-versioned ranking review.

## Trace latency

Apple M3 Pro, 18 GB unified memory, macOS 26.6.1, Python 3.12.5 and DuckDB 1.4.4 with one thread. Each trace used three hops, a 120-minute horizon, breadth 16 and a 70-movement cap. Times measure local trace execution with serialized response models. Warm runs reused a connection after five untimed traces. Fresh-connection runs included connection open and close. The OS file cache remained in place.

| Dataset | Unique movements | Samples per setup | Warm p50 | Warm p95 | Fresh p50 | Fresh p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Smoke | 1,512 | 24 | 7.56 ms | 8.18 ms | 13.68 ms | 14.64 ms |
| Scale | 40,200 | 72 | 10.51 ms | 12.20 ms | 17.17 ms | 18.49 ms |

The warm p95 target was 100 ms for these configurations. The raw samples include alert alias, setup, movement count and elapsed milliseconds.

[Raw scale latency](BENCH-V1-S42-F300-P122-N72-H3-W120-C2500/latency.json) · [Raw smoke latency](BENCH-V1-S42-F36-P30-N24-H3-W120-C2500/latency.json) · [Ranking model card](../MODEL_CARD.md).
