# FilingLens CLI reference

Everything runs through `uv run filinglens ...` (or `filinglens ...` inside the virtual environment).
`filinglens <command> --help` prints the options for any command. Commands that call Claude and
cost money are marked **(paid)**; everything else is free.

## Setup

```powershell
uv sync                                    # core install (no torch)
uv sync --extra embeddings --extra localdb # + local embeddings (torch) and the embedded PostgreSQL
Copy-Item .env.example .env                # set SEC_USER_AGENT="FilingLens <name> <email>"
uv run alembic upgrade head                # create / migrate the schema (migrations 0001-0006)
```

`DATABASE_URL="local"` starts an embedded PostgreSQL 16 + pgvector in `data/pgdata`. Any other
Postgres with pgvector works too: `postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require`.

## Reports without a database

| Command | What it does |
|---|---|
| `report cadence TICKER` | Filing counts and dates (10-K, 10-Q, 8-K, DEF 14A) over 3 years vs the expected cadence |
| `report financials TICKER` | Last two completed fiscal quarters of revenue and net income, with source accessions |

## Ingestion

| Command | What it does |
|---|---|
| `ingest [--dry-run] [--as-of YYYY-MM-DD]` | Fetch, compute and store cadence and financials for every company in `config/companies.yaml` |
| `ingest --bulk-dir data/bulk` | Same, read from SEC's nightly bulk ZIPs instead of one request per company |
| `bulk download [--dir data/bulk] [--yes]` | Download `companyfacts.zip` and `submissions.zip` (several GB) |
| `universe build --top 500` | Rank companies by latest reported public float (`dei:EntityPublicFloat`) into `config/universe_500.yaml` |

## Risk factors

| Command | What it does |
|---|---|
| `risk ingest TICKERS... \| --all` | Extract Item 1A from the latest two 10-Ks, chunk, embed and diff them (free; add `--force` to redo) |
| `risk ingest ... --classify` | **(paid)** also classify with Claude (logged to `agent_runs`) |
| `risk ingest --sample N --seed S --max-cost USD --classify` | **(paid)** classify a random sample, stopping before the estimated spend passes `--max-cost` |
| `risk classify --local TICKERS... \| --all` | Free local classifier: embedding zero-shot categories, extractive summaries, no severity |
| `risk show TICKER` | Print stored risk factors |
| `risk changes TICKER` | Print the stored year-over-year diff (new / removed / changed / unchanged) |
| `risk report --all [--out reports/risk-summaries.md]` | Write a Markdown summary of every company's latest risk factors |

`risk ingest --no-db` keeps everything in memory and prints it.

## Prices (optional)

Needs a free `ALPHAVANTAGE_API_KEY` (25 requests per day, last ~100 trading days).

| Command | What it does |
|---|---|
| `prices fetch TICKERS... \| --all` | Fetch and store end-of-day closes (one request per ticker) |
| `prices show TICKER` | Stored closes and the approximate market cap (last close x SEC shares outstanding) |

## Agent scenarios (paid)

Every run goes through the guardrails, is logged to `agent_runs`, and lands in the review queue when flagged.

| Command | Scenario |
|---|---|
| `agent profile TICKER` | (a) single-company profile: cadence, financials, top risks |
| `agent sector SECTOR` | (b) compare risk factors across one sector |
| `agent changes TICKER` | (c) what changed in the risk factors year over year |
| `agent brief TICKER` | (d) client-meeting prep brief |
| `agent ask "QUESTION" [--no-db] [--json]` | Free-form question, answered only from FilingLens tools |

## Human review

| Command | What it does |
|---|---|
| `review list [--status pending\|all\|...]` / `review show ID` | Flagged agent runs and their guardrail issues |
| `review approve ID --reviewer NAME --reason TEXT` | Approve (recorded in the append-only audit log) |
| `review edit ID EDITED_JSON --reviewer NAME --reason TEXT` | Replace the output (status `edited`) |
| `review reject ID --reviewer NAME --reason TEXT` | Reject |

## Evals

See [evals.md](evals.md) for what each suite measures.

| Command | What it does |
|---|---|
| `eval run --suite smoke [--all-companies] [--no-db]` | Free gate: exits 1 if a metric is outside `evals/thresholds.yaml` |
| `eval run --suite full --yes` | **(paid)** adds the LLM metrics |
| `eval snapshot [--tickers AAPL,JPM,...]` | Write the pipeline's current values as UNVERIFIED golden rows |
| `eval label financials \| cadence \| risk TICKER \| coherence REPORT` | Verify or label golden data by hand |

## Web API and MCP server

| Command | What it does |
|---|---|
| `api serve` | FastAPI on http://127.0.0.1:8000 (`/docs` for Swagger UI) |
| `api openapi` | Write `web/openapi.json`; then `cd web; npm run gen:api` regenerates the typed client |
| `filinglens-mcp` | MCP server over stdio |
| `filinglens-mcp --http` | MCP server over Streamable HTTP |
| `uv run mcp dev src/filinglens/mcp_server/server.py` | Open the MCP Inspector against the server |

`.\dev.ps1` starts the API and the website in their own windows and opens the browser.

## Docker

[`Dockerfile`](../Dockerfile) builds one image with two entry points: the API on :8000 (default) and
the MCP server on :8765 (`docker run ... mcp`). Build with `--build-arg EXTRAS=""` to leave out torch.
[`web/Dockerfile`](../web/Dockerfile) builds the Next.js app. An Azure runbook is in
[deploy-azure.md](deploy-azure.md).
