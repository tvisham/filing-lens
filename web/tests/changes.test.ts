import assert from "node:assert/strict";
import { test } from "node:test";
import { byChangeKind, changeCountsLine, collapseSegments, type Segment, segmentView, sentenceDelta } from "../lib/changes.ts";

const same = (t: string): Segment => ({ op: "same", text: t });

test("unchanged sentences far from a change are folded; one sentence of context stays", () => {
  const segments: Segment[] = [same("a"), same("b"), same("c"), { op: "added", text: "NEW" }, same("d"), same("e")];
  const blocks = collapseSegments(segments);
  assert.deepEqual(
    blocks.map((b) => [b.kind, b.segments.map((s) => s.text).join("")]),
    [
      ["hidden", "ab"],
      ["shown", "cNEWd"],
      ["hidden", "e"],
    ],
  );
});

test("a replaced sentence keeps removed before added, and no changes means one hidden block", () => {
  const blocks = collapseSegments([{ op: "removed", text: "old" }, { op: "added", text: "new" }]);
  assert.deepEqual(blocks, [{ kind: "shown", segments: [{ op: "removed", text: "old" }, { op: "added", text: "new" }] }]);
  assert.deepEqual(collapseSegments([same("x"), same("y")]), [{ kind: "hidden", segments: [same("x"), same("y")] }]);
  assert.deepEqual(collapseSegments([]), []);
});

test("change counts read in a fixed order; sentence counts skip zeros and nulls", () => {
  assert.equal(changeCountsLine({ unchanged: 20, changed: 13, new: 2, removed: 0 }), "2 new · 0 removed · 13 changed · 20 unchanged");
  assert.equal(changeCountsLine({ changed: 1 }), "1 changed");
  assert.equal(sentenceDelta({ sentences_edited: 3, sentences_added: 2, sentences_removed: 0 }), "3 edited · 2 added sentences");
  assert.equal(sentenceDelta({ sentences_removed: 1, sentences_added: null }), "1 removed sentence");
  assert.equal(sentenceDelta({}), "no sentence changes");
});

test("changed factors list substantive changes first", () => {
  const items = [
    { id: 1, change_kind: "figures_only" as const },
    { id: 2, change_kind: null },
    { id: 3, change_kind: "substantive" as const },
    { id: 4, change_kind: "edits_only" as const },
    { id: 5, change_kind: "substantive" as const },
  ];
  assert.deepEqual(byChangeKind(items).map((x) => x.id), [3, 5, 4, 1, 2]);
});

test("an edit is drawn once, word by word, from its new half", () => {
  const words = [{ op: "same" as const, text: "could" }, { op: "removed" as const, text: "hurt" }, { op: "added" as const, text: "harm" }];
  assert.equal(segmentView({ op: "removed", text: "could hurt", edited: true }), "skip");
  assert.equal(segmentView({ op: "added", text: "could harm", edited: true, words }), "words");
  assert.equal(segmentView({ op: "added", text: "New sentence." }), "added");
  assert.equal(segmentView({ op: "same", text: "Kept." }), "same");
});
