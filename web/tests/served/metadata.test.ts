// Runs against the real build (`npm run test:build`): the head of every
// prerendered page and the two crawler files (audit 2026-12-07, M3-7).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { BOARDS } from "../../src/components/boards.ts";
import { PAGE_PATHS, SITE_DESCRIPTION, SITE_NAME, SITE_TITLE, SITE_URL, pageUrl } from "../../src/lib/site.ts";

const APP = join(import.meta.dirname, "../../.next/server/app");
const built = (name: string) => readFileSync(join(APP, name), "utf8");

const unescape = (s: string) => s.replace(/&amp;/g, "&").replace(/&#x27;/g, "'").replace(/&quot;/g, '"');

/** The content of one meta tag, by its property or name; undefined when the page has none. */
function meta(html: string, key: string): string | undefined {
  const tag = new RegExp(`<meta (?:property|name)="${key}" content="([^"]*)"`).exec(html);
  return tag ? unescape(tag[1]) : undefined;
}

test("every page names its own address, title and description in its head", () => {
  for (const path of PAGE_PATHS) {
    const html = built(path === "/" ? "index.html" : `${path.slice(1)}.html`);
    const board = BOARDS.find((b) => b.href === path);
    const title = board ? board.label : SITE_TITLE;
    const description = board ? board.question : SITE_DESCRIPTION;
    const canonical = /<link rel="canonical" href="([^"]*)"/.exec(html)?.[1];
    assert.ok(canonical, `${path}: canonical link`);
    assert.equal(new URL(canonical).href, pageUrl(path), `${path}: canonical`);
    assert.equal(new URL(meta(html, "og:url") ?? "x:").href, pageUrl(path), `${path}: og:url`);
    assert.equal(meta(html, "og:title"), title, `${path}: og:title`);
    assert.equal(meta(html, "og:description"), description, `${path}: og:description`);
    assert.equal(meta(html, "description"), description, `${path}: description`);
    assert.equal(meta(html, "og:site_name"), SITE_NAME, `${path}: og:site_name`);
    assert.equal(meta(html, "og:type"), "website", `${path}: og:type`);
    assert.equal(meta(html, "twitter:card"), "summary", `${path}: twitter:card`);
    assert.equal(meta(html, "twitter:title"), title, `${path}: twitter:title`);
    const tab = /<title>([^<]*)<\/title>/.exec(html)?.[1];
    assert.equal(unescape(tab ?? ""), board ? `${board.label} | subnt.dev` : SITE_TITLE, `${path}: title`);
  }
});

test("the crawler files are built with the site's address", () => {
  const robots = built("robots.txt.body");
  assert.match(robots, /^User-Agent: \*$/m);
  assert.match(robots, /^Allow: \/$/m);
  assert.doesNotMatch(robots, /^Disallow:/m);
  assert.ok(robots.includes(`Sitemap: ${SITE_URL}/sitemap.xml`));
  assert.ok(existsSync(join(APP, "sitemap.xml.body")));
  const locs = [...built("sitemap.xml.body").matchAll(/<loc>([^<]*)<\/loc>/g)].map((m) => new URL(m[1]).href);
  assert.deepEqual(locs, PAGE_PATHS.map(pageUrl));
});
