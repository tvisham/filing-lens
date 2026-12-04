// Display helpers for year-over-year risk-factor changes (pure; tested with node --test).

type Op = "same" | "removed" | "added";
export type WordSpan = { op: Op; text: string };
export type Segment = { op: Op; text: string; edited?: boolean; words?: WordSpan[] | null };
export type ChangeKind = "identical" | "figures_only" | "edits_only" | "substantive";

export const CHANGE_KIND_LABELS: Record<ChangeKind, string> = {
  identical: "same sentences",
  figures_only: "dates / figures only",
  edits_only: "edits only",
  substantive: "substantive",
};

export const CHANGE_KIND_HELP: Record<ChangeKind, string> = {
  identical: "The sentences are the same; only spacing or the heading differs.",
  figures_only: "Only numbers or dates differ (for example a new year-end date or amount).",
  edits_only: "Every change edits a sentence that was already there; no sentence was added or removed outright.",
  substantive: "At least one sentence was added or removed outright.",
};

export type DiffBlock = { kind: "shown"; segments: Segment[] } | { kind: "hidden"; segments: Segment[] };

/** Unchanged sentences more than `context` sentences away from a change are folded into
 * "hidden" blocks, so a long factor with one new sentence stays short. */
export function collapseSegments(segments: Segment[], context = 1): DiffBlock[] {
  const changed = segments.map((s) => s.op !== "same");
  const keep = segments.map((_, i) => {
    for (let j = Math.max(0, i - context); j <= Math.min(segments.length - 1, i + context); j++) {
      if (changed[j]) return true;
    }
    return false;
  });
  const blocks: DiffBlock[] = [];
  segments.forEach((s, i) => {
    const kind = keep[i] ? "shown" : "hidden";
    const last = blocks.at(-1);
    if (last && last.kind === kind) last.segments.push(s);
    else blocks.push({ kind, segments: [s] });
  });
  return blocks;
}

const CHANGE_ORDER = ["new", "removed", "changed", "unchanged"];

/** "2 new · 1 removed · 13 changed · 20 unchanged", in that order, skipping absent keys. */
export function changeCountsLine(counts: Record<string, number>): string {
  return CHANGE_ORDER.filter((k) => k in counts)
    .map((k) => `${counts[k]} ${k}`)
    .join(" · ");
}

type Counts = { sentences_added?: number | null; sentences_removed?: number | null; sentences_edited?: number | null };

/** "3 edited · 2 added · 1 removed sentences", skipping zeros. */
export function sentenceDelta(c: Counts): string {
  const counts: [number | null | undefined, string][] = [
    [c.sentences_edited, "edited"],
    [c.sentences_added, "added"],
    [c.sentences_removed, "removed"],
  ];
  const parts = counts.filter(([n]) => (n ?? 0) > 0).map(([n, label]) => `${n} ${label}`);
  if (parts.length === 0) return "no sentence changes";
  const total = (c.sentences_edited ?? 0) + (c.sentences_added ?? 0) + (c.sentences_removed ?? 0);
  return `${parts.join(" · ")} sentence${total === 1 ? "" : "s"}`;
}

const KIND_ORDER: ChangeKind[] = ["substantive", "edits_only", "figures_only", "identical"];

/** Substantive changes first, then edits only, figures only and identical; stable otherwise. */
export function byChangeKind<T extends { change_kind?: ChangeKind | null }>(items: T[]): T[] {
  const rank = (k: ChangeKind | null | undefined) => (k ? KIND_ORDER.indexOf(k) : KIND_ORDER.length);
  return [...items].sort((a, b) => rank(a.change_kind) - rank(b.change_kind));
}

/** What to draw for one segment: an edit is drawn once, from its new half, word by word. */
export function segmentView(s: Segment): "skip" | "words" | Op {
  if (s.edited && s.op === "removed") return "skip";
  if (s.edited && s.op === "added" && s.words) return "words";
  return s.op;
}
