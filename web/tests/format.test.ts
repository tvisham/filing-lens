import assert from "node:assert/strict";
import { test } from "node:test";
import { caseDetailLines, compactCount, evalCost, marketCapLabel, shortDate } from "../lib/format.ts";

test("shortDate reads dates in UTC and keeps unparseable input", () => {
  assert.equal(shortDate("2026-11-25"), "Nov 25, 2026");
  assert.equal(shortDate("2026-12-04T23:30:00+00:00"), "Dec 4, 2026");
  assert.equal(shortDate("n/a"), "n/a");
});

test("market cap names both dates: the close and the shares figure", () => {
  const label = marketCapLabel({
    market_cap_usd: "5200000000000",
    last_trading_day: "2026-11-25",
    shares_outstanding: 14_532_182_000,
    shares_as_of: "2026-10-23",
  });
  assert.deepEqual(label, {
    value: "≈ $5.2T market cap",
    basis: "close on Nov 25, 2026 × 14.53B shares reported Oct 23, 2026",
  });
});

test("no market cap without a shares figure (e.g. several share classes)", () => {
  assert.equal(marketCapLabel({ market_cap_usd: null, last_trading_day: "2026-11-25", shares_outstanding: null }), null);
});

test("compactCount and evalCost", () => {
  assert.equal(compactCount(288_434_583), "288.43M");
  assert.equal(evalCost(0), "$0.00 (no paid calls)");
  assert.equal(evalCost(0.01234), "$0.0123");
});

test("eval case details become short key/value lines", () => {
  const lines = caseDetailLines({ allowed: ["litigation", "regulatory"], section_heading: "Legal Risks", none: null }, 20);
  assert.deepEqual(lines, [
    ["allowed", "litigation, regulat…"],
    ["section heading", "Legal Risks"],
    ["none", "—"],
  ]);
});
