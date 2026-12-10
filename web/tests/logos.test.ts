// Subnet logos on the site (change: subnet-logos): the list, the address,
// and the checks before a stored image is served. No test reaches the
// network: the store is a fake fetch.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import {
  HASH_CHARS,
  LOGO_CACHE,
  MAX_LOGO_BYTES,
  fetchLogo,
  fetchLogoList,
  initial,
  logoHeaders,
  logoPath,
  matchesType,
  parseLogoList,
  parseLogoParams,
} from "../src/data/logos-core.ts";
import { LOGO_CSP, LOGO_SOURCE, PAGE_SOURCE, contentSecurityPolicy, securityHeaders } from "../src/lib/security-headers.ts";

const CONFIG = { url: "https://store.example", key: "sb_publishable_test" };
const PNG = Buffer.concat([Buffer.from("\x89PNG\r\n\x1a\n", "latin1"), Buffer.alloc(40)]);
const JPEG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(40)]);
const WEBP = Buffer.concat([Buffer.from("RIFF"), Buffer.alloc(4), Buffer.from("WEBPVP8 "), Buffer.alloc(30)]);
const SVG = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><rect width="8" height="8"/></svg>');
const sha = (bytes: Buffer) => createHash("sha256").update(bytes).digest("hex");
const row = (type: string, bytes: Buffer, over: Record<string, unknown> = {}) => ({
  content_type: type, content_hash: sha(bytes), body: bytes.toString("base64"), ...over,
});

/** A store that answers every request with `rows`, and records the request. */
function store(rows: unknown, status = 200) {
  const asked: { url: string; headers: Record<string, string> }[] = [];
  const fetchImpl = async (url: string, init: { headers: Record<string, string> }) => {
    asked.push({ url, headers: init.headers });
    return { ok: status >= 200 && status < 300, status, json: async () => rows };
  };
  return { asked, fetchImpl };
}

test("a logo's address holds its netuid and the start of its hash", () => {
  const hash = sha(PNG);
  assert.equal(logoPath(64, hash), `/logos/64/${hash.slice(0, HASH_CHARS)}`);
  assert.deepEqual(parseLogoParams("64", hash.slice(0, HASH_CHARS)), { netuid: 64, hash: hash.slice(0, HASH_CHARS) });
  for (const [netuid, part] of [
    ["0", "0123456789abcdef"], ["-1", "0123456789abcdef"], ["65536", "0123456789abcdef"], ["064", "0123456789abcdef"],
    ["6 4", "0123456789abcdef"], ["abc", "0123456789abcdef"], ["64", "0123456789abcde"], ["64", "0123456789ABCDEF"],
    ["64", "0123456789abcdef0"], ["64", "../../etc/passwd"], ["64", ""], ["1e3", "0123456789abcdef"],
  ]) {
    assert.equal(parseLogoParams(netuid, part), null, `${netuid} ${part}`);
  }
});

test("the list keeps well-formed rows only", () => {
  const good = { netuid: 3, content_type: "image/png", content_hash: sha(PNG) };
  const svg = { netuid: 4, content_type: "image/svg+xml", content_hash: sha(SVG) };
  const map = parseLogoList([
    good, svg,
    { ...good, netuid: 0 }, { ...good, netuid: 70_000 }, { ...good, netuid: "5" }, { ...good, netuid: 5.5 },
    { ...good, netuid: 6, content_type: "image/gif" }, { ...good, netuid: 7, content_type: "text/html" },
    { ...good, netuid: 8, content_hash: "abc" }, { ...good, netuid: 9, content_hash: `${sha(PNG)}/../x` }, { ...good, netuid: 10, content_hash: 5 },
    null, "row", 7,
  ]);
  assert.deepEqual(map, {
    3: { path: logoPath(3, sha(PNG)), svg: false },
    4: { path: logoPath(4, sha(SVG)), svg: true },
  });
  for (const bad of [null, undefined, {}, "[]", 5]) assert.deepEqual(parseLogoList(bad), {});
});

test("the list is read with the publishable key and without a body", async () => {
  const { asked, fetchImpl } = store([{ netuid: 3, content_type: "image/png", content_hash: sha(PNG) }]);
  assert.deepEqual(Object.keys(await fetchLogoList(CONFIG, fetchImpl)), ["3"]);
  assert.equal(asked[0].url, "https://store.example/rest/v1/subnet_logos?select=netuid,content_type,content_hash");
  assert.equal(asked[0].headers.apikey, CONFIG.key);
  await assert.rejects(fetchLogoList(CONFIG, store([], 404).fetchImpl), /HTTP 404/);
});

test("the bytes must be of the stored type", () => {
  assert.ok(matchesType(PNG, "image/png") && matchesType(JPEG, "image/jpeg") && matchesType(WEBP, "image/webp") && matchesType(SVG, "image/svg+xml"));
  assert.ok(!matchesType(PNG, "image/jpeg") && !matchesType(SVG, "image/png") && !matchesType(JPEG, "image/webp"));
  assert.ok(!matchesType(Buffer.from("<html><body>x</body></html>"), "image/svg+xml"));
  assert.ok(!matchesType(Buffer.from([0x3c, 0x73, 0x76, 0x67, 0x3e, 0xff, 0xfe]), "image/svg+xml"), "not UTF-8");
  for (const inner of ["<script>x()</script>", '<rect onload="x()"/>', '<a href="javascript:x()"/>', "<foreignObject/>", "<iframe/>", "<SCRIPT>x</SCRIPT>"]) {
    assert.ok(!matchesType(Buffer.from(SVG.toString().replace("<rect", `${inner}<rect`)), "image/svg+xml"), inner);
  }
});

test("a stored logo is served only when every check passes", async () => {
  const part = sha(PNG).slice(0, HASH_CHARS);
  const { asked, fetchImpl } = store([row("image/png", PNG)]);
  const logo = await fetchLogo(3, part, CONFIG, fetchImpl);
  assert.equal(logo?.type, "image/png");
  assert.deepEqual(Buffer.from(logo!.bytes), PNG);
  assert.equal(asked[0].url, "https://store.example/rest/v1/subnet_logos?netuid=eq.3&select=content_type,content_hash,body");

  const svgPart = sha(SVG).slice(0, HASH_CHARS);
  assert.equal((await fetchLogo(4, svgPart, CONFIG, store([row("image/svg+xml", SVG)]).fetchImpl))?.type, "image/svg+xml");

  const scripted = Buffer.from(SVG.toString().replace("<rect", "<script>x()</script><rect"));
  const big = Buffer.concat([PNG, Buffer.alloc(MAX_LOGO_BYTES)]);
  const refused: [string, unknown, string][] = [
    ["no row", [], part],
    ["two rows", [row("image/png", PNG), row("image/png", PNG)], part],
    ["another image's address", [row("image/png", PNG)], "0".repeat(HASH_CHARS)],
    ["a type the site does not serve", [row("image/gif", PNG)], part],
    ["bytes of another type", [row("image/jpeg", PNG)], part],
    ["a page stored as an image", [row("image/png", Buffer.from("<html></html>"))], sha(Buffer.from("<html></html>")).slice(0, HASH_CHARS)],
    ["an SVG with script", [row("image/svg+xml", scripted)], sha(scripted).slice(0, HASH_CHARS)],
    ["a body that is not base64", [row("image/png", PNG, { body: "<svg onload=x()>" })], part],
    ["an empty body", [row("image/png", PNG, { body: "" })], part],
    ["a body over the limit", [row("image/png", big)], sha(big).slice(0, HASH_CHARS)],
    ["a hash of the wrong shape", [row("image/png", PNG, { content_hash: part })], part],
    ["not a list", { message: "boom" }, part],
  ];
  for (const [what, rows, hash] of refused) assert.equal(await fetchLogo(3, hash, CONFIG, store(rows).fetchImpl), null, what);
  // A store that is down is an error, not "no logo": the answer must not be cached as a miss.
  await assert.rejects(fetchLogo(3, part, CONFIG, store([], 503).fetchImpl), /HTTP 503/);
});

test("a served logo is cached for good and shown to this origin only", () => {
  const h = logoHeaders("image/svg+xml");
  assert.equal(h["Content-Type"], "image/svg+xml");
  assert.equal(h["Cache-Control"], LOGO_CACHE);
  assert.match(LOGO_CACHE, /max-age=31536000.*immutable/);
  assert.equal(h["Cross-Origin-Resource-Policy"], "same-origin");
});

test("the logo route has a policy that loads and runs nothing", () => {
  assert.equal(LOGO_CSP, "default-src 'none'; style-src 'unsafe-inline'; sandbox");
  const logo = new Map(securityHeaders(false, LOGO_CSP).map(({ key, value }) => [key, value]));
  const page = new Map(securityHeaders().map(({ key, value }) => [key, value]));
  assert.equal(logo.get("Content-Security-Policy"), LOGO_CSP);
  assert.equal(page.get("Content-Security-Policy"), contentSecurityPolicy());
  for (const [key, value] of page) if (key !== "Content-Security-Policy") assert.equal(logo.get(key), value, key);
  // The two rules of next.config.ts divide the paths between them.
  const pages = new RegExp(`^${PAGE_SOURCE}$`);
  assert.equal(LOGO_SOURCE, "/logos/:path*");
  for (const path of ["/", "/screener", "/_next/image", "/logos", "/logostics", "/icon.svg"]) assert.ok(pages.test(path), path);
  for (const path of ["/logos/3/0123456789abcdef", "/logos/", "/logos/x"]) assert.ok(!pages.test(path), path);
});

test("a subnet with no logo shows the first letter or digit of its name", () => {
  assert.equal(initial("apex"), "A");
  assert.equal(initial("  τao"), "Τ");
  assert.equal(initial("404-GEN"), "4");
  assert.equal(initial("🦊 Fox"), "F");
  assert.equal(initial("分散型"), "分");
  for (const none of [null, undefined, "", "   ", "🚀", "<>"]) assert.equal(initial(none), "", String(none));
});
