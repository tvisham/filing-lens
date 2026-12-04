import assert from "node:assert/strict";
import { test } from "node:test";
import { hasSeverity, riskTableLayout, SEVERITY_NOTE } from "../lib/risk-columns.ts";

const unscored = [{ severity: null }, { severity: undefined }, {}];
const scored = [{ severity: null }, { severity: 4 }];

test("no severity anywhere: the column and its sort are hidden, with a note", () => {
  const layout = riskTableLayout(unscored);
  assert.equal(layout.showSeverity, false);
  assert.deepEqual(layout.columns, ["Risk factor", "Categories", "Summary", "Cites"]);
  assert.deepEqual(layout.sorts, ["filing"]);
  assert.equal(layout.note, SEVERITY_NOTE);
  assert.match(SEVERITY_NOTE, /only by the Claude classifier/);
});

test("one scored row is enough: the column, the sort and no note", () => {
  const layout = riskTableLayout(scored);
  assert.equal(layout.showSeverity, true);
  assert.deepEqual(layout.columns, ["Risk factor", "Categories", "Severity", "Summary", "Cites"]);
  assert.deepEqual(layout.sorts, ["filing", "severity"]);
  assert.equal(layout.note, null);
});

test("severity 0 counts as a score; an empty table has none", () => {
  assert.equal(hasSeverity([{ severity: 0 }]), true);
  assert.equal(hasSeverity([]), false);
});
