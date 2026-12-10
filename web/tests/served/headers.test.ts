// Runs against the real build (`npm run test:build`): starts the built site
// and reads the headers a visitor gets on every kind of route (audit
// 2026-12-07, M1-2).
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { spawn, type ChildProcess } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
import { createServer, type AddressInfo } from "node:net";
import { join } from "node:path";
import { LOGO_CSP, TRUSTED_TYPES_SCRIPT, securityHeaders } from "../../src/lib/security-headers.ts";
import { SITE_URL } from "../../src/lib/site.ts";

const WEB = join(import.meta.dirname, "../..");
const APP = join(WEB, ".next/server/app");
const pages = readdirSync(APP).filter((n) => n.endsWith(".html") && !n.startsWith("_"));
const html = (name: string) => readFileSync(join(APP, name), "utf8");

let server: ChildProcess | undefined;
let base = "";

const freePort = () =>
  new Promise<number>((resolve, reject) => {
    const probe = createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address() as AddressInfo;
      probe.close(() => resolve(port));
    });
  });

before(async () => {
  const port = await freePort();
  base = `http://127.0.0.1:${port}`;
  server = spawn(process.execPath, [join(WEB, "node_modules/next/dist/bin/next"), "start", "-p", String(port), "-H", "127.0.0.1"], {
    cwd: WEB,
    stdio: "ignore",
  });
  for (let i = 0; i < 150; i++) {
    if (server.exitCode !== null) throw new Error(`next start ended with status ${server.exitCode}`);
    try {
      await fetch(base + "/");
      return;
    } catch {
      await new Promise((r) => setTimeout(r, 200));
    }
  }
  throw new Error("next start did not answer in 30 s");
});

after(() => {
  server?.kill();
});

test("every kind of route is served with the security headers", async () => {
  const home = html("index.html");
  const chunk = /\/_next\/static\/chunks\/[\w.-]+\.js/.exec(home)?.[0];
  const sheet = /\/_next\/static\/[\w./-]+\.css/.exec(home)?.[0];
  assert.ok(pages.length >= 5 && chunk && sheet, "the build has pages, a script chunk and a stylesheet");
  const routes: [string, number][] = [
    ...pages.map((n): [string, number] => [n === "index.html" ? "/" : "/" + n.slice(0, -".html".length), 200]),
    [chunk, 200],
    [sheet, 200],
    ["/icon.svg", 200],
    ["/robots.txt", 200],
    ["/sitemap.xml", 200],
    ["/no-such-page", 404],
    ["/_next/static/no-such-file.js", 404],
  ];
  for (const [path, status] of routes) {
    const res = await fetch(base + path, { redirect: "manual" });
    await res.arrayBuffer();
    assert.equal(res.status, status, path);
    for (const { key, value } of securityHeaders()) assert.equal(res.headers.get(key), value, `${path}: ${key}`);
  }
});

test("a logo address has the logo policy, and with no store it serves nothing", async () => {
  // This build has no store, so no logo exists; the headers are those of every logo answer.
  for (const path of ["/logos/3/0123456789abcdef", "/logos/3/0123456789ABCDEF", "/logos/x/0123456789abcdef", "/logos/3/..%2f..%2fscreener"]) {
    const res = await fetch(base + path, { redirect: "manual" });
    const body = await res.arrayBuffer();
    assert.equal(res.status, 404, path);
    for (const { key, value } of securityHeaders(false, LOGO_CSP)) assert.equal(res.headers.get(key), value, `${path}: ${key}`);
    if (path === "/logos/3/0123456789abcdef") {
      assert.equal(body.byteLength, 0, "no body");
      assert.equal(res.headers.get("cache-control"), "public, max-age=60, s-maxage=60");
    }
  }
  // The optimizer resizes a logo and nothing else: no other local file, no other host.
  for (const url of ["/icon.svg", "/apple-icon.png", "https://example.org/a.png", "//example.org/a.png"]) {
    const res = await fetch(`${base}/_next/image?url=${encodeURIComponent(url)}&w=48&q=75`);
    await res.arrayBuffer();
    assert.equal(res.status, 400, url);
  }
});

test("no prerendered page needs what the policy refuses", () => {
  for (const name of readdirSync(APP).filter((n) => n.endsWith(".html"))) {
    const page = html(name);
    // script-src-attr 'none': an inline handler attribute would be dead.
    assert.ok(!/<[a-z][^<>]*\son[a-z]+\s*=/i.test(page), `${name}: inline event handler`);
    // Own-origin scripts, styles and images only.
    // The canonical link names the page's own address and loads nothing.
    const outside = [...page.matchAll(/<(?:script|link|img|iframe|object|embed)\b[^>]*\s(?:src|href|data)="(https?:)?\/\/[^"]*"/gi)]
      .map((m) => m[0])
      .filter((tag) => !tag.startsWith(`<link rel="canonical" href="${SITE_URL}/`) && tag !== `<link rel="canonical" href="${SITE_URL}"`);
    assert.deepEqual(outside, [], `${name}: resource from another origin`);
    assert.ok(!/<base\b|<iframe\b|<object\b|<embed\b/i.test(page), `${name}: frame, plugin or base element`);
  }
});

test("the Trusted Types policy is set before any other inline script of the page", () => {
  for (const name of pages) {
    const page = html(name);
    const at = page.indexOf(`<script>${TRUSTED_TYPES_SCRIPT}</script>`);
    assert.ok(at > 0, `${name}: policy script missing`);
    const firstInline = page.search(/<script>/);
    assert.equal(firstInline, at, `${name}: an inline script runs before the policy`);
  }
});
