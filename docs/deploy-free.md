# Free public demo: Neon + Render + Vercel

A read-only demo anyone can open with no login, at no cost:

```
browser ──> Vercel (Next.js, web/) ──server-side fetch──> Render (FastAPI, Docker) ──> Neon (Postgres + pgvector)
   └──── client-side fetch (review page, chunk viewer) ────┘
```

- **No paid calls.** `DEMO_MODE=true` blocks every Claude path (agent, classifier, judge) in code, and the
  API has no LLM endpoint at all. No `ANTHROPIC_API_KEY` is set anywhere in the demo.
- **No writes.** Review decisions return 403 (even with a token); CORS allows `GET` only.
- **No SEC traffic.** Company pages are snapshots computed by the real endpoint at seed time
  (`api_snapshots`); the demo shows "Data as of …".
- **Rate limit:** 120 requests per minute per visitor IP.

Labels in the dashboards below were checked on 2026-12-03 and may move slightly.

## Free-tier limits (checked 2026-12-03)

| Service | Free tier | What it means here |
|---|---|---|
| [Render](https://render.com/docs/free) web service | 512 MB RAM, 0.1 CPU; sleeps after 15 min without traffic, waking takes about a minute; 750 instance hours / month per workspace; 5 GB outbound bandwidth / month (Hobby workspace); no persistent disk, may restart at any time | The API measured 119 MB peak in demo mode. One service fits even if never asleep (744 h < 750 h). Running out suspends the service; nothing is billed without a card. |
| [Neon](https://neon.com/docs/introduction/plans) Free | 1 GB storage per project; 100 CU-hours / month per project; scale to zero after 5 min (always on); 5 GB network transfer / month | The seeded demo database is 64 MB (6%). Idle time doesn't use CU-hours. Limits suspend compute or block writes; nothing is billed or deleted. |
| [Vercel](https://vercel.com/docs/plans/hobby) Hobby | 100 GB transfer, 1M function invocations, 4 active-CPU hours, 300 s max function duration / month | Pages wait up to 90 s for a waking API, well inside 300 s. Over the limit, the feature pauses; nothing is billed. |

Fly.io was not used: its free allowance needs a credit card and bills the whole month at
standard rates once usage passes it.

## Environment variables

| Where | Variable | Value | Secret? |
|---|---|---|---|
| Render | `DEMO_MODE` | `true` (set by `render.yaml`) | no |
| Render | `CLIENT_IP_HEADER` | `CF-Connecting-IP` (set by `render.yaml`) | no |
| Render | `DATABASE_URL` | Neon **direct** connection string (host without `-pooler`) | **yes** |
| Render | `SEC_USER_AGENT` | `FilingLens <name> <email>`: required at startup; the demo never calls SEC and never returns it | yes (personal) |
| Render | `API_CORS_ORIGINS` | `["https://<your-project>.vercel.app"]` (JSON list) | no |
| Render | `PORT` | set by Render (10000); don't add it | no |
| Vercel | `NEXT_PUBLIC_FILINGLENS_API_URL` | `https://filinglens-api.onrender.com` (your Render URL, no trailing slash) | no (public by design) |
| Vercel | `NEXT_PUBLIC_DEMO_MODE` | `true` | no |
| your laptop only | `DEMO_DATABASE_URL` | the Neon direct URL: a shell variable while seeding, or a line in the gitignored `.env` (`neon init` writes it there as `DATABASE_URL_UNPOOLED`; rename it, and keep `DATABASE_URL` pointing at your local database) | **yes** |

Not set anywhere in the demo: `ANTHROPIC_API_KEY`, `API_TOKEN`, `ALPHAVANTAGE_API_KEY`.

Why the **direct** Neon connection and not the pooled one: the API keeps its own small
connection pool, and psycopg's automatic prepared statements can clash with a transaction-mode
pooler. One API instance needs only a handful of connections.

## 1. Neon: create the database and seed it

1. Sign in at <https://console.neon.tech> → **New Project**.
   - Project name: `filinglens-demo`
   - Postgres version: the default
   - Cloud provider / region: **AWS US East 2 (Ohio)**, next to the Render region in `render.yaml`
   - **Create project**.
2. On the project dashboard, click **Connect**. In the dialog:
   - Branch `main`, database `neondb`, role: the default owner role
   - Turn **Connection pooling off** (the host must *not* contain `-pooler`)
   - Copy the connection string (`postgresql://...neon.tech/neondb?sslmode=require&channel_binding=require`).
3. Seed from the project folder in PowerShell. The URL is read from the clipboard so the password
   never lands in your PowerShell history:

   ```powershell
   $env:DEMO_DATABASE_URL = Get-Clipboard      # right after copying the Neon string
   uv run filinglens demo seed                 # asks before replacing anything; a few minutes
   Remove-Item Env:DEMO_DATABASE_URL
   ```

   You should see steps `1/6` to `6/6`, `4/6 scrubbed and scanned a staging copy: clean`, every table with
   equal counts (e.g. `risk_factors 1354 -> 1354`, `api_snapshots 25 -> 25`), no `MISMATCH`, and
   `demo database size: ~64 MB (6% of Neon Free's 1 GB)`.

   What it does: migrates your local database, stores the 25 company snapshots, `pg_dump`s the local
   database, and restores it into a local **staging** database (`filinglens_seed_staging`). There it leaves
   out the `audit_log` rows, clears `review_queue.reviewer`, and scans every text, JSON and array column for
   your `SEC_USER_AGENT`, the name words in it, any email address and local file paths. Any match stops the
   seed with the masked matches listed, before Neon is touched. Only a clean staging copy is dumped and
   restored on Neon in one transaction (all or nothing); row counts are then compared table by table.

   Rehearse first, for free, against a throwaway local database:
   `uv run filinglens demo seed --target-url local:filinglens_demo_rehearsal --skip-snapshot --yes`.
   For the name check to mean anything, your local `.env` must hold your real `SEC_USER_AGENT`
   (the one you will give Render), not the `.env.example` placeholder. The password goes to `pg_dump`/`pg_restore` as `PGPASSWORD`, never
   on a command line.

## 2. Render: deploy the API

Prerequisite: the repository is on GitHub with `render.yaml` at its root.

1. Sign in at <https://dashboard.render.com> (sign up with GitHub; no card needed for free services).
2. **New** (top right) → **Blueprint**.
3. Connect your GitHub account if asked, pick the **FilingLens** repository → **Connect**.
4. Blueprint name: `filinglens`. Render reads `render.yaml` and lists one web service,
   `filinglens-api` (Docker, Free, Ohio).
5. Render asks for the variables marked `sync: false`:
   - `DATABASE_URL`: paste the Neon direct connection string from step 1.2
   - `SEC_USER_AGENT`: `FilingLens <your name> <your email>`
   - `API_CORS_ORIGINS`: `["https://filinglens.vercel.app"]` for now; you'll correct it in step 4.
6. **Apply** (or **Deploy Blueprint**). The first Docker build takes a few minutes; watch **Logs**.
   It's done when the log shows `Uvicorn running on http://0.0.0.0:10000` and the service shows **Live**.
7. Copy the service URL from the top of the service page, e.g. `https://filinglens-api.onrender.com`.
8. Check it in a browser:
   - `<url>/health` → `{"ok":true,"demo":true}`
   - `<url>/api/health` → `"demo":true,"database":true,"risk_store":true`
   - `<url>/api/companies/AAPL` → JSON with `"as_of"` set

## 3. Vercel: deploy the web app

1. Sign in at <https://vercel.com> with GitHub → **Add New…** → **Project**.
2. **Import** the FilingLens repository.
3. Configure:
   - **Root Directory**: **Edit** → choose `web` → **Continue**
   - Framework Preset: **Next.js** (detected)
   - **Environment Variables**: add `NEXT_PUBLIC_FILINGLENS_API_URL` = your Render URL (no trailing slash)
     and `NEXT_PUBLIC_DEMO_MODE` = `true`.
4. **Deploy**. When it finishes, open the production URL, e.g. `https://filinglens.vercel.app`
   (**Project → Settings → Domains** shows it).

`NEXT_PUBLIC_` values are compiled into the build: after changing one, redeploy (step 6).

## 4. Connect them (CORS)

1. Render → `filinglens-api` → **Environment** → edit `API_CORS_ORIGINS` →
   `["https://<your-project>.vercel.app"]` (exactly the production URL, `https://`, no trailing slash).
2. **Save, rebuild, and deploy** (or **Save and deploy**).

Only that origin can call the API from a browser (the review page and the chunk viewer do).
Vercel *preview* deployments have other URLs and will show CORS errors on those two views; the
server-rendered pages still work there.

## 5. Verify the deployed demo

```powershell
$api = "https://filinglens-api.onrender.com"   # your Render URL
Invoke-RestMethod "$api/health"                 # ok=True, demo=True
# Writes are refused (expect 403):
try { Invoke-RestMethod -Method Post "$api/api/review/1/decision" -ContentType "application/json" `
  -Body '{"decision":"approve","reviewer":"x","reason":"y"}' } catch { $_.Exception.Response.StatusCode.value__ }
```

**Rate limit and forged headers.** Visitors must not be able to get a fresh rate-limit bucket by
sending fake client-IP headers. Send 125 requests, each with a different forged `CF-Connecting-IP`
and `X-Forwarded-For`:

```powershell
1..125 | ForEach-Object {
  $fake = "203.0.113.$($_ % 250)"
  try { (Invoke-WebRequest "$api/api/companies" -UseBasicParsing `
          -Headers @{ "CF-Connecting-IP" = $fake; "X-Forwarded-For" = $fake }).StatusCode }
  catch { [int]$_.Exception.Response.StatusCode }
} | Group-Object | Select-Object Name, Count
```

- **Expected:** about 120 × `200`, then `429`s. The edge replaced the forged header with your real IP, so
  all requests shared one bucket. Any non-200 for forged requests (e.g. the edge rejecting them) is fine too.
- **Not OK:** 125 × `200`. Then the header is not being overwritten. Delete `CLIENT_IP_HEADER` in Render's
  **Environment** (the limiter then keys on the proxy connection: one shared bucket, not forgeable) and
  re-run the check.

Then open the Vercel URL on your phone: the "Read-only demo" banner, the 25 companies, a company page
with "Data as of …", a risk factor's citation opening its chunk, and the review page saying it is read-only.

## How the client IP is chosen (and why not X-Forwarded-For)

- Render's proxy *appends* to `X-Forwarded-For` instead of replacing it, so its leftmost entries are
  whatever the visitor sent. uvicorn's `--proxy-headers` with `--forwarded-allow-ips="*"` would trust them
  and hand every forged value a new rate-limit bucket.
- Trusting only Render's proxy addresses would fix that, but Render doesn't publish fixed proxy IP ranges,
  and a wrong guess silently breaks either way.
- So the image runs uvicorn with `--no-proxy-headers`, and the rate limiter reads `CLIENT_IP_HEADER`
  (`CF-Connecting-IP`), which Render's Cloudflare edge sets on every request to a public web service and
  overwrites when a client sends one. When the header is missing, the key is the TCP peer: shared, but
  not forgeable.
- This relies on Render keeping Cloudflare in front of web services, which Render describes in articles
  but not as a formal header contract. That's why step 5's forged-header check exists. Run it again after
  any infrastructure change.

## Redeploying

| What changed | Do this |
|---|---|
| API code (`src/`, `Dockerfile`, `config/`) | Push to `main`. Render redeploys after CI passes (`autoDeployTrigger: checksPass`). |
| Web code (`web/`) | Push to `main`. Vercel redeploys automatically. |
| Data (new filings, re-classification, prices, new migration) | Update the local database (`ingest`, `risk ingest --all`, `risk classify --local --all`, …), then re-run the seed (step 1.3). It replaces the demo database in one transaction. |
| API response schema | `uv run filinglens api openapi`, `cd web; npm run gen:api`, then re-run the seed so the snapshots match (otherwise company pages return 503 "snapshot is out of date"). |
| A `NEXT_PUBLIC_` variable | Vercel → **Deployments** → latest → **⋯** → **Redeploy**. |
| An API variable | Render → **Environment** → edit → **Save, rebuild, and deploy**. |

## Cold starts

After 15 idle minutes Render stops the API. The next visitor's page request wakes it (about a minute).
Meanwhile Vercel streams the page shell with "Loading…", which turns into "Waking up the server…"
after 3 seconds. The page waits up to 90 seconds; if that fails, it shows a **Try again** button.
Neon also wakes on the first query (usually well under a second).
