import type { AtAGlance as Glance } from "@/lib/api";
import { changeCountsLine } from "@/lib/changes";
import { CATEGORY_LABELS } from "@/lib/format";

/** The computed half of the "At a glance" box: every figure comes from the database. */
export function AtAGlance({ glance }: { glance: Glance }) {
  const local = glance.classifier?.startsWith("local-zero-shot") ?? false;
  return (
    <section className="card glance" aria-labelledby="glance-title">
      <h2 id="glance-title">At a glance · FY{glance.fiscal_year} 10-K risk factors</h2>
      <div className="glance-stats">
        <div>
          <div className="glance-figure">{glance.factor_count}</div>
          <div className="small muted">risk factors</div>
        </div>
        <div>
          <div className="small muted">Top categories</div>
          {glance.top_categories.length > 0 ? (
            <ul className="glance-list">
              {glance.top_categories.map((c) => (
                <li key={c.category}>
                  {CATEGORY_LABELS[c.category] ?? c.category} <span className="muted">{c.count}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="small muted" style={{ margin: 0 }}>
              Not classified yet.
            </p>
          )}
        </div>
        {glance.from_year && (
          <div>
            <div className="small muted">
              Since the FY{glance.from_year} 10-K
            </div>
            <div>{changeCountsLine(glance.change_counts)}</div>
            <a className="small" href="#what-changed">
              See what changed
            </a>
          </div>
        )}
      </div>
      <h3 style={{ marginTop: 12 }}>Longest disclosures</h3>
      <ol className="glance-longest">
        {glance.longest.map((f) => (
          <li key={f.factor_id}>
            <a href={`#factor-${f.factor_id}`}>{f.heading ?? "(untitled section)"}</a>{" "}
            <span className="small muted">{f.words.toLocaleString("en-US")} words</span>
          </li>
        ))}
      </ol>
      <p className="small muted" style={{ margin: 0 }}>
        Computed from the filings, not written by AI. Ranked by how many words the company spends on each factor
        (ties in filing order): length shows emphasis, not severity. Category counts include every category a factor
        carries{glance.classified_count < glance.factor_count ? ` (${glance.classified_count} of ${glance.factor_count} factors classified)` : ""}
        {local ? "; categories come from the free local classifier." : "."}
      </p>
    </section>
  );
}
