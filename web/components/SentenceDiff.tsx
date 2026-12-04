"use client";

import { useState } from "react";
import { api, type RiskChangeDetail } from "@/lib/api";
import { collapseSegments, segmentView, sentenceDelta } from "@/lib/changes";

/** Loads one changed pair's sentence diff on demand: removed sentences struck through, added
 * ones highlighted, edited ones shown word by word, long unchanged stretches folded. */
export function SentenceDiff({ ticker, factorId }: { ticker: string; factorId: number }) {
  const [detail, setDetail] = useState<RiskChangeDetail | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    if (open) {
      setOpen(false);
      return;
    }
    setOpen(true);
    if (detail) return;
    setBusy(true);
    setError(null);
    try {
      setDetail(await api.riskChange(ticker, factorId));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="sentence-diff">
      <button className="link small" onClick={() => void toggle()} aria-expanded={open}>
        {open ? "Hide sentence changes" : "Show sentence changes"}
      </button>
      {open && busy && <span className="small muted"> loading…</span>}
      {open && error && <span className="small" style={{ color: "var(--critical)" }}> {error}</span>}
      {open && detail && (
        <div className="diff-body">
          <p className="small muted" style={{ margin: "0 0 6px" }}>
            FY{detail.from_year} → FY{detail.to_year}: {sentenceDelta(detail)}, {detail.sentences_unchanged} unchanged.
            In an edited sentence (~), removed words are struck through and new words highlighted.
          </p>
          {collapseSegments(detail.segments).map((block, i) =>
            block.kind === "hidden" ? (
              <details key={i} className="small">
                <summary>
                  {block.segments.length} unchanged sentence{block.segments.length === 1 ? "" : "s"}
                </summary>
                {block.segments.map((s, j) => (
                  <p key={j} className="diff-same">
                    {s.text}
                  </p>
                ))}
              </details>
            ) : (
              block.segments.map((s, j) => {
                const key = `${i}-${j}`;
                switch (segmentView(s)) {
                  case "skip":
                    return null;
                  case "words":
                    return (
                      <p key={key} className="diff-edited">
                        {s.words?.map((w, k) =>
                          w.op === "removed" ? (
                            <del key={k}>{w.text} </del>
                          ) : w.op === "added" ? (
                            <ins key={k}>{w.text} </ins>
                          ) : (
                            <span key={k}>{w.text} </span>
                          ),
                        )}
                      </p>
                    );
                  case "removed":
                    return (
                      <p key={key} className="diff-removed">
                        <del>{s.text}</del>
                      </p>
                    );
                  case "added":
                    return (
                      <p key={key} className="diff-added">
                        <ins>{s.text}</ins>
                      </p>
                    );
                  default:
                    return (
                      <p key={key} className="diff-same">
                        {s.text}
                      </p>
                    );
                }
              })
            ),
          )}
        </div>
      )}
    </div>
  );
}
