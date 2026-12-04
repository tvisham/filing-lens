// Which columns and sorts the risk table shows. Pure, so `npm test` can check it without React.
// The free local classifier leaves severity empty; a column of dashes looks broken, so the
// Severity column and its sort only appear when at least one row has a score.

export const SEVERITY_NOTE =
  "Severity is scored only by the Claude classifier; this demo uses the free local classifier.";

export type RiskSort = "filing" | "severity";

export interface RiskTableLayout {
  showSeverity: boolean;
  columns: string[];
  sorts: RiskSort[];
  note: string | null;
}

export function hasSeverity(factors: ReadonlyArray<{ severity?: number | null }>): boolean {
  return factors.some((f) => f.severity !== null && f.severity !== undefined);
}

export function riskTableLayout(factors: ReadonlyArray<{ severity?: number | null }>): RiskTableLayout {
  const showSeverity = hasSeverity(factors);
  return {
    showSeverity,
    columns: ["Risk factor", "Categories", ...(showSeverity ? ["Severity"] : []), "Summary", "Cites"],
    sorts: showSeverity ? ["filing", "severity"] : ["filing"],
    note: showSeverity ? null : SEVERITY_NOTE,
  };
}
