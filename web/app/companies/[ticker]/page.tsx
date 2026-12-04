import Link from "next/link";
import { AtAGlance } from "@/components/AtAGlance";
import { CadenceTimeline } from "@/components/CadenceTimeline";
import { PriceLine } from "@/components/PriceLine";
import { QuarterBars } from "@/components/QuarterBars";
import { Categories, Citations, RiskTable } from "@/components/RiskTable";
import { SentenceDiff } from "@/components/SentenceDiff";
import { ErrorBanner } from "@/components/Status";
import { api, ApiError, type CompanyDetail, type RiskChange } from "@/lib/api";
import { byChangeKind, CHANGE_KIND_HELP, CHANGE_KIND_LABELS, changeCountsLine, sentenceDelta } from "@/lib/changes";
import { edgarCompanyUrl, marketCapLabel, shortDate } from "@/lib/format";

export const dynamic = "force-dynamic";

function ChangeGroup({ title, items, ticker }: { title: string; items: RiskChange[]; ticker: string }) {
  if (items.length === 0) return null;
  return (
    <div style={{ marginBottom: 16 }}>
      <h3>
        {title} ({items.length})
      </h3>
      <ul style={{ margin: 0, paddingLeft: 18 }}>
        {items.map((c, i) => {
          const f = c.latest ?? c.prior;
          return (
            <li key={`${c.status}-${f?.factor_id ?? i}`} style={{ marginBottom: 6 }}>
              {f?.heading ?? "(untitled)"} {f && <Categories values={f.categories} />}
              {c.change_kind && (
                <span className={`kind-tag ${c.change_kind}`} title={CHANGE_KIND_HELP[c.change_kind]}>
                  {CHANGE_KIND_LABELS[c.change_kind]}
                </span>
              )}
              {c.change_kind && c.change_kind !== "identical" && (
                <span className="small muted"> {sentenceDelta(c)}</span>
              )}{" "}
              {f && <Citations ids={f.cited_chunk_ids} />}
              {/* Older demo snapshots have no change_kind and no stored diffs: no button then. */}
              {c.status === "changed" && c.latest && c.prior && c.change_kind && c.change_kind !== "identical" && (
                <SentenceDiff ticker={ticker} factorId={c.latest.factor_id} />
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export default async function CompanyPage({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker } = await params;
  let data: CompanyDetail;
  try {
    data = await api.company(ticker);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) {
      return (
        <>
          <h1>{ticker.toUpperCase()}</h1>
          <div className="banner">Not found: {e.message}</div>
          <Link href="/">Back to companies</Link>
        </>
      );
    }
    return <ErrorBanner error={e} />;
  }
  const { company, filings, financials, risks, changes, prices } = data;
  const counts = Object.fromEntries(filings.counts.map((c) => [c.form, c]));
  const by = (s: string) => changes.changes.filter((c) => c.status === s);
  const mcap = marketCapLabel(prices);

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <h1>
            {company.name} <span className="muted">({company.ticker})</span>
          </h1>
          <p className="muted small" style={{ margin: 0 }}>
            CIK {company.cik} · {company.sic_description ?? "SIC n/a"} · fiscal year ends {company.fiscal_year_end ?? "n/a"}
            {company.predecessor_ciks.length > 0 && <> · includes predecessor CIK {company.predecessor_ciks.join(", ")}</>}
          </p>
          {data.as_of && (
            <p className="as-of small" title="A stored snapshot: the demo does not query SEC live.">
              Data as of {shortDate(data.as_of)} · stored snapshot
            </p>
          )}
        </div>
        <a href={edgarCompanyUrl(company.cik)} target="_blank" rel="noreferrer" className="small">
          Filings on EDGAR
        </a>
      </div>

      {data.glance && (
        <div style={{ marginTop: 16 }}>
          <AtAGlance glance={data.glance} />
        </div>
      )}

      <section className="card" style={{ marginTop: 16 }}>
        <h2>Filing cadence</h2>
        <p className="small muted">
          {filings.window_start} to {filings.window_end}:{" "}
          {["10-K", "10-Q", "8-K", "DEF 14A"]
            .map((f) => `${counts[f]?.count ?? 0} ${f}${counts[f]?.amendments ? ` (+${counts[f]?.amendments} amended)` : ""}`)
            .join(" · ")}
          .{" "}
          {filings.fiscal_years.every((y) => y.complete || y.in_progress)
            ? "Every completed fiscal year had its three 10-Qs."
            : "Some fiscal years are missing 10-Qs."}
        </p>
        <CadenceTimeline filings={filings.filings} start={filings.window_start} end={filings.window_end} />
      </section>

      <div className="grid-2">
        <section className="card">
          <QuarterBars title="Revenue" concept={financials.revenue.concept} quarters={financials.revenue.quarters} />
          {financials.revenue.warnings.map((w) => (
            <p key={w} className="small muted">
              {w}
            </p>
          ))}
        </section>
        <section className="card">
          <QuarterBars title="Net income" concept={financials.net_income.concept} quarters={financials.net_income.quarters} />
          {financials.net_income.warnings.map((w) => (
            <p key={w} className="small muted">
              {w}
            </p>
          ))}
        </section>
      </div>
      <p className="small muted">The latest two fiscal quarters are highlighted. Values are exact XBRL figures (hover for the source).</p>

      <section className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2>Share price</h2>
          {prices.status === "available" && mcap ? (
            <span className="small">
              <strong>{mcap.value}</strong> <span className="muted">({mcap.basis})</span>
            </span>
          ) : null}
        </div>
        {prices.status === "available" ? (
          <>
            <PriceLine points={prices.closes} />
            <p className="small muted" style={{ marginBottom: 0 }}>
              {prices.source}. Last trading day {prices.last_trading_day ? shortDate(prices.last_trading_day) : "n/a"}.
              {prices.shares_source ? ` Shares outstanding from ${prices.shares_source}.` : ""}
              Market data for context only: FilingLens does not give ratings, recommendations or price targets.
            </p>
            {!mcap && (
              <p className="small muted" style={{ marginBottom: 0 }}>
                Market cap not shown: the latest filing reports no single shares-outstanding figure (for example,
                several share classes).
              </p>
            )}
          </>
        ) : (
          <p className="muted">{prices.message}</p>
        )}
      </section>

      <section className="card">
        <h2>Risk factors {risks.fiscal_year ? `· FY${risks.fiscal_year} 10-K` : ""}</h2>
        {risks.needs_review && (
          <div className="banner">
            Low-confidence extraction ({risks.extraction_confidence}): a person should check it against the filing.
          </div>
        )}
        {risks.status === "available" ? <RiskTable factors={risks.factors} /> : <p className="muted">{risks.message}</p>}
      </section>

      <section className="card" id="what-changed">
        <h2>
          What changed {changes.from_year ? `· FY${changes.from_year} → FY${changes.to_year}` : ""}
        </h2>
        {changes.status === "available" ? (
          <>
            <p className="small muted">
              {changeCountsLine(changes.counts)}. Changed factors are tagged by what differs sentence by sentence:
              dates or figures only, edits only (every change edits a sentence that was already there), or
              substantive (sentences added or removed outright).
            </p>
            <ChangeGroup title="New" items={by("new")} ticker={company.ticker} />
            <ChangeGroup title="Removed" items={by("removed")} ticker={company.ticker} />
            <ChangeGroup title="Changed" items={byChangeKind(by("changed"))} ticker={company.ticker} />
          </>
        ) : (
          <p className="muted">{changes.message}</p>
        )}
      </section>
    </>
  );
}
