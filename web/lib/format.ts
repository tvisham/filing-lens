// Display formatting. Values arrive as exact decimal strings from the API.

export function usd(value: string | number, digits = 2): string {
  const n = typeof value === "string" ? Number(value) : value;
  const abs = Math.abs(n);
  const sign = n < 0 ? "-" : "";
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(digits)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(digits)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(digits)}M`;
  return `${sign}$${abs.toLocaleString("en-US")}`;
}

export function usdExact(value: string): string {
  const [whole = "0", frac] = value.replace("-", "").split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${value.startsWith("-") ? "-" : ""}$${grouped}${frac ? `.${frac}` : ""}`;
}

/** "2026-11-25" (or a full ISO timestamp) -> "Nov 25, 2026", read in UTC so it never shifts a day. */
export function shortDate(iso: string): string {
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-US", { dateStyle: "medium", timeZone: "UTC" });
}

/** 14_532_182_000 -> "14.53B" (share counts; not money). */
export function compactCount(n: number): string {
  const abs = Math.abs(n);
  if (abs >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  return n.toLocaleString("en-US");
}

/** The market cap's two dates differ: the last close vs the shares figure from the latest filing. */
export function marketCapLabel(p: {
  market_cap_usd?: string | null;
  last_trading_day?: string | null;
  shares_outstanding?: number | null;
  shares_as_of?: string | null;
}): { value: string; basis: string } | null {
  if (!p.market_cap_usd || !p.shares_outstanding) return null;
  const close = p.last_trading_day ? `close on ${shortDate(p.last_trading_day)}` : "last close";
  const shares = `${compactCount(p.shares_outstanding)} shares${p.shares_as_of ? ` reported ${shortDate(p.shares_as_of)}` : ""}`;
  return { value: `≈ ${usd(p.market_cap_usd, 1)} market cap`, basis: `${close} × ${shares}` };
}

/** Eval run cost: "$0.00 (no paid calls)" for free runs, four decimals otherwise. */
export function evalCost(usdValue: number): string {
  return usdValue === 0 ? "$0.00 (no paid calls)" : `$${usdValue.toFixed(4)}`;
}

/** An eval case's details as short "key: value" lines instead of raw JSON. */
export function caseDetailLines(details: Record<string, unknown>, maxChars = 160): Array<[string, string]> {
  const text = (v: unknown): string => {
    if (v === null || v === undefined) return "—";
    if (Array.isArray(v)) return v.map(text).join(", ") || "—";
    if (typeof v === "object") return JSON.stringify(v);
    return String(v);
  };
  return Object.entries(details).map(([k, v]) => {
    const t = text(v).replace(/\s+/g, " ").trim();
    return [k.replaceAll("_", " "), t.length > maxChars ? `${t.slice(0, maxChars - 1)}…` : t];
  });
}

export function quarterLabel(fy: number | null | undefined, fq: number | null | undefined): string {
  return fy && fq ? `FY${String(fy).slice(2)} Q${fq}` : "—";
}

/** EDGAR company filing list (accession prefixes are often a filing agent's CIK). */
export function edgarCompanyUrl(cik: string): string {
  return `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${cik}&type=10-&dateb=&owner=include&count=40`;
}

/** Chunk text arrives wrapped in <filing_text> with tags escaped; show it as plain text. */
export function filingText(wrapped: string): string {
  return wrapped
    .replace(/^<filing_text>/, "")
    .replace(/<\/filing_text>$/, "")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">");
}

export const CATEGORY_LABELS: Record<string, string> = {
  macro: "Macro",
  regulatory: "Regulatory",
  cyber: "Cyber",
  supply_chain: "Supply chain",
  competition: "Competition",
  litigation: "Litigation",
  ai_technology: "AI / technology",
  liquidity: "Liquidity",
  esg_climate: "ESG / climate",
  other: "Other",
};
