// A stand-in for the hosted store, for the browser checks and the worst-case review of
// /screener (README, "Browser checks"). It answers the board request the site makes
// (src/data/source-core.ts) with a screener test board; every other board is absent, so the
// build falls back to its committed fixture. It also holds three subnet logos
// (src/data/logos-core.ts): a PNG, an SVG, and an SVG with script that the site must refuse.
//
//   node scripts/mock-store.mjs &                                   # port 3199
//   SUPABASE_URL=http://127.0.0.1:3199 SUPABASE_PUBLISHABLE_KEY=test npm run build
//   npm run start -- -p 3100
//
// The test board is the committed fixture padded to 160 rows, with the worst cases planted in
// the first rows: a conflicting row, a chain-only row, long and non-Latin names, extreme
// figures, every absent reason, no name, zero flags, nine flags, a share just under the gate
// bar, and one change entry of every kind. Its pass is 7 hours old, so the page shows the stale label. MOCK_STORE_BOARD picks
// another board: `empty` (no subnet, no change) or `one` (one subnet, one change, every count
// at 1). Test tooling only: nothing in src/ reads this file.
import { createHash } from "node:crypto";
import { createServer } from "node:http";
import { crc32, deflateSync } from "node:zlib";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const PORT = Number(process.env.MOCK_STORE_PORT ?? 3199);
const fixture = JSON.parse(readFileSync(join(import.meta.dirname, "../src/data/fixtures/screener.json"), "utf8"));

const CHANGE_KINDS = [
  "owner-share-high", "gamma-diverted", "miner-burn-high", "emission-off", "registration-off", "transfers-off", "null-consensus",
  "new-subnet", "contested", "owner-share-rose", "owner-changed", "registered", "renamed", "gate-rose-above", "gate-fell-below",
];
export const TEST_NAMES = {
  conflicting: "Worst case, conflicting",
  chainOnly: "Worst case, chain only",
  long: "Decentralised Autonomous Infrastructure Compute Collective for Verifiable Inference and Storage",
  nonLatin: "分散型推論ネットワーク τ∑ مرحبا 🚀",
  unbroken: "Supercalifragilisticexpialidocious_no_spaces_at_all_in_this_subnet_name_whatsoever",
};
// Names an owner can set on chain: the page must show each as literal text on one line.
const ODD_NAMES = ["J", "<script>alert(1)</script> &amp; **bold**", "   ", "", "Đặng Thị Ngọc Hân", "🦊 Fox", "نور الهدى عبد الرحمن", "Line one\nLine two", "Twin", "Twin"];

/** The test board, built from the fixture's own rows so it always has the board's current fields. */
export function testBoard(now = Date.now()) {
  const rows = structuredClone(fixture.data.rows).sort((a, b) => a.netuid - b.netuid);
  const template = rows.find((r) => r.status === "ok" && r.lockedPct !== null) ?? rows[0];
  for (let netuid = rows.length + 1; rows.length < 160; netuid++) {
    if (rows.some((r) => r.netuid === netuid)) continue;
    rows.push({ ...structuredClone(template), netuid, name: `Pad ${netuid}`, poolTao: 50 + netuid });
  }
  rows.sort((a, b) => a.netuid - b.netuid);
  const keys = Object.keys(template);
  const figures = keys.filter((k) => !["netuid", "name", "status"].includes(k) && !k.endsWith("Reason"));
  const reasons = keys.filter((k) => k.endsWith("Reason"));
  const flags = keys.filter((k) => k.startsWith("flag"));
  const set = (i, over) => Object.assign(rows[i], over);

  set(0, { name: TEST_NAMES.conflicting, status: "conflicting", ...Object.fromEntries(figures.map((k) => [k, null])), ...Object.fromEntries(reasons.map((k) => [k, "conflicting"])) });
  set(1, {
    name: TEST_NAMES.chainOnly, status: "chain-only",
    ...Object.fromEntries(["sellSupplyTao", "sellSupplyPct", "liquidSharePct", "rootSharePct", "chainBuysTao", "chainBuysPct", "pruneRank", "immune", "lockedPct", "perpetualPct", "unlock30dPct", "lockBlock", "ownerSharePct", "gammaSharePct", "flow7dPct", "flow30dPct", "flagOwnerShare", "flagGamma", "flagContested"].map((k) => [k, null])),
    ...Object.fromEntries(["sellSupplyReason", "chainBuysReason", "deregReason", "lockReason", "flow7dReason", "flow30dReason"].map((k) => [k, "input-missing"])),
  });
  set(2, { name: TEST_NAMES.long });
  set(3, { name: TEST_NAMES.nonLatin });
  set(4, { name: TEST_NAMES.unbroken });
  set(5, {
    name: "Extreme figures", poolTao: 12_345_678, alphaPrice: 1234.5, change7dPct: 12_345.6, change30dPct: -99.94, vsMedian7dPct: 12_347.2, drawdownPct: -99.99,
    buy10Pct: 45.67, sell10Pct: 31.2, buy100Pct: 250.75, sell100Pct: 99.99, buy1000Pct: 1999.5, sell1000Pct: 100,
    flow7dPct: -4321.5, flow7dReason: null, flow30dPct: 98_765.4, flow30dReason: null, sellSupplyTao: 1_234_567, sellSupplyPct: 1234.56,
    chainBuysTao: 987_654, chainBuysPct: 987.65, gateRatio: 123.45, gateReason: null, liquidationRatio: 99.99, lockedPct: 100, perpetualPct: 100,
    unlock30dPct: 99.99, pruneRank: 160, ownerSharePct: 100, minerBurnPct: 100, gammaSharePct: 100,
  });
  // One figure group per reason, so every reason's words are on one panel.
  set(6, {
    name: "Every reason", alphaPrice: 1.234e-7, change7dPct: null, change7dSource: null, change7dReason: "subnet-new", vsMedian7dPct: null,
    change30dPct: null, change30dSource: null, change30dReason: "history-short", drawdownPct: null, drawdownReason: "history-gap",
    buy100Pct: null, sell100Pct: null, slip100Reason: "pool-too-small", buy1000Pct: null, sell1000Pct: null, slip1000Reason: "pool-too-small",
    flow7dPct: null, flow7dReason: "history-gap", flow30dPct: null, flow30dReason: "history-short", gateRatio: null, gateReason: "gate-inactive",
    lockedPct: null, perpetualPct: null, unlock30dPct: null, lockBlock: null, lockReason: "input-missing",
    liquidationRatio: null, liquidationReason: "input-missing", pruneRank: null, immune: null, deregReason: "input-missing",
  });
  set(7, { name: null, ...Object.fromEntries(flags.map((k) => [k, false])) });
  // Just under the gate bar: the figure must read 0.99, never 1.00.
  set(8, { name: "Nine flags", ...Object.fromEntries(flags.map((k) => [k, true])), gateRatio: 0.9961, gateReason: null });
  ODD_NAMES.forEach((name, i) => set(10 + i, { name }));
  set(9, { name: "Zero", poolTao: 0, change7dPct: 0, change30dPct: 0, drawdownPct: 0, sellSupplyPct: 0, chainBuysPct: 0, gateRatio: 0, gateReason: null, liquidationRatio: 0, lockedPct: 0 });

  const generatedAt = new Date(now - 7 * 3_600_000).toISOString();
  const since = new Date(now - 31 * 3_600_000).toISOString();
  const changes = CHANGE_KINDS.map((kind, i) => {
    const row = rows[(i * 3) % 12];
    return {
      netuid: row.netuid, name: row.name, kind,
      state: i < 9 ? (i % 2 ? "cleared" : "set") : null,
      fromValue: kind === "owner-share-rose" ? 18 : null, toValue: kind === "owner-share-rose" ? 99.5 : null,
      at: kind.startsWith("gate-") ? since : null,
      previousName: kind === "renamed" ? TEST_NAMES.unbroken : null,
    };
  });
  changes.push(...[160, 159, 158, 157, 156].map((netuid) => ({ netuid, name: `Pad ${netuid}`, kind: "registered", state: null, fromValue: null, toValue: null, at: null, previousName: null })));
  const network = { ...fixture.data.network, subnetCount: rows.length, conflictingCount: 1, chainOnlyCount: 1, changesSince: since, changesReason: null };
  return { generatedAt, data: { network, rows, changes } };
}

/** A board with no subnet, or with one subnet and one change, from the same fixture. */
export function smallBoard(count, now = Date.now()) {
  const worst = testBoard(now);
  const rows = worst.data.rows.filter((r) => r.netuid === 3).slice(0, count);
  const changes = worst.data.changes.filter((c) => c.kind === "renamed").slice(0, count).map((c) => ({ ...c, netuid: 3, name: rows[0]?.name ?? null }));
  const network = { ...worst.data.network, subnetCount: count, conflictingCount: count, chainOnlyCount: count };
  return { generatedAt: new Date(now).toISOString(), data: { network, rows, changes } };
}

/** A square PNG of one colour, built by hand: the test needs no image file. */
function png(side, [r, g, b]) {
  const chunk = (type, data) => {
    const body = Buffer.concat([Buffer.from(type), data]);
    const out = Buffer.alloc(body.length + 8);
    out.writeUInt32BE(data.length, 0);
    body.copy(out, 4);
    out.writeUInt32BE(crc32(body), body.length + 4);
    return out;
  };
  const head = Buffer.alloc(13);
  head.writeUInt32BE(side, 0);
  head.writeUInt32BE(side, 4);
  head.set([8, 2, 0, 0, 0], 8);
  const line = Buffer.concat([Buffer.from([0]), Buffer.alloc(side * 3, Buffer.from([r, g, b]))]);
  const pixels = deflateSync(Buffer.concat(Array.from({ length: side }, () => line)));
  return Buffer.concat([Buffer.from("\x89PNG\r\n\x1a\n", "latin1"), chunk("IHDR", head), chunk("IDAT", pixels), chunk("IEND", Buffer.alloc(0))]);
}

const logoRow = (netuid, type, bytes) => ({
  netuid, content_type: type, content_hash: createHash("sha256").update(bytes).digest("hex"), body: Buffer.from(bytes).toString("base64"),
});
const SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><circle cx="4" cy="4" r="3"/></svg>';
/** The stored logos: netuid 3 a PNG, netuid 4 an SVG. Netuid 5 is in the store but must never be served. */
export const TEST_LOGOS = [logoRow(3, "image/png", png(64, [225, 60, 40])), logoRow(4, "image/svg+xml", Buffer.from(SVG))];
export const BAD_LOGO = logoRow(5, "image/svg+xml", Buffer.from(SVG.replace("<circle", "<script>document.title='run'</script><circle")));

/** The answer to a request for the logo table, as PostgREST gives it. */
export function logoAnswer(params) {
  const netuid = params.get("netuid");
  if (netuid === null) return TEST_LOGOS.map(({ netuid, content_type, content_hash }) => ({ netuid, content_type, content_hash }));
  return [...TEST_LOGOS, BAD_LOGO].filter((row) => `eq.${row.netuid}` === netuid);
}

if (import.meta.url === `file://${process.argv[1]}`) {
  createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://x");
    const name = url.searchParams.get("name");
    res.setHeader("Content-Type", "application/json");
    if (url.pathname.endsWith("/subnet_logos")) return res.end(JSON.stringify(logoAnswer(url.searchParams)));
    if (name !== "eq.screener") return res.end("[]");
    const which = process.env.MOCK_STORE_BOARD ?? "worst";
    const board = which === "empty" ? smallBoard(0) : which === "one" ? smallBoard(1) : testBoard();
    res.end(JSON.stringify([{ generated_at: board.generatedAt, data: board.data }]));
  }).listen(PORT, "127.0.0.1", () => console.log(`mock store on http://127.0.0.1:${PORT}`));
}
