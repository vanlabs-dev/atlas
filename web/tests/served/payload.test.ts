// Runs against the real build output (`npm run test:build`): every file a
// visitor can receive, HTML, RSC payloads and client chunks, must be free
// of the fields the site dropped (change: subnt-site-honesty).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const NEXT = join(import.meta.dirname, "../../.next");
const BANNED = /cueKind|cue_kind|netTaoMonth|net_tao_month|gateState|gate_state|"confidence"|paybackDays|requiredBand|rent_tao|ranks ahead of|grossTaoMonth|gross_tao_month|priceTao|TAO\/mo/;

function walk(dir: string, out: string[] = []): string[] {
  if (!existsSync(dir)) return out;
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) walk(p, out);
    else if (/\.(html|rsc|txt|js|json|meta|body)$/.test(name) || !name.includes(".")) out.push(p);
  }
  return out;
}

test("build output exists", () => {
  assert.ok(existsSync(join(NEXT, "BUILD_ID")), "run next build first");
});

test("served files carry no dropped field", () => {
  const served = [...walk(join(NEXT, "server/app")), ...walk(join(NEXT, "static"))].filter(
    (p) => !p.endsWith(".nft.json") && !/server\/app\/.*\.js$/.test(p),
  );
  assert.ok(served.some((p) => p.endsWith(".html")), "no prerendered HTML found");
  const hits = served.filter((p) => BANNED.test(readFileSync(p, "utf8"))).map((p) => p.slice(NEXT.length));
  assert.deepEqual(hits, []);
});

/** The JSON list that follows `"key":` in a payload, parsed. */
function listAfter(text: string, key: string): Record<string, unknown>[] {
  const start = text.indexOf(`"${key}":[`);
  assert.ok(start >= 0, `no ${key} list in the payload`);
  const from = start + key.length + 3;
  let depth = 0;
  let inString = false;
  for (let i = from; i < text.length; i++) {
    const ch = text[i];
    if (inString) {
      if (ch === "\\") i++;
      else if (ch === '"') inString = false;
    } else if (ch === '"') inString = true;
    else if (ch === "[" || ch === "{") depth++;
    else if (ch === "]" || ch === "}") {
      depth--;
      if (depth === 0) return JSON.parse(text.slice(from, i + 1));
    }
  }
  throw new Error(`unterminated ${key} list`);
}

test("the screener payload holds the typed fields and no other", async () => {
  const { FIELDS } = await import("../../src/data/fields.ts");
  const rsc = readFileSync(join(NEXT, "server/app/screener.rsc"), "utf8");
  const rows = listAfter(rsc, "rows");
  assert.ok(rows.length > 100, `${rows.length} rows`);
  const allowed = Object.keys(FIELDS.screenerRow).sort();
  for (const row of rows) assert.deepEqual(Object.keys(row).sort(), allowed, `SN${row.netuid}`);
  // No raw store name, no address.
  assert.doesNotMatch(rsc, /_rao|registered_at_block|"owner"|"conflict"|king_is_owner|previous_name/);
  assert.doesNotMatch(rsc, /0x[0-9a-f]{40,}|\b5[A-HJ-NP-Za-km-z1-9]{47}\b/);
});

test("with no store every named subnet has a letter tile, and no page holds an image of another host", () => {
  for (const name of ["index.html", "screener.html", "mining.html", "fleet.html", "network.html"]) {
    const page = readFileSync(join(NEXT, "server/app", name), "utf8");
    const tiles = page.match(/<b class="sn-logo"[^>]*>/g) ?? [];
    assert.ok(tiles.length > 0, `${name}: no logo tile`);
    for (const tile of tiles) {
      assert.match(tile, /data-logo="none"/, `${name}: ${tile}`);
      assert.match(tile, /aria-hidden="true"/, `${name}: ${tile}`);
    }
    for (const [, src] of page.matchAll(/<img[^>]*\ssrc="([^"]*)"/g)) assert.match(src, /^\/(?!\/)/, `${name}: ${src}`);
    assert.ok(!/srcset="[^"]*https?:/i.test(page), `${name}: an image set of another host`);
  }
});

test("the screener page states its pass, its estimates and no rating of a subnet", () => {
  const html = readFileSync(join(NEXT, "server/app/screener.html"), "utf8");
  const text = html.replace(/<script[\s\S]*?<\/script>/g, " ").replace(/<[^>]+>/g, " ");
  // 17 columns in the markup; the served view is Market, with the other ten marked off.
  assert.equal((html.match(/role="columnheader"/g) ?? []).length, 17);
  assert.equal((html.match(/<th [^>]*data-off=""/g) ?? []).length, 10);
  assert.match(html, /<table [^>]*data-view="market"/);
  // The tools: a search, five tests with their counts, three views; the marks say nothing to a screen reader.
  assert.equal((html.match(/data-filter="[\w-]+"/g) ?? []).length, 5);
  assert.deepEqual([...html.matchAll(/<button [^>]*data-view="(\w+)"/g)].map((m) => m[1]), ["market", "trading", "risk"]);
  assert.match(html, /type="search"/);
  assert.ok((html.match(/data-mark="/g) ?? []).length > 500);
  assert.equal((html.match(/<span class="mark" data-mark="\w+" aria-hidden="true"/g) ?? []).length, (html.match(/data-mark="/g) ?? []).length);
  // Six network figures, and one change entry per subnet.
  assert.equal((html.match(/class="strip-value/g) ?? []).length, 6);
  const groups = [...html.matchAll(/data-change-group="(\d+)"/g)].map((m) => m[1]);
  assert.equal(new Set(groups).size, groups.length);
  assert.ok((html.match(/data-sn="/g) ?? []).length > 100);
  assert.match(html, /data-pass-block="\d+"/);
  assert.match(text, /Chain block [\d,]+/);
  assert.match(text, /Flow and chain-buy figures are estimates/);
  assert.match(html, /data-changes="(unavailable|none|listed)"/);
  // The shortlists: four stated tests, each with entries or the sentence for none.
  assert.deepEqual([...html.matchAll(/data-list="(\w+)"/g)].map((m) => m[1]), ["beating", "turning", "gate", "locked"]);
  assert.match(text, /not a verdict on a subnet/);
  // The one warning: the fixture holds subnets whose owner takes 33%. Each has the dot, the
  // page says what the dot means, and none of them is in a shortlist.
  const warned = [...html.matchAll(/<tr id="sn-(\d+)"[^>]*data-warn=""/g)].map((m) => m[1]);
  assert.ok(warned.length > 0);
  assert.equal([...html.matchAll(/<i [^>]*aria-label="Warning: owner takes [\d.,]+% of emission"[^>]*data-warn-dot=""/g)].length >= warned.length, true);
  assert.match(text, /A red dot after a name is a warning: the owner takes 33% of that subnet(&#x27;|')s emission, the most the chain allows\./);
  assert.match(html, new RegExp(`data-left-out="${warned.length}"`));
  const listed = [...html.matchAll(/data-entry="\w+:(\d+)"/g)].map((m) => m[1]);
  assert.deepEqual(listed.filter((n) => warned.includes(n)), []);
  if (html.includes('data-changes="unavailable"')) {
    assert.match(text, /No comparison pass exists/);
    assert.doesNotMatch(text, /No flag, owner, name or gate state changed/);
  }
  assert.doesNotMatch(text, /\b(strong buy|strong sell|buy signal|sell signal|bullish|bearish|overvalued|undervalued|outperform|rating|recommend\w*)\b/i);
});
