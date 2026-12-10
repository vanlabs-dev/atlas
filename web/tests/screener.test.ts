// The screener page's words and figures (change: subnet-screener).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { parseBoard } from "../src/data/boards.ts";
import { FIELDS } from "../src/data/fields.ts";
import type { ScreenerChange, ScreenerReason, ScreenerRow } from "../src/data/types.ts";
import {
  COLUMNS,
  FIGURES,
  FILTERS,
  FIRST_TABLE,
  FLAGS,
  GROUPS,
  NO_SCREEN,
  POOL_FLOOR_TAO,
  SCREENER_STALE_HOURS,
  VIEWS,
  cellText,
  changeText,
  groupChanges,
  inView,
  listedChanges,
  mark,
  matches,
  pickColumn,
  pickView,
  poolScale,
  screenRows,
  toggleFilter,
  subnetName,
  figureText,
  flagCount,
  ordinal,
  percentile,
  price,
  reasonText,
  rowPercentile,
} from "../src/lib/screener.ts";

const board = parseBoard.screener(JSON.parse(readFileSync(join(import.meta.dirname, "../src/data/fixtures/screener.json"), "utf8")).data);
const base = board.rows[0]!;
const row = (over: Partial<ScreenerRow>): ScreenerRow => ({ ...base, ...over });
const REASONS = FIELDS.screenerRow.alphaPriceReason.oneOf as readonly ScreenerReason[];
const entry = (over: Partial<ScreenerChange>): ScreenerChange => ({
  netuid: 7, name: "Seven", kind: "registered", state: null, fromValue: null, toValue: null, at: null, previousName: null, ...over,
});

test("the table holds 17 columns, and each view shows the subnet and six of them", () => {
  assert.deepEqual(COLUMNS.map((c) => c.id), [
    "subnet", "poolTao", "alphaPrice", "change7dPct", "change30dPct", "drawdownPct", "buy100Pct", "sell100Pct",
    "flow7dPct", "sellSupplyPct", "chainBuysPct", "gateRatio", "ownerSharePct", "minerBurnPct", "lockedPct", "liquidationRatio", "flags",
  ]);
  assert.equal(new Set(COLUMNS.map((c) => c.label)).size, 17);
  assert.deepEqual(VIEWS.map((v) => v.id), ["market", "trading", "risk"]);
  for (const v of VIEWS) {
    assert.equal(v.columns.length, 6, v.id);
    assert.equal(COLUMNS.filter((c) => inView(v.id, c.id)).length, 7, v.id);
    // A view's columns stand in the table's order, so hiding the rest moves none.
    const at = v.columns.map((c) => COLUMNS.findIndex((x) => x.id === c));
    assert.deepEqual(at, [...at].sort((x, y) => x - y), v.id);
  }
  // Every figure column is in a view.
  const shown = new Set(VIEWS.flatMap((v) => v.columns));
  assert.deepEqual(COLUMNS.slice(1).filter((c) => !shown.has(c.id)), []);
});

test("the view and the sort move together", () => {
  assert.deepEqual(FIRST_TABLE, { view: "market", sort: { column: "poolTao", dir: "desc" } });
  // A view that shows the sorted column keeps the sort.
  assert.deepEqual(pickView(FIRST_TABLE, "trading"), { view: "trading", sort: FIRST_TABLE.sort });
  // A view that does not: its first column leads, largest first.
  assert.deepEqual(pickView(FIRST_TABLE, "risk"), { view: "risk", sort: { column: "gateRatio", dir: "desc" } });
  assert.deepEqual(pickView({ view: "risk", sort: { column: "subnet", dir: "asc" } }, "market").sort, { column: "subnet", dir: "asc" });
  // A header press sorts and stays; the same column again reverses.
  const once = pickColumn(FIRST_TABLE, "change7dPct");
  assert.deepEqual(once, { view: "market", sort: { column: "change7dPct", dir: "desc" } });
  assert.equal(pickColumn(once, "change7dPct").sort.dir, "asc");
  // A column of another view (the phone's order control) brings its view.
  assert.equal(pickColumn(FIRST_TABLE, "sell100Pct").view, "trading");
  assert.equal(pickColumn(FIRST_TABLE, "ownerSharePct").view, "risk");
  assert.equal(pickColumn({ view: "risk", sort: FIRST_TABLE.sort }, "lockedPct").view, "risk");
});

test("a search matches a number or a part of a name", () => {
  const r = row({ netuid: 64, name: "Chutes" });
  assert.equal(matches(r, ""), true);
  assert.equal(matches(r, "  "), true);
  assert.equal(matches(r, "chu"), true);
  assert.equal(matches(r, "UTES "), true);
  assert.equal(matches(r, "64"), true);
  assert.equal(matches(r, "6"), true);
  assert.equal(matches(r, "4"), false);
  assert.equal(matches(r, "zeus"), false);
  // A number in a name is found too.
  assert.equal(matches(row({ netuid: 3, name: "Sub 64 labs" }), "64"), true);
  assert.equal(matches(row({ netuid: 9, name: null }), "9"), true);
});

test("the filters state their tests, and an absent figure does not pass", () => {
  assert.deepEqual(FILTERS.map((f) => f.id), ["no-warning", "over-gate", "pool", "up-7d", "no-flags"]);
  const pass = (id: string, over: Partial<ScreenerRow>) => FILTERS.find((f) => f.id === id)!.pass(row(over));
  assert.equal(pass("no-warning", { ownerSharePct: 32.9 }), true);
  assert.equal(pass("no-warning", { ownerSharePct: 33 }), false);
  assert.equal(pass("over-gate", { gateRatio: 1 }), true);
  assert.equal(pass("over-gate", { gateRatio: 0.99 }), false);
  assert.equal(pass("over-gate", { gateRatio: null }), false);
  assert.equal(pass("pool", { poolTao: POOL_FLOOR_TAO }), true);
  assert.equal(pass("pool", { poolTao: POOL_FLOOR_TAO - 1 }), false);
  assert.equal(pass("pool", { poolTao: null }), false);
  assert.equal(pass("up-7d", { change7dPct: 0.1 }), true);
  assert.equal(pass("up-7d", { change7dPct: 0 }), false);
  // The page shows +0.04% as 0.0%: a row whose figure reads zero is not "up".
  assert.equal(pass("up-7d", { change7dPct: 0.04985 }), false);
  assert.equal(pass("up-7d", { change7dPct: 0.05 }), true);
  assert.equal(pass("up-7d", { change7dPct: -0.3 }), false);
  assert.equal(pass("up-7d", { change7dPct: null }), false);
  const clear = Object.fromEntries(FLAGS.map((f) => [f.key, false]));
  assert.equal(pass("no-flags", clear), true);
  assert.equal(pass("no-flags", { ...clear, [FLAGS[0]!.key]: true }), false);
  assert.match(FILTERS[2]!.label, /1,000 TAO or more/);
});

test("the table shows the rows that pass the search, every filter that is on, and the list", () => {
  const rows = [
    row({ netuid: 1, name: "Alpha", gateRatio: 2, change7dPct: 4 }),
    row({ netuid: 2, name: "Beta", gateRatio: 0.5, change7dPct: 4 }),
    row({ netuid: 3, name: "Alphabet", gateRatio: 3, change7dPct: -4 }),
  ];
  const ids = (out: ScreenerRow[]) => out.map((r) => r.netuid);
  assert.deepEqual(ids(screenRows(rows, NO_SCREEN)), [1, 2, 3]);
  assert.deepEqual(ids(screenRows(rows, { ...NO_SCREEN, query: "alpha" })), [1, 3]);
  let s = toggleFilter(NO_SCREEN, "over-gate");
  assert.deepEqual(ids(screenRows(rows, s)), [1, 3]);
  s = toggleFilter(s, "up-7d");
  assert.deepEqual([...s.filters], ["over-gate", "up-7d"]);
  assert.deepEqual(ids(screenRows(rows, s)), [1]);
  // A second press switches a filter off, and the first state is not changed.
  assert.deepEqual([...toggleFilter(s, "over-gate").filters], ["up-7d"]);
  assert.equal(NO_SCREEN.filters.size, 0);
  // A shortlist's test joins the filters; a subnet a link named stays whatever they say.
  assert.deepEqual(ids(screenRows(rows, NO_SCREEN, (r) => r.netuid > 1)), [2, 3]);
  assert.deepEqual(ids(screenRows(rows, s, (r) => r.netuid > 1)), []);
  assert.deepEqual(ids(screenRows(rows, s, null, 2)), [1, 2]);
});

test("a mark is the figure's size on a fixed scale", () => {
  const m = (column: Parameters<typeof mark>[1], over: Partial<ScreenerRow>, max = 10000) => mark(row(over), column, max);
  // No mark for the subnet, the price, the flag count or an absent figure.
  assert.equal(m("subnet", {}), null);
  assert.equal(m("alphaPrice", { alphaPrice: 0.02 }), null);
  assert.equal(m("flags", {}), null);
  assert.equal(m("poolTao", { poolTao: null }), null);
  // The pool on a square root: a quarter of the largest pool is half the length.
  assert.deepEqual(m("poolTao", { poolTao: 2500 }), { kind: "bar", pct: 50 });
  assert.deepEqual(m("poolTao", { poolTao: 10000 }), { kind: "bar", pct: 100 });
  assert.equal(poolScale([row({ poolTao: 40 }), row({ poolTao: 900 }), row({ poolTao: null })]), 900);
  assert.equal(poolScale([]), 1);
  // A change runs from the middle: half the track is the span, and more is cut at the end.
  assert.deepEqual(m("change7dPct", { change7dPct: 10 }), { kind: "change", pct: 25, side: "up" });
  assert.deepEqual(m("change7dPct", { change7dPct: -80 }), { kind: "change", pct: 50, side: "down" });
  assert.deepEqual(m("change7dPct", { change7dPct: 0.04 }), { kind: "change", pct: 0.1, side: "none" });
  assert.deepEqual(m("change30dPct", { change30dPct: -25 }), { kind: "change", pct: 25, side: "down" });
  assert.deepEqual(m("flow7dPct", { flow7dPct: 20 }), { kind: "change", pct: 50, side: "up" });
  // The drop from the high is a length; a share is itself.
  assert.deepEqual(m("drawdownPct", { drawdownPct: -62 }), { kind: "bar", pct: 62 });
  assert.deepEqual(m("lockedPct", { lockedPct: 31 }), { kind: "bar", pct: 31 });
  assert.deepEqual(m("sell100Pct", { sell100Pct: 2.5 }), { kind: "bar", pct: 50 });
  assert.deepEqual(m("buy100Pct", { buy100Pct: 0.1 }), { kind: "bar", pct: 10 });
  assert.deepEqual(m("sell100Pct", { sell100Pct: 40 }), { kind: "bar", pct: 100 });
  // The gate bar is the middle; under it the dot is hollow.
  assert.deepEqual(m("gateRatio", { gateRatio: 1 }), { kind: "gate", at: 50, under: false });
  assert.deepEqual(m("gateRatio", { gateRatio: 10 }), { kind: "gate", at: 86, under: false });
  const under = m("gateRatio", { gateRatio: 0.1 });
  assert.ok(under?.kind === "gate" && under.under && Math.abs(under.at - 14) < 1e-9);
  assert.deepEqual(m("gateRatio", { gateRatio: 0 }), { kind: "gate", at: 0, under: true });
  // Owner share: lines at 18% and 33%, and red from the warning bound.
  assert.deepEqual(m("ownerSharePct", { ownerSharePct: 18 }), { kind: "share", pct: 36, lines: [36, 66], warn: false });
  assert.deepEqual(m("ownerSharePct", { ownerSharePct: 33 }), { kind: "share", pct: 66, lines: [36, 66], warn: true });
  assert.deepEqual(m("ownerSharePct", { ownerSharePct: 80 }), { kind: "share", pct: 100, lines: [36, 66], warn: true });
  assert.deepEqual(m("minerBurnPct", { minerBurnPct: 72 }), { kind: "share", pct: 72, lines: [50], warn: false });
});

test("the change list has one entry per subnet, the warned first", () => {
  const groups = groupChanges([
    entry({ netuid: 9, name: "Nine", kind: "owner-changed" }),
    entry({ netuid: 4, name: "Four", kind: "miner-burn-high", state: "set" }),
    entry({ netuid: 9, name: "Nine", kind: "owner-share-high", state: "set" }),
    entry({ netuid: 9, name: "Nine", kind: "owner-share-rose", fromValue: 18, toValue: 33 }),
    entry({ netuid: 2, name: "Two", kind: "registered" }),
  ]);
  assert.deepEqual(groups.map((g) => g.netuid), [9, 2, 4]);
  assert.deepEqual(groups.map((g) => g.warns), [true, false, false]);
  // The warning entry leads its subnet, and the flag that states the same rise is left out.
  assert.deepEqual(groups[0]!.entries.map((c) => c.kind), ["owner-share-rose", "owner-changed"]);
  assert.deepEqual(groupChanges([]), []);
});

test("every number of a row is a figure of the panel, once, in a named group", () => {
  const numeric = Object.entries(FIELDS.screenerRow).filter(([k, tag]) => tag === "number?" && k !== "lockBlock").map(([k]) => k);
  assert.deepEqual(FIGURES.map((f) => f.key).sort(), numeric.sort());
  const groups = new Set(GROUPS.map((g) => g.id));
  for (const f of FIGURES) {
    assert.ok(groups.has(f.group), f.key);
    assert.ok(f.reason in FIELDS.screenerRow && f.reason.endsWith("Reason"), `${f.key}: ${f.reason}`);
  }
  assert.deepEqual(FLAGS.map((f) => f.key).sort(), Object.keys(FIELDS.screenerRow).filter((k) => k.startsWith("flag")).sort());
});

test("an absent figure is a dash, never a number", () => {
  const blank = row({ poolTao: null, change7dPct: null, gateRatio: null, flagGamma: null });
  assert.equal(figureText(blank, "poolTao"), "-");
  assert.equal(cellText(blank, "change7dPct"), "-");
  assert.equal(cellText(blank, "gateRatio"), "-");
  const conflicting = Object.fromEntries(Object.entries(base).map(([k, v]) => [k, k === "netuid" || k === "name" ? v : null])) as unknown as ScreenerRow;
  for (const c of COLUMNS.slice(1)) assert.equal(cellText({ ...conflicting, status: "conflicting" }, c.id), "-", c.id);
});

test("figures carry their unit and sign", () => {
  const r = row({ poolTao: 188_091, alphaPrice: 0.058021, change7dPct: -1.597, change30dPct: 12, buy100Pct: 0.1035, gateRatio: 1.2, lockedPct: 32.1, sellSupplyTao: 395.9, chainBuysTao: 12.34 });
  assert.equal(figureText(r, "poolTao"), "188,091");
  assert.equal(figureText(r, "alphaPrice"), "0.05802");
  assert.equal(figureText(r, "change7dPct"), "−1.6%");
  // A subnet under the gate bar never reads 1.00: the figure, the dot and the test agree.
  assert.equal(figureText({ ...r, gateRatio: 0.9961 }, "gateRatio"), "0.99");
  assert.equal(figureText({ ...r, gateRatio: 0.994 }, "gateRatio"), "0.99");
  assert.equal(figureText({ ...r, gateRatio: 1 }, "gateRatio"), "1.00");
  assert.equal(figureText({ ...r, gateRatio: 1.004 }, "gateRatio"), "1.00");
  assert.equal(figureText({ ...r, gateRatio: 0.5 }, "gateRatio"), "0.50");
  assert.equal(figureText({ ...r, liquidationRatio: 0.996 }, "liquidationRatio"), "1.00");
  assert.equal(figureText(r, "change30dPct"), "+12.0%");
  assert.equal(figureText(row({ change7dPct: -0.04 }), "change7dPct"), "0.0%");
  assert.equal(figureText(row({ vsMedian7dPct: 0 }), "vsMedian7dPct"), "0.0");
  assert.equal(figureText(r, "buy100Pct"), "0.10%");
  assert.equal(figureText(r, "gateRatio"), "1.20");
  assert.equal(figureText(r, "lockedPct"), "32.1%");
  assert.equal(figureText(r, "sellSupplyTao"), "396 TAO");
  assert.equal(figureText(r, "chainBuysTao"), "12.3 TAO");
  assert.equal(price(0.00012345), "0.0001235");
});

test("each absent reason has its own words", () => {
  const words = REASONS.map((r) => reasonText(r));
  assert.equal(new Set(words).size, REASONS.length);
  for (const w of words) assert.match(w, /^[A-Z].*\.$/);
  assert.equal(reasonText("history-short", 30), "30 days of history do not exist yet.");
  assert.match(reasonText("conflicting"), /Chain and provider disagree/);
  assert.match(reasonText("subnet-new", 7), /registered inside these 7 days/);
  assert.match(reasonText("pool-too-small"), /larger than half the pool/);
});

test("the flag count is absent when no flag was read", () => {
  const none = Object.fromEntries(FLAGS.map((f) => [f.key, null]));
  const clear = Object.fromEntries(FLAGS.map((f) => [f.key, false]));
  assert.equal(flagCount(row(none)), null);
  assert.equal(flagCount(row(clear)), 0);
  assert.equal(flagCount(row({ ...clear, flagGamma: true, flagNew: true })), 2);
  // A chain-only row: the provider flags are absent, the chain flags count.
  assert.equal(flagCount(row({ ...none, flagMinerBurn: true, flagEmissionOff: false })), 1);
  assert.equal(cellText(row(none), "flags"), "-");
  assert.equal(cellText(row(clear), "flags"), "0");
});

test("each change entry reads in words, with no address and no direction cue", () => {
  const kinds = FIELDS.screenerChange.kind.oneOf;
  const texts = kinds.map((kind) => changeText(entry({ kind, state: "set", fromValue: 18, toValue: 30, at: "2026-12-07T20:00:00Z", previousName: "Alpha AI" })));
  assert.equal(new Set(texts).size, kinds.length);
  for (const t of texts) {
    assert.doesNotMatch(t, /\b(buy|sell|bullish|bearish|rating|strong|weak)\b/i, t);
    assert.doesNotMatch(t, /0x[0-9a-f]{8}|5[A-HJ-NP-Za-km-z1-9]{40}/, t);
    assert.ok(!kinds.includes(t as never), `${t} has no wording`);
  }
  // A flag on a figure states the reading of this pass; with no row, or a row that disagrees, only the bound.
  const burn = (state: "set" | "cleared", r?: Parameters<typeof row>[0]) => changeText(entry({ kind: "miner-burn-high", state }), r ? row(r) : undefined);
  assert.equal(burn("set", { minerBurnPct: 72.04, flagMinerBurn: true }), "Miner burn rose above 50%, to 72%");
  assert.equal(burn("cleared", { minerBurnPct: 31.5, flagMinerBurn: false }), "Miner burn fell to 31.5%, from above 50%");
  assert.equal(burn("cleared", { minerBurnPct: 0, flagMinerBurn: false }), "Miner burn fell to 0%, from above 50%");
  assert.equal(burn("set"), "Miner burn rose above 50%");
  assert.equal(burn("cleared"), "Miner burn fell to 50% or under");
  assert.equal(burn("set", { minerBurnPct: 20, flagMinerBurn: false }), "Miner burn rose above 50%");
  assert.equal(burn("cleared", { minerBurnPct: null, flagMinerBurn: false }), "Miner burn fell to 50% or under");
  assert.equal(changeText(entry({ kind: "owner-share-high", state: "set" }), row({ ownerSharePct: 24.5, flagOwnerShare: true })), "Owner share rose above 18%, to 24.5%");
  assert.equal(changeText(entry({ kind: "owner-share-high", state: "cleared" }), row({ ownerSharePct: 18, flagOwnerShare: false })), "Owner share fell to 18%");
  assert.equal(changeText(entry({ kind: "gamma-diverted", state: "set" }), row({ gammaSharePct: 40, flagGamma: true })), "Now diverts 40% of its emission to another subnet");
  assert.equal(changeText(entry({ kind: "gamma-diverted", state: "cleared" }), row({ gammaSharePct: 0, flagGamma: false })), "No longer diverts emission to another subnet");
  assert.equal(changeText(entry({ kind: "emission-off", state: "cleared" })), "TAO injection turned back on");
  assert.equal(changeText(entry({ kind: "emission-off", state: "set" })), "TAO injection turned off");
  for (const kind of kinds) assert.doesNotMatch(changeText(entry({ kind, state: "cleared" })), /^No longer:/, kind);
  // One fact, one entry: the flag entry gives way to the entry that states the figures.
  const twice = [
    entry({ netuid: 96, kind: "owner-share-high", state: "set" }),
    entry({ netuid: 96, kind: "owner-share-rose", fromValue: 18, toValue: 33 }),
    entry({ netuid: 97, kind: "owner-share-high", state: "set" }),
    entry({ netuid: 98, kind: "owner-share-high", state: "cleared" }),
    entry({ netuid: 98, kind: "owner-share-rose", fromValue: 12, toValue: 15 }),
    entry({ netuid: 136, kind: "registered" }),
    entry({ netuid: 136, kind: "new-subnet", state: "set" }),
    entry({ netuid: 130, kind: "miner-burn-high", state: "cleared" }),
  ];
  assert.deepEqual(listedChanges(twice).map((c) => `${c.netuid}:${c.kind}`), ["96:owner-share-rose", "97:owner-share-high", "98:owner-share-high", "98:owner-share-rose", "136:registered", "130:miner-burn-high"]);
  assert.equal(changeText(entry({ kind: "owner-share-rose", fromValue: 18, toValue: 30.25 })), "Owner share rose from 18% to 30.3%");
  assert.equal(changeText(entry({ kind: "renamed", previousName: "Alpha AI" })), "Renamed from Alpha AI");
  assert.equal(changeText(entry({ kind: "renamed" })), "Renamed");
  assert.equal(changeText(entry({ kind: "owner-changed" })), "Owner changed");
  assert.equal(changeText(entry({ kind: "gate-fell-below", at: "2026-12-07T20:00:00Z" })), "Fell below the gate bar on 7 Dec");
});

test("percentile: the share of subnets with a smaller figure", () => {
  const hundred = Array.from({ length: 100 }, (_, i) => i + 1);
  assert.equal(percentile(91, hundred), 90);
  assert.equal(percentile(1, hundred), 0);
  assert.equal(percentile(100, hundred), 99);
  assert.equal(percentile(5, []), 0);
  const rows = [row({ netuid: 1, lockedPct: 10 }), row({ netuid: 2, lockedPct: 30 }), row({ netuid: 3, lockedPct: null }), row({ netuid: 4, lockedPct: 20 })];
  assert.equal(rowPercentile(rows[1]!, "lockedPct", rows), 67);
  assert.equal(rowPercentile(rows[0]!, "lockedPct", rows), 0);
  assert.equal(rowPercentile(rows[2]!, "lockedPct", rows), null);
  assert.deepEqual([1, 2, 3, 4, 11, 12, 13, 21, 22, 90, 101, 111].map(ordinal), ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "90th", "101st", "111th"]);
});

test("the screener is stale after 6 hours", () => {
  assert.equal(SCREENER_STALE_HOURS, 6);
});

test("a subnet with no usable name is labelled", () => {
  for (const name of [null, "", "   ", "\n"]) assert.equal(subnetName(name), "unnamed");
  assert.equal(subnetName(" Chutes "), "Chutes");
});
