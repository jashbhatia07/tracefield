# Tracefield · Banking Investigation Workbench

Tracefield is a localhost application for investigating fictional prepaid INR payments. It pairs an as-of ledger, deterministic movement trace, evidence inspector, draft memo and review history. A separate benchmark compares a baseline and a graph-assisted LightGBM ranker on synthetic alerts.

[Open the public fixture demo](https://tracefield.uniquevale128.chatgpt.site/)

The public demo presents both Python-generated replays, the ledger evidence, the draft and the measured ranking benchmarks. Review actions stay in the current tab. Source intake, arbitrary replay settings and persistent DuckDB review history are available in the local application.

## Start locally

Use Python 3.11 or 3.12 and Node.js 20 or later.

```bash
./dev
```

Open [the local workbench](http://127.0.0.1:8042/). The first run installs the pinned application dependencies and builds the Vite frontend. Later runs reuse the installed packages. The app binds to loopback, stores cases and decisions in `.state/workbench.duckdb` and serves the built frontend and API from the same origin. Set `WORKBENCH_DB` or `WORKBENCH_PORT` to use a different database or port. Runtime uses bundled synthetic fixtures and measured benchmark artifacts, with no model weights required.

To install first and run with network access disabled afterward:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix web ci
./dev
```

## One-minute walkthrough

1. Open **CASE-1042**. The workbench loads the ₹10,000 reported movement **EV-501** and selects **EV-503**, the ₹6,000 onward payment. The competing ₹8,500 inflow **EV-502** is visible in the graph and timeline. The ledger shows a disputed-source range of ₹0–₹6,000 for EV-503.
2. Switch between **Before reversal** at 10:15 IST and **After reversal** at 10:40 IST. The ₹2,000 reversal occurred at 10:12 and arrived at 10:28. The observed EV-503 amount stays ₹6,000. Its outstanding ledger amount changes from ₹6,000 to ₹4,000 once the reversal is received.
3. Select **EV-505** in the timeline to inspect the adjacent merchant movement. Its possible downstream link remains uncertain. Open **Draft** to inspect evidence-linked sentences, add a labeled inference and download the draft memo. Open **Review** to append a decision with a reviewer alias and rationale.
4. Use **Export replay** to download the complete synthetic fixture and replay settings with the saved result. Open **Benchmarks** to inspect the held-out benchmark, move the threshold and inspect false positives and misses.

To try reference disambiguation, select **New case** and use `REF-7Q2M` as prefilled. The intake lists the payments from 17 and 18 April 2026 with their different amounts and event IDs.

## Reproduce the evidence

```bash
.venv/bin/python -m app.replay artifacts/showcase/CASE-1042-replay.json
```

The command loads the included fixture into DuckDB, recomputes the trace, and compares the full result, ledger, context and settings. The bundled [showcase memo](artifacts/showcase/CASE-1042-memo.md) is an example draft from that replay. Browser exports use the same format.

The trace walks forward in UTC occurrence order with event ID as the tie-break. Every edge meets the receipt cutoff. Breadth, depth, result size and contextual inflows have separate caps. It records the shortest discovered hop and the observed parent candidates within scope. A versioned dataset is sealed once loaded. Identical import IDs deduplicate and conflicting copies are rejected.

Downstream bounds estimate feasible disputed-source attribution per edge. The upper bound uses the observed movement, seed and possible upstream sources. The lower bound is zero where opening balances and competing funds leave attribution unresolved. Alternatives overlap across edges. A linked reversal affects the original payment's outstanding amount once. A received reversal outside the trace horizon is reflected in the as-of outstanding amount and identified as outside graph scope.

Review events append with an expected previous revision. The local API serializes writes within one server process and rejects stale revisions. Review decisions retain their original evidence, actor alias and rationale. The prototype assumes a trusted local workstation and one writer process. Analyst aliases are labels. Database operators can alter the file directly.

## Draft verification

Templates render reference, amount, time and counterparties from the replay ledger. The verifier checks a proposal's fact ID, visible evidence IDs and exact match to one of two approved wordings derived from those fields. Labeled annotations require linked evidence and stay pending for a second reviewer. Rejected proposals remain inspectable in the draft and in the stored verification event. The memo includes verified facts, pending annotations, questions and review history with evidence anchors.

The optional local wording path accepts a Qwen-compatible GGUF and a local `llama-cli` executable. Set absolute paths in `WORKBENCH_QWEN_GGUF` and `WORKBENCH_LLAMA_CLI`, then set `useLocalModel: true` on the draft endpoint. Each proposed wording passes the same checks. Format errors, process failures and unsupported wording leave the deterministic templates available. The delivered build was verified in template mode. No live Qwen inference, hardware use or inference cost was measured.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/cases` | Open a case or return a duplicate-reference choice |
| POST | `/api/cases/{id}/trace` | Run and store an as-of trace |
| GET | `/api/cases/{id}/trace/{runId}` | Load an exact stored trace |
| GET, POST | `/api/cases/{id}/review` | Read history or append a reviewed decision |
| POST | `/api/cases/{id}/draft` | Verify and save draft statements |
| GET | `/api/cases/{id}/draft/{runId}` | Inspect saved or template draft |
| GET | `/api/cases/{id}/export/{runId}` | Download the exact fixture and replay bundle |
| GET | `/api/cases/{id}/memo/{runId}` | Download a draft Markdown memo |
| GET | `/api/benchmarks/{runId}` | Read ranking scores, split checks and latency summary |
| GET | `/api/benchmarks/{runId}/latency` | Read individual latency measurements |
| GET, POST | `/api/benchmarks/{runId}/review` | Read or append threshold-versioned ranking adjustments |

FastAPI serves the API schema as [local OpenAPI JSON](http://127.0.0.1:8042/openapi.json).

## Build the static demo

Install the application and frontend dependencies as described above, then run `scripts/build-demo /absolute/path/to/output`. The build exports both fixture replays using the local Python engine and bundles them with the measured benchmark results. The browser uses those snapshots and keeps its review events in tab memory.

## Tests and seeded benchmarks

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m app.evaluate --config configs/smoke.toml
.venv/bin/python -m app.evaluate --config configs/scale.toml
npm --prefix web run build
```

On macOS, LightGBM's wheel requires a compatible OpenMP runtime. The measured runs used the existing arm64 `libomp.dylib` with its directory on `DYLD_LIBRARY_PATH`. The runtime requirements for the workbench are independent of LightGBM.

Each benchmark directory holds the fitted model, split assignments, pre-fit eligibility checks, full alert scores and feature contributions, and individual latency samples. [Model card](MODEL_CARD.md) · [Measured results](artifacts/RESULTS.md).

DuckDB ledger lookups use single-column ART indexes for reference, source, destination and reversal link. The query planner selects the access path for each query. LightGBM scores use probability output and the explanation view uses raw margins. [DuckDB indexing reference](https://duckdb.org/docs/current/guides/performance/indexing) · [LightGBM prediction reference](https://lightgbm.readthedocs.io/en/stable/pythonapi/lightgbm.Booster.html#lightgbm.Booster.predict).
