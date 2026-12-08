import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { parseBoard } from "../src/data/boards.ts";
import { BoardShapeError, FIELDS, mismatch, only, onlyAll, type Tag } from "../src/data/fields.ts";
import { BOARD_NAMES } from "../src/data/source-core.ts";

// The runtime check at the data boundary (change: checked-board-boundary).

const FIXTURES = join(import.meta.dirname, "../src/data/fixtures");
const load = (path: string) => JSON.parse(readFileSync(path, "utf8"));
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v));

const fixture = Object.fromEntries(BOARD_NAMES.map((n) => [n, load(join(FIXTURES, `${n}.json`)).data]));

test("every committed fixture passes the check", () => {
  for (const name of BOARD_NAMES) assert.doesNotThrow(() => parseBoard[name](fixture[name]), name);
  assert.ok(parseBoard.mining(fixture.mining).length > 0);
  assert.ok(parseBoard.fleet(fixture.fleet).rows.length > 0);
});

test("a checked board holds the same values as the stored one", () => {
  const rows = parseBoard.mining(fixture.mining);
  assert.deepEqual(rows, fixture.mining);
  const net = parseBoard.network(fixture.network);
  assert.deepEqual(net.vitals, fixture.network.vitals);
  assert.equal(net.emissionSince, fixture.network.emissionSince);
});

test("each tag admits its own type and nothing else", () => {
  const cases: [Tag, unknown[], unknown[]][] = [
    ["number", [0, -1.5], ["1", null, undefined, NaN, Infinity, true, []]],
    ["number?", [0, null, undefined], ["1", NaN, false, {}]],
    ["boolean", [true, false], [0, "true", null]],
    ["boolean?", [true, false, null, undefined], [0, "true", {}]],
    ["string", ["", "a"], [1, null, ["a"]]],
    ["string?", ["a", null, undefined], [1, {}, false]],
    ["iso", ["2026-12-07T00:00:00Z", "2026-12-07"], ["yesterday", "", 1765000000, null]],
    ["iso?", ["2026-12-07T00:00:00+00:00", null], ["nope", 5]],
    ["numbers?", [[], [1, 2], null], [[1, "2"], [null], "1,2", 3]],
    [{ oneOf: ["a", "b"], nullable: false }, ["a", "b"], ["c", null, 1]],
    [{ oneOf: ["a", "b"], nullable: true }, ["a", null, undefined], ["c", 1]],
  ];
  for (const [tag, good, bad] of cases) {
    for (const v of good) assert.equal(mismatch(tag, v), null, `${JSON.stringify(tag)} admits ${JSON.stringify(v)}`);
    for (const v of bad) assert.ok(mismatch(tag, v), `${JSON.stringify(tag)} refuses ${JSON.stringify(v)}`);
  }
});

test("a record is refused with the path of the bad field", () => {
  const good = { netuid: 4, daily: [1, 2] };
  assert.deepEqual(only(FIELDS.activity, good, "fleet.activity[0]"), good);
  assert.throws(() => only(FIELDS.activity, { netuid: 4, daily: "1,2" }, "fleet.activity[0]"), {
    name: "BoardShapeError",
    message: "fleet.activity[0].daily is not a list of numbers",
  });
  assert.throws(() => only(FIELDS.activity, { daily: null }, "a"), /a\.netuid is missing/);
  for (const notRecord of [null, 5, "x", [good]]) {
    assert.throws(() => only(FIELDS.activity, notRecord, "a"), /a is not a record/);
  }
  assert.throws(() => onlyAll(FIELDS.activity, { 0: good }, "fleet.activity"), /fleet\.activity is not a list/);
  assert.throws(() => onlyAll(FIELDS.activity, [good, null], "fleet.activity"), /fleet\.activity\[1\] is not a record/);
  assert.ok(new BoardShapeError("a", "b") instanceof Error);
});

/** Set the value at `path` inside parsed JSON. */
function plant(data: unknown, path: (string | number)[], value: unknown): void {
  let at = data as Record<string | number, unknown>;
  for (const key of path.slice(0, -1)) at = at[key] as Record<string | number, unknown>;
  at[path[path.length - 1]!] = value;
}

test("one wrong value refuses the whole board", () => {
  const planted: [(typeof BOARD_NAMES)[number], (string | number)[], unknown, RegExp][] = [
    ["mining", [0, "minerBurnPct"], "12.5", /mining\[0\]\.minerBurnPct is not a number/],
    ["mining", [1, "verdict"], "maybe", /mining\[1\]\.verdict is not one of/],
    ["fleet", ["rows", 0, "tier"], "loud", /fleet\.rows\[0\]\.tier is not one of head, mid, quiet/],
    ["fleet", ["rows", 2, "score"], null, /fleet\.rows\[2\]\.score is missing/],
    ["fleet", ["counts", "cold"], undefined, /fleet\.counts\.cold is missing/],
    ["fleet", ["activity", 0, "daily"], [1, null], /fleet\.activity\[0\]\.daily is not a list of numbers/],
    ["fleet", ["signals"], "none", /fleet\.signals is not a list/],
    ["network", ["gate", "active"], "yes", /network\.gate\.active is not true or false/],
    ["network", ["emissionSince"], 20261101, /network\.emissionSince is not a time/],
    ["network", ["vitals", 0, "taoUsd"], "310", /network\.vitals\[0\]\.taoUsd is not a number/],
    ["upgrades", ["events", 0, "observedAt"], "soon", /upgrades\.events\[0\]\.observedAt is not a time/],
    ["upgrades", ["releases", 0, "files"], "12", /upgrades\.releases\[0\]\.files is not a number/],
    ["upgrades", ["job"], [], /upgrades\.job is not a record/],
    ["screener", ["rows", 0, "poolTao"], "1200", /screener\.rows\[0\]\.poolTao is not a number/],
    ["screener", ["rows", 0, "flow7dReason"], "provider-down", /screener\.rows\[0\]\.flow7dReason is not one of conflicting, input-missing/],
    ["screener", ["rows", 1, "status"], "stale", /screener\.rows\[1\]\.status is not one of ok, conflicting, chain-only/],
    ["screener", ["rows", 1, "flagGamma"], 1, /screener\.rows\[1\]\.flagGamma is not true or false/],
    ["screener", ["network", "blockNumber"], null, /screener\.network\.blockNumber is missing/],
    ["screener", ["changes"], [{ netuid: 1, kind: "upgraded" }], /screener\.changes\[0\]\.kind is not one of/],
  ];
  for (const [name, path, value, message] of planted) {
    const data = clone(fixture[name]);
    plant(data, path, value);
    assert.throws(() => parseBoard[name](data), message, `${name}: ${message}`);
  }
});

test("a missing list is empty and a missing optional record is null", () => {
  assert.deepEqual(parseBoard.network({}), { vitals: [], gate: null, crossings: [], emission: [], emissionSince: null, params: [] });
  assert.deepEqual(parseBoard.upgrades({ job: null }), { events: [], releases: [], job: null });
  const counts = { diverging: 0, emission: 0, cold: 0, quiet: 0, invisible: 0 };
  assert.deepEqual(parseBoard.fleet({ counts }), { rows: [], counts, signals: [], activity: [] });
});

test("a screener board with no comparison pass keeps a null change list", () => {
  const network = { blockNumber: 1, subnetCount: 0, conflictingCount: 0, chainOnlyCount: 0 };
  assert.equal(parseBoard.screener({ network, changes: null }).changes, null);
  assert.equal(parseBoard.screener({ network }).changes, null);
  assert.deepEqual(parseBoard.screener({ network, changes: [] }).changes, []);
  assert.deepEqual(parseBoard.screener({ network }).rows, []);
});

test("the fleet tiers and the mining verdicts in the specs are the ones the boards use", () => {
  const tiers = new Set(parseBoard.fleet(fixture.fleet).rows.map((r) => r.tier));
  for (const t of tiers) assert.ok((FIELDS.fleet.tier.oneOf as readonly string[]).includes(t), t);
  assert.deepEqual([...FIELDS.fleet.tier.oneOf].sort(), ["head", "mid", "quiet"]);
  assert.deepEqual([...FIELDS.mining.verdict.oneOf].sort(), ["closed", "needs-gpu", "possible", "stub", "unknown"]);
});
