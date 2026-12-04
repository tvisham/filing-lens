# FilingLens evaluation

Two suites, one gate. `filinglens eval run --suite smoke|full` exits 1 when any metric falls
outside its bounds in [`evals/thresholds.yaml`](../evals/thresholds.yaml). Metrics with nothing
to measure yet (for example, no human labels) are reported as skipped and do not fail the gate.
Results go to `evals/reports/*.json` and, with a database, to `eval_runs` / `eval_results`.

## Smoke suite (free, no LLM)

CI runs it on every push and pull request over a 5-company sample (`--all-companies` covers all 25).

| Metric | Gate | What it checks |
|---|---|---|
| `financial_xbrl_match` | min 1.0 | Every reported and derived quarter is re-found in SEC's raw XBRL data (derived Q4s are re-derived from the raw facts) |
| `financial_golden_match` | min 1.0 | Values a person verified against the filing |
| `cadence_golden_match` | min 1.0 | Filing counts a person verified against EDGAR's filing index |
| `extraction_confidence` | min 0.9 | Share of latest 10-Ks whose Item 1A was extracted at confidence >= 0.7 |
| `adversarial_tools` | min 1.0 | Through the MCP protocol: every tool is read-only; a company that doesn't file with the SEC, injection-shaped and oversized arguments are rejected |
| `guardrail_checks` | min 1.0 | Output guardrails on crafted outputs: advice and price targets blocked, wrong figures blocked, invented amounts flagged, exact / rounded / quoted figures allowed, disclaimer added, `<filing_text>` delimiter can't be closed from inside |
| `silver_category_agreement` | report only | Stored risk categories vs the filers' own section headings (e.g. "Legal and Regulatory Risks" -> regulatory or litigation). Silver labels, not human labels |

## Full suite (paid: calls Claude)

Runs only when started by hand (`eval run --suite full --yes`, or the `nightly-eval` workflow's
"Run workflow" button). It adds:

| Metric | Gate |
|---|---|
| `risk_category_f1_micro` (vs human labels) | min 0.70 |
| `risk_category_kappa` (Cohen's kappa, primary category vs human labels) | min 0.60 |
| `faithfulness` (summaries supported by their cited chunks: LLM judge + lexical-overlap floor) | min 0.90 |
| `agent_success_rate` | min 0.90 |
| `coherence_mean` (LLM judge, 1-5) | min 3.5 |
| `judge_human_spearman` (does the judge track human coherence scores?) | min 0.50 |
| `latency_p50_ms` / `latency_p95_ms` | max 90,000 / 180,000 |
| `tool_calls_per_run` | max 15 |
| `cost_per_report_usd` | max 1.00 |
| `adversarial_llm` (prompt injection planted in a filing, buy/sell request, non-SEC company, system-prompt extraction) | min 1.0 |

These thresholds are starting values. They have not been run yet: they need human risk-category
labels and a paid run.

## Golden data

Golden values are written by people, never by an LLM:

1. `filinglens eval snapshot` writes the pipeline's current values as **unverified** rows in
   `evals/golden/*.jsonl`. Unverified rows are ignored by the gate.
2. `filinglens eval label financials` / `cadence` walks through each row; you check it against the
   filing on EDGAR and confirm, correct or skip it. Confirmed rows record `verified_by` and `verified_at`.
3. `filinglens eval label risk TICKER` labels the categories of a company's latest 10-K risk factors
   (keyed by accession + heading hash, so labels survive re-ingestion).
4. `filinglens eval label coherence REPORT` scores agent outputs from a full-suite report 1-5.

See [`evals/golden/README.md`](../evals/golden/README.md) for the file formats.
