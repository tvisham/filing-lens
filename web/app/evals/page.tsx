import { MetricTrend, type TrendPoint } from "@/components/MetricTrend";
import { ErrorBanner, Status } from "@/components/Status";
import { api, type EvalRunDetail, type EvalRunSummary } from "@/lib/api";
import { caseDetailLines, evalCost } from "@/lib/format";

type Case = EvalRunDetail["failed_cases"][number];
type Metric = EvalRunDetail["metrics"][number];

/** Flagged cases grouped by the metric they belong to (a case's metric may be a prefix of the
 * metric's name, e.g. silver_category -> silver_category_agreement). Report-only metrics have
 * no threshold and never fail the gate. */
function groupCases(cases: Case[], metrics: Metric[]) {
  const groups = new Map<string, { metric: Metric | undefined; cases: Case[] }>();
  for (const c of cases) {
    const m = metrics.find((x) => x.metric === c.metric) ?? metrics.find((x) => x.metric.startsWith(c.metric));
    const key = m?.metric ?? c.metric;
    const g = groups.get(key) ?? { metric: m, cases: [] };
    g.cases.push(c);
    groups.set(key, g);
  }
  return [...groups].map(([name, g]) => ({
    name,
    cases: g.cases,
    reportOnly: g.metric !== undefined && Object.keys(g.metric.threshold).length === 0,
  }));
}

function CaseTable({ cases }: { cases: Case[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Case</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody>
          {cases.map((c) => (
            <tr key={`${c.metric}-${c.case_id}`}>
              <td className="mono" style={{ whiteSpace: "nowrap" }}>
                {c.case_id}
              </td>
              <td className="small">
                <dl className="case-lines">
                  {caseDetailLines(c.details).map(([k, v]) => (
                    <div key={k} style={{ display: "contents" }}>
                      <dt>{k}</dt>
                      <dd>{v}</dd>
                    </div>
                  ))}
                </dl>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export const dynamic = "force-dynamic";

export default async function EvalsPage({ searchParams }: { searchParams: Promise<{ run?: string }> }) {
  const { run: selected } = await searchParams;
  let runs: EvalRunSummary[] = [];
  let detail: EvalRunDetail | null = null;
  let error: unknown = null;
  try {
    runs = await api.evals();
    const target = selected ?? runs.at(-1)?.id;
    if (target) detail = await api.evalRun(target);
  } catch (e) {
    error = e;
  }

  // One small multiple per metric (no shared axis across metrics of different scales).
  const series = new Map<string, { points: TrendPoint[]; threshold: Record<string, number> }>();
  for (const r of runs) {
    for (const m of r.metrics) {
      if (m.value === null || m.value === undefined) continue;
      const s = series.get(m.metric) ?? { points: [], threshold: m.threshold };
      s.points.push({ runId: r.id, at: r.started_at, value: m.value, passed: m.passed ?? null });
      series.set(m.metric, s);
    }
  }

  return (
    <>
      <h1>Evals</h1>
      <p className="muted">Smoke runs gate every pull request; the full suite (LLM metrics, cost, latency) runs nightly.</p>
      {error ? <ErrorBanner error={error} /> : null}
      {runs.length === 0 && !error && <p className="muted">No eval runs yet: <code>uv run filinglens eval run --suite smoke</code></p>}

      {detail && (
        <section className="card">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>
              {detail.suite} run · {detail.started_at.slice(0, 16).replace("T", " ")} UTC
            </h2>
            <span className="row">
              Gate: <Status passed={detail.passed} />
              <span className="muted small">cost {evalCost(detail.cost_usd)}</span>
            </span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Value</th>
                  <th>Threshold</th>
                  <th>Cases</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {detail.metrics.map((m) => (
                  <tr key={m.metric}>
                    <td>{m.metric}</td>
                    <td className="mono">{m.value ?? "—"}</td>
                    <td className="mono">
                      {Object.entries(m.threshold)
                        .map(([k, v]) => `${k} ${v}`)
                        .join(", ")}
                    </td>
                    <td>{m.n_cases}</td>
                    <td>
                      <Status passed={m.passed} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3 style={{ marginTop: 16 }}>Flagged cases ({detail.failed_cases.length})</h3>
          {detail.failed_cases.length === 0 ? (
            <p className="muted small">None.</p>
          ) : (
            <>
              <p className="small muted">
                A metric can pass while single cases fall below its bar. Report-only metrics have no threshold and
                never fail the gate.
              </p>
              {groupCases(detail.failed_cases, detail.metrics).map((g) => (
                <details key={g.name} open={!g.reportOnly}>
                  <summary>
                    {g.reportOnly ? (
                      <>
                        {g.name.startsWith("silver") ? "Disagreements with filer headings" : "Report-only cases"} ·{" "}
                        <span className="mono">{g.name}</span> ({g.cases.length}, report-only)
                      </>
                    ) : (
                      <>
                        Below the per-case bar · <span className="mono">{g.name}</span> ({g.cases.length})
                      </>
                    )}
                  </summary>
                  <CaseTable cases={g.cases} />
                </details>
              ))}
            </>
          )}
        </section>
      )}

      {series.size > 0 && (
        <section>
          <h2>Trends</h2>
          <div className="grid-2" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
            {[...series].map(([metric, s]) => (
              <MetricTrend key={metric} metric={metric} points={s.points} threshold={s.threshold} />
            ))}
          </div>
        </section>
      )}

      {runs.length > 1 && (
        <section className="card" style={{ marginTop: 16 }}>
          <h2>All runs</h2>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {[...runs].reverse().map((r) => (
              <li key={r.id}>
                <a href={`/evals?run=${encodeURIComponent(r.id)}`}>
                  {r.suite} · {r.started_at.slice(0, 16).replace("T", " ")}
                </a>{" "}
                <Status passed={r.passed} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
