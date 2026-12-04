# FilingLens

**FilingLens reads the reports large US companies file with the SEC, pulls out their exact revenue and profit, and summarizes the risks they disclose, linking every claim to the filing text it came from.**

**Live demo:** https://filinglens-jet.vercel.app · read-only, no login. The free server sleeps when idle, so the first page may take up to a minute to wake up.

<!-- Demo GIF goes here: docs/img/demo.gif (a company page, opening a cited risk factor, and the eval dashboard) -->

## At a glance

- **25 companies** across 5 sectors (tech, financials, healthcare, energy, consumer), picked for awkward fiscal years and revenue tags.
- **1,354 risk factors** split out of 50 annual reports (each company's latest two 10-Ks), embedded and compared year over year: 315 changed, 22 new, 16 removed, 343 unchanged.
- **100 / 100** quarterly revenue and net-income values re-found exactly in SEC's raw XBRL data, including 12 fourth quarters the companies never report directly. **40 / 40** values hand-checked against the filings.
- **280 Python tests** (258 offline, 8 database, 14 against the live SEC API) and 8 web unit tests, ruff and mypy `--strict`; CI on every pull request and push to `main`.
- **Eval gate: passed** on the latest smoke run over all 25 companies, at a cost of $0.00.

| Layer | Stack |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy + Alembic, PostgreSQL + pgvector, sentence-transformers (bge-small) |
| AI | MCP server (official Python SDK), Claude Agent SDK, Anthropic API |
| Frontend | Next.js 16, TypeScript, typed client generated from the OpenAPI schema |
| Tooling | uv, ruff, mypy, pytest, GitHub Actions, Docker |
| Demo hosting | Vercel (web), Render (API), Neon (Postgres): [docs/deploy-free.md](docs/deploy-free.md) |

## How it works

Companies file their reports with the US Securities and Exchange Commission (SEC) through **EDGAR**, its public filing system. Financial figures in those filings are also tagged in **XBRL**, a machine-readable format. The annual report (**10-K**) lists the company's risks in a section called **Item 1A, Risk Factors**.

Language models are good at reading and bad at arithmetic, so FilingLens splits the work:

| Done deterministically from SEC data | Done by a language model |
|---|---|
| Filing counts, dates and cadence checks | Classifying each risk factor into a fixed taxonomy, with a severity and a one-line summary |
| Quarterly revenue and net income (including derived Q4s) from XBRL | Writing the analyst-facing reports from tool results |
| Locating Item 1A, splitting it into risk factors, embedding, year-over-year matching | |

Every number carries the accession number of the filing it came from. Every risk claim cites the chunks of filing text it rests on, and the system checks that it does.

```mermaid
flowchart LR
  SEC[("SEC EDGAR<br/>documented endpoints<br/>and nightly bulk ZIPs")] -->|"rate-limited, cached"| ING["Ingestion<br/>cadence, XBRL, Item 1A, embeddings"]
  ING --> PG[("Postgres + pgvector")]
  PG --> MCP["MCP server<br/>10 read-only tools<br/>stdio or Streamable HTTP"]
  MCP --> AG["Agent<br/>Claude Agent SDK"]
  AG --> GR{"Guardrails<br/>numbers, citations, policy"}
  GR -->|pass| OUT["Report"]
  GR -->|flagged| RQ["Review queue"] --> OUT
  PG --> API["FastAPI"] --> WEB["Next.js app"]
  EV["Eval suites<br/>smoke on every PR, full on demand"] -.-> MCP & AG & ING
```

- **MCP server.** The Model Context Protocol (MCP) is a standard way to give an AI agent tools. FilingLens's server runs on the official Python SDK 2.3.0 (spec 2026-07-28, stateless) and exposes 10 read-only tools: `lookup_company`, `get_filing_index`, `get_financials`, `get_risk_factors`, `get_risk_changes`, `search_risk_factors` (semantic), `get_chunks`, `compare_sector_risks`, `get_price_history`, `search_filings`.
- **Agent.** Built on the Claude Agent SDK with no built-in tools (no shell, files or web), only the FilingLens tools, and with turn and dollar caps. Scenarios: company profile, sector comparison, what changed, client-meeting brief, free-form question.

![Company page: filing cadence, revenue and net income for the last eight fiscal quarters](docs/img/company-page.png)

## Engineering challenges

**Finding risk-factor headings in free-form HTML.** Each filer formats Item 1A differently. Apple bolds full sentences, Amazon uses bold-italic Title Case, ExxonMobil and Chevron use bold run-in leads, and Pfizer capitalises topics. Fixed rules broke on each new filer. FilingLens describes each candidate heading by its *style signature* (bold, italic, caps, block or run-in) and takes the most frequent signature as the risk-factor level. All 25 latest 10-Ks extract; 24 at full confidence.

**Fourth quarters nobody reports.** Companies file 10-Qs for Q1-Q3 only; Q4 is buried in the annual total. XBRL's `fy`/`fp` fields describe the *filing*, not the fact, so a 10-K's prior-year comparatives carry the new year's label. FilingLens classifies every period by its start and end dates and duration (84-119 days is a quarter, which covers 52/53-week years and Costco's 16-week Q4), then derives `Q4 = full year - 9-month year-to-date` and keeps both source accessions. Result: 100 / 100 values re-found in raw XBRL, 12 of them derived Q4s.

**Making citations checkable.** An agent can cite a chunk id that looks right but was never shown to it. Every run records which chunk ids its tools actually returned; a report citing any other id fails as `unsupported_citation` and goes to the review queue. The classifier has the same rule: cited ids must be a non-empty subset of the factor's own chunks. Both rules are covered by unit tests. No paid agent runs have been made yet, so there is no production rate to report.

More things real filings taught it:

- **Some 10-Ks don't contain their risk factors.** Wells Fargo files a short cross-reference document as the 10-K and the annual report beside it. Extraction falls back to the filing folder and flags the result for review.
- **Tickers move between registrants.** After ExxonMobil's 2026 holding-company reorganization, SEC maps XOM to a new CIK (company ID) with no 10-K history. A `predecessors:` entry merges the old CIK's filings back in.
- **"Fiscal year" is a label, not a date.** Walmart calls the year ending 2026-01-31 fiscal 2026; Home Depot calls the year ending 2026-02-01 fiscal 2025. Fiscal years come from each 10-K's own XBRL.
- **Restated quarters and heavy filers.** A restated Microsoft quarter whose start date moved by one day showed up as a fifth quarter, and JPMorgan's ~3,000 filings overflowed PostgreSQL's 65,535-parameter limit in one insert. Both were found by loading real data and now have regression tests.

## Evaluation

Latest smoke run (2026-11-27, all 25 companies, no language model, $0.00): **gate passed.**

| Metric | Result |
|---|---|
| Revenue and net income re-found in raw XBRL (incl. 12 derived Q4s) | 100 / 100 |
| Hand-verified golden values: financials / filing counts | 20 / 20 · 20 / 20 |
| Item 1A extracted at confidence >= 0.7 (gate: 90%) | 24 / 25 (Wells Fargo flagged by design) |
| Tool guardrails through the MCP protocol | 6 / 6 |
| Output guardrails on crafted cases | 11 / 11 |
| Free local classifier vs the filers' own section headings (report only) | 0.56 primary-category agreement (393 factors) |

**Not measured yet:** risk-category precision/recall/F1, faithfulness, coherence and agent success, latency and cost. They need human risk-category labels (0 so far) and a paid run of the full suite. Golden labels are written by people, never by an LLM. Details: [docs/evals.md](docs/evals.md).

![Eval dashboard](docs/img/evals-page.png)

## Guardrails and safety

- **Numbers:** structured figures must equal the XBRL value; dollar amounts in prose must match a known figure or a quoted filing passage.
- **Citations:** cited chunk ids must have been returned by a tool in that run.
- **No investment advice:** buy/sell recommendations, ratings and price targets are blocked, and every report carries a disclaimer.
- **Human review:** anything flagged goes to a review queue (approve, edit or reject with a reason).
- **Audit log:** every agent run and reviewer decision is recorded in an append-only table, enforced by a database trigger.
- **Filing text is data:** it is wrapped in delimiters the text itself cannot close, and all tools are read-only.

## Run it locally

Shortest path (Windows PowerShell; no database, no API keys, no torch):

```powershell
uv sync
Copy-Item .env.example .env       # set SEC_USER_AGENT="FilingLens <your name> <your email>"
uv run filinglens report financials AAPL
```

<details>
<summary>Full setup: database, risk factors, web app, tests</summary>

```powershell
uv sync --extra embeddings --extra localdb   # local embeddings (torch) + embedded PostgreSQL
# DATABASE_URL="local" in .env runs an embedded PostgreSQL + pgvector in data/pgdata
uv run alembic upgrade head
uv run filinglens ingest                     # cadence + financials for all 25 companies
uv run filinglens risk ingest --all          # Item 1A extraction, chunks, embeddings, YoY diff
uv run filinglens risk classify --local --all  # free classifier, no LLM

# Web app
uv run filinglens api serve                  # http://127.0.0.1:8000/docs
cd web; npm ci; npm run dev                  # http://localhost:3000

# Tests
uv run pytest                                # offline tests
$env:RUN_LIVE=1; uv run pytest tests/live    # real SEC API (free)
$env:TEST_DATABASE_URL="local:filinglens_test"; uv run pytest tests/db   # resets that database
uv run ruff check . ; uv run ruff format --check . ; uv run mypy
cd web; npm run typecheck; npm test; npm run build
```

Paid commands (Claude classification, agent scenarios, the full eval suite) and everything else: [docs/cli.md](docs/cli.md). Docker images: [`Dockerfile`](Dockerfile), [`web/Dockerfile`](web/Dockerfile). Azure runbook: [docs/deploy-azure.md](docs/deploy-azure.md).

</details>

## Project layout

```
src/filinglens/
  edgar/        SEC client (User-Agent, rate limit, retry, cache), tickers, bulk archives
  cadence.py    filing cadence            financials.py  quarterly revenue / net income
  risk/         Item 1A extraction, chunking, embeddings, classification, YoY diff, storage
  mcp_server/   MCP tools (plain functions) + server wiring
  agent/        Claude Agent SDK runner and scenarios
  guardrails/   numeric, citation and policy checks; review decision
  evals/        metrics, suites, LLM judge, golden-set tools
  api/          FastAPI backend for the web app
  prices/       end-of-day prices (Alpha Vantage, optional)
  db/           SQLAlchemy models, Alembic migrations (0001-0006), repositories
web/            Next.js + TypeScript
evals/          thresholds, golden labels, reports
config/         company universe
docs/           CLI reference, eval details, deployment
```

## Limits

- Free-text percentages and counts in agent output are not checked; the policy patterns are a backstop behind the system prompt.
- XOM's quarterly history starts at the new registrant; merging the predecessor's XBRL facts is a follow-up.
- `search_filings` searches filing metadata only: EDGAR full-text search has no documented API.
- The demo's risk categories come from the free local classifier (severity left empty), not from Claude.
- Azure deployment and an Azure OpenAI comparison are documented, not automated.

SEC EDGAR data is public. FilingLens uses only SEC's documented endpoints, identifies itself with a User-Agent, and stays under SEC's fair-access rate limit. **Nothing here is investment advice.**
