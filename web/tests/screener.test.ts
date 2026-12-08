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
  FLAGS,
  GROUPS,
  SCREENER_STALE_HOURS,
  cellText,
  changeText,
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

test("the table has the 15 columns of the design, in order", () => {
  assert.deepEqual(COLUMNS.map((c) => c.id), [
    "subnet", "poolTao", "alphaPrice", "change7dPct", "change30dPct", "drawdownPct", "buy100Pct", "sell100Pct",
    "flow7dPct", "sellSupplyPct", "chainBuysPct", "gateRatio", "liquidationRatio", "lockedPct", "flags",
  ]);
  assert.equal(new Set(COLUMNS.map((c) => c.label)).size, 15);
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
  assert.equal(changeText(entry({ kind: "miner-burn-high", state: "set" })), "Miner burn above 50%");
  assert.equal(changeText(entry({ kind: "miner-burn-high", state: "cleared" })), "No longer: miner burn above 50%");
  assert.equal(changeText(entry({ kind: "emission-off", state: "cleared" })), "No longer: TAO injection off");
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
