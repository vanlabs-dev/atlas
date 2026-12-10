// The screener's shortlists and "what stands out" (change: subnet-screener, design D8).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { parseBoard } from "../src/data/boards.ts";
import type { ScreenerRow } from "../src/data/types.ts";
import type { ScreenerChange } from "../src/data/types.ts";
import { FLAGS, OWNER_SHARE_WARN_PCT, changeWarns, flagWords, ownerWarning, warnedSubnets } from "../src/lib/screener.ts";
import {
  SHORTLISTS,
  SHORTLIST_FIRST,
  SHORTLIST_POOL_TAO,
  STANDOUT_MIN_SUBNETS,
  STANDOUT_RANKS,
  entryId,
  entryShare,
  inShortlist,
  shortlist,
  shortlistRows,
  standouts,
  toggleEntry,
} from "../src/lib/shortlists.ts";

const board = parseBoard.screener(JSON.parse(readFileSync(join(import.meta.dirname, "../src/data/fixtures/screener.json"), "utf8")).data);
const base = board.rows[0]!;
const clear = Object.fromEntries(FLAGS.map((f) => [f.key, false]));
const row = (over: Partial<ScreenerRow>): ScreenerRow => ({ ...base, ...clear, status: "ok", ...over });
const list = (id: string) => SHORTLISTS.find((l) => l.id === id)!;
/** 40 subnets whose figure rises with the netuid. */
const ladder = (key: keyof ScreenerRow, step = 1) => Array.from({ length: 40 }, (_, i) => row({ netuid: i + 1, [key]: (i + 1) * step }));

test("each shortlist states its test and reads figures of the board only", () => {
  assert.deepEqual(SHORTLISTS.map((l) => l.id), ["beating", "turning", "gate", "locked"]);
  assert.equal(new Set(SHORTLISTS.map((l) => l.title)).size, SHORTLISTS.length);
  for (const l of SHORTLISTS) {
    assert.match(l.test, /^[A-Z0-9].*\.$/, l.id);
    assert.ok(l.by in base && l.lead in base, l.id);
    // A list is a test, never a verdict.
    assert.doesNotMatch(`${l.title} ${l.test}`, /\b(buy|sell signal|bullish|bearish|overvalued|undervalued|outperform\w*|beat\w*|rating|score|best|worst|recommend\w*)\b/i, l.id);
  }
  assert.equal(SHORTLIST_FIRST, 4);
});

test("a shortlist holds the rows that pass, largest first, ties by netuid", () => {
  const rows = [
    row({ netuid: 1, poolTao: 5000, vsMedian7dPct: 12, change7dPct: 10 }),
    row({ netuid: 2, poolTao: 5000, vsMedian7dPct: 40, change7dPct: 38 }),
    row({ netuid: 3, poolTao: 5000, vsMedian7dPct: 9.99, change7dPct: 8 }),
    row({ netuid: 4, poolTao: SHORTLIST_POOL_TAO - 1, vsMedian7dPct: 90, change7dPct: 88 }),
    row({ netuid: 5, poolTao: 5000, vsMedian7dPct: 12, change7dPct: 10 }),
    row({ netuid: 6, poolTao: 5000, vsMedian7dPct: null, change7dPct: null }),
    row({ netuid: 7, poolTao: null, vsMedian7dPct: 50 }),
    row({ netuid: 8, poolTao: 5000, vsMedian7dPct: 50, status: "conflicting" }),
  ];
  assert.deepEqual(shortlistRows(list("beating"), rows).map((r) => r.netuid), [2, 1, 5]);
});

test("each test has its bound", () => {
  const turning = (over: Partial<ScreenerRow>) => list("turning").pass(row({ poolTao: 2000, drawdownPct: -60, change7dPct: 3, ...over }));
  assert.equal(turning({}), true);
  assert.equal(turning({ drawdownPct: -49.9 }), false);
  assert.equal(turning({ change7dPct: 0 }), false);
  assert.equal(turning({ change7dPct: 0.04 }), false, "shown as 0.0%");
  assert.equal(turning({ change7dPct: 0.05 }), true);
  assert.equal(turning({ poolTao: 999 }), false);
  assert.equal(list("turning").rest(row({ drawdownPct: -61.4 })), "in 7 days, 61% below the high");

  const gate = (over: Partial<ScreenerRow>) => list("gate").pass(row({ gateRatio: 1, sell100Pct: 0.99, ...over }));
  assert.equal(gate({}), true);
  assert.equal(gate({ gateRatio: 0.99 }), false);
  assert.equal(gate({ sell100Pct: 1 }), false);
  assert.equal(gate({ sell100Pct: null }), false);
  assert.equal(gate({ gateRatio: null }), false);

  const locked = (over: Partial<ScreenerRow>) => list("locked").pass(row({ poolTao: 1000, lockedPct: 30, ...over }));
  assert.equal(locked({}), true);
  assert.equal(locked({ lockedPct: 29.9 }), false);
  assert.equal(locked({ poolTao: 999 }), false);
});

test("the fixture board fills the lists it can", () => {
  for (const l of SHORTLISTS) {
    const rows = shortlistRows(l, board.rows);
    for (const r of rows) assert.ok(l.pass(r) && r[l.lead] !== null, `${l.id} ${r.netuid}`);
    for (let i = 1; i < rows.length; i++) assert.ok(rows[i - 1]![l.by]! >= rows[i]![l.by]!, l.id);
  }
});

test("a figure stands out among the 10 highest or lowest, with its place in words", () => {
  const rows = ladder("change7dPct");
  const first = standouts(rows[39]!, rows).find((s) => s.id === "change7dPct")!;
  assert.deepEqual([first.label, first.value, first.rank, first.polar], ["Price change, 7 days", "+40.0%", "highest of 40", 40]);
  assert.equal(standouts(rows[38]!, rows).find((s) => s.id === "change7dPct")!.rank, "2nd highest of 40");
  assert.equal(standouts(rows[30]!, rows).find((s) => s.id === "change7dPct")!.rank, `${STANDOUT_RANKS}th highest of 40`);
  assert.equal(standouts(rows[29]!, rows).some((s) => s.id === "change7dPct"), false);
  assert.equal(standouts(rows[0]!, rows).find((s) => s.id === "change7dPct")!.rank, "lowest of 40");
  assert.equal(standouts(rows[9]!, rows).find((s) => s.id === "change7dPct")!.rank, "10th lowest of 40");
  assert.equal(standouts(rows[10]!, rows).some((s) => s.id === "change7dPct"), false);
});

test("the drop from the high reads as a distance, and a figure without a low end has none", () => {
  const drops = ladder("drawdownPct", -2);
  assert.equal(standouts(drops[0]!, drops).find((s) => s.id === "drawdownPct")!.rank, "nearest to the high of 40");
  assert.equal(standouts(drops[39]!, drops).find((s) => s.id === "drawdownPct")!.rank, "furthest below the high of 40");
  const locks = ladder("lockedPct");
  assert.equal(standouts(locks[39]!, locks).find((s) => s.id === "lockedPct")!.rank, "largest of 40");
  assert.equal(standouts(locks[0]!, locks).some((s) => s.id === "lockedPct"), false);
});

test("zero is not a rank, a tie shares its place, and a thin figure is left out", () => {
  // 35 subnets lock nothing: none of them is "among the largest".
  const zeros = Array.from({ length: 40 }, (_, i) => row({ netuid: i + 1, lockedPct: i < 5 ? 10 : 0 }));
  assert.equal(standouts(zeros[20]!, zeros).some((s) => s.id === "lockedPct"), false);
  assert.equal(standouts(zeros[0]!, zeros).find((s) => s.id === "lockedPct")!.rank, "largest of 40");
  // Every subnet of the ladder has the same pool: no one of 40 is the largest.
  assert.equal(standouts(zeros[0]!, zeros).some((s) => s.id === "poolTao"), false);
  const thin = Array.from({ length: 40 }, (_, i) => row({ netuid: i + 1, gateRatio: i < STANDOUT_MIN_SUBNETS - 1 ? i + 1 : null }));
  assert.equal(standouts(thin[STANDOUT_MIN_SUBNETS - 2]!, thin).some((s) => s.id === "gateRatio"), false);
});

test("set flags stand out; an absent figure and a conflicting row do not", () => {
  const rows = ladder("change7dPct");
  const flagged = row({ netuid: 99, change7dPct: null, flagGamma: true, flagNew: true });
  const out = standouts(flagged, [...rows, flagged]);
  assert.deepEqual(out.filter((s) => s.rank === "flag").map((s) => s.id), ["flagGamma", "flagNew"]);
  assert.equal(out.some((s) => s.id === "change7dPct"), false);
  assert.deepEqual(standouts(row({ netuid: 98, status: "conflicting", flagGamma: true }), rows), []);
  for (const s of standouts(board.rows[0]!, board.rows)) assert.doesNotMatch(`${s.label} ${s.rank}`, /\b(good|bad|bullish|bearish|rating|score)\b/i);
});

test("one entry is open at a time", () => {
  const a = entryId("beating", 64);
  assert.equal(a, "beating:64");
  assert.equal(toggleEntry(null, a), a);
  assert.equal(toggleEntry(a, a), null);
  assert.equal(toggleEntry(a, entryId("locked", 64)), "locked:64");
});

test("the set flags read in words under a name", () => {
  assert.equal(flagWords(row({})), "no flags");
  assert.equal(flagWords(row({ flagGamma: true, flagNew: true })), "emission diverted, new");
  assert.equal(flagWords(row(Object.fromEntries(FLAGS.map((f) => [f.key, null])))), null);
  assert.equal(new Set(FLAGS.map((f) => f.short)).size, FLAGS.length);
});

test("an owner share of 33%, the chain's limit, is the page's one warning", () => {
  assert.equal(OWNER_SHARE_WARN_PCT, 33);
  assert.equal(ownerWarning(row({ ownerSharePct: 33 })), "owner takes 33% of emission");
  assert.equal(ownerWarning(row({ ownerSharePct: 40.25 })), "owner takes 40.3% of emission");
  assert.equal(ownerWarning(row({ ownerSharePct: 33 }), true), "owner takes 33%");
  for (const v of [32.99, 30.14, 18, 0, null]) assert.equal(ownerWarning(row({ ownerSharePct: v })), null, String(v));
  // The warning states the share, so the flag's own words step aside.
  assert.equal(flagWords(row({ ownerSharePct: 33, flagOwnerShare: true, flagNew: true })), "new");
  assert.equal(flagWords(row({ ownerSharePct: 33, flagOwnerShare: true })), "no flags");
  assert.equal(flagWords(row({ ownerSharePct: 26, flagOwnerShare: true })), "owner share 26%");
  assert.equal(flagWords(row({ ownerSharePct: null, flagOwnerShare: true })), "owner share high");
  assert.equal(flagWords(row({ minerBurnPct: 72.04, flagMinerBurn: true, gammaSharePct: 40, flagGamma: true })), "40% of emission diverted, miner burn 72%");
});

test("a warned subnet is in no shortlist, and a rise to the bound is marked", () => {
  // Each row passes every test; the owner share alone decides.
  const passing = (netuid: number, ownerSharePct: number | null) =>
    row({ netuid, ownerSharePct, poolTao: 5000, vsMedian7dPct: 40, drawdownPct: -60, change7dPct: 12, gateRatio: 2, sell100Pct: 0.2, lockedPct: 55 });
  const rows = [passing(1, 18), passing(2, 33), passing(3, 32.99), passing(4, 100), passing(5, null)];
  for (const list of SHORTLISTS) assert.deepEqual(shortlistRows(list, rows).map((r) => r.netuid).sort(), [1, 3, 5], list.id);
  assert.deepEqual(warnedSubnets(rows), { 2: "owner takes 33% of emission", 4: "owner takes 100% of emission" });
  assert.deepEqual(warnedSubnets([passing(1, 18)]), {});
  const rose = (toValue: number | null): ScreenerChange => ({ netuid: 7, name: "Seven", kind: "owner-share-rose", state: null, fromValue: 18, toValue, at: null, previousName: null });
  assert.equal(changeWarns(rose(33)), true);
  assert.equal(changeWarns(rose(26)), false);
  assert.equal(changeWarns(rose(null)), false);
  assert.equal(changeWarns({ ...rose(33), kind: "owner-changed" }), false);
});

test("an entry's bar is its figure against the list's first", () => {
  const list = SHORTLISTS.find((l) => l.id === "locked")!;
  const passing = [row({ netuid: 1, lockedPct: 80 }), row({ netuid: 2, lockedPct: 40 })];
  assert.equal(entryShare(list, passing[0]!, passing), 100);
  assert.equal(entryShare(list, passing[1]!, passing), 50);
  assert.equal(entryShare(list, row({ lockedPct: null }), passing), 0);
  assert.equal(entryShare(list, passing[0]!, []), 0);
  assert.equal(shortlist("locked"), list);
  assert.equal(shortlist(null), null);
  assert.equal(shortlist("none"), null);
  // The table's list filter is the list's own test: the same rows, whatever their order.
  for (const l of SHORTLISTS) assert.deepEqual(board.rows.filter((r) => inShortlist(l, r)).map((r) => r.netuid).sort(), shortlistRows(l, board.rows).map((r) => r.netuid).sort(), l.id);
});
