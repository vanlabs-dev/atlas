// What the site tells a crawler and a link preview (audit 2026-12-07, M3-7).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import robots from "../src/app/robots.ts";
import sitemap from "../src/app/sitemap.ts";
import { BOARDS, NAV, SCREENER } from "../src/components/boards.ts";
import { PAGE_PATHS, SITE_DESCRIPTION, SITE_TITLE, SITE_URL, boardMetadata, pageMetadata, pageUrl } from "../src/lib/site.ts";

const APP = join(import.meta.dirname, "../src/app");

/** The route of every page.tsx under src/app; a "(group)" folder adds no segment. */
function pageRoutes(dir = APP, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) pageRoutes(p, out);
    else if (name === "page.tsx") {
      const parts = relative(APP, dir).split("/").filter((s) => s && !/^\(.*\)$/.test(s));
      out.push("/" + parts.join("/"));
    }
  }
  return out;
}

test("the site address is one https origin with no path", () => {
  const url = new URL(SITE_URL);
  assert.equal(url.protocol, "https:");
  assert.equal(url.origin, SITE_URL);
});

test("the sitemap lists every page once, by its full address", () => {
  const routes = pageRoutes().sort();
  assert.ok(routes.length >= 6, "home, the screener and the four boards");
  assert.ok(PAGE_PATHS.includes("/screener"));
  assert.deepEqual(NAV, [SCREENER, ...BOARDS]);
  assert.equal(BOARDS.length, 4);
  assert.deepEqual([...PAGE_PATHS].sort(), routes);
  const urls = sitemap().map((entry) => entry.url);
  assert.deepEqual(urls, PAGE_PATHS.map(pageUrl));
  assert.equal(new Set(urls).size, urls.length);
  for (const url of urls) assert.equal(new URL(url).origin, SITE_URL, url);
  // No made-up change date: the boards change with the data.
  for (const entry of sitemap()) assert.deepEqual(Object.keys(entry), ["url"]);
});

test("robots lets every crawler read every page and names the sitemap", () => {
  const file = robots();
  assert.deepEqual(file.rules, { userAgent: "*", allow: "/" });
  assert.equal(file.sitemap, SITE_URL + "/sitemap.xml");
});

test("a page's card carries its own address, title and description", () => {
  const home = pageMetadata("/");
  assert.equal("title" in home, false, "home keeps the layout's default title");
  assert.equal(home.alternates?.canonical, "/");
  assert.deepEqual(home.openGraph, {
    type: "website",
    siteName: "subnt.dev",
    locale: "en_US",
    url: "/",
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
  });
  for (const board of NAV) {
    const meta = boardMetadata(board.href);
    assert.equal(meta.title, board.label);
    assert.equal(meta.description, board.question);
    assert.equal(meta.alternates?.canonical, board.href);
    assert.equal(meta.openGraph?.url, board.href);
    assert.equal(meta.openGraph?.title, board.label);
    assert.equal(meta.openGraph?.description, board.question);
  }
  assert.throws(() => boardMetadata("/no-such-board"));
});

test("every page takes its metadata from the one module", () => {
  for (const route of pageRoutes()) {
    const dir = route === "/" ? APP : join(APP, "(boards)", route.slice(1));
    const file = join(dir, "page.tsx");
    assert.ok(existsSync(file), file);
    const source = readFileSync(file, "utf8");
    const call = route === "/" ? 'pageMetadata("/")' : `boardMetadata("${route}")`;
    assert.ok(source.includes(`export const metadata`) && source.includes(call), `${route}: ${call}`);
  }
  const layout = readFileSync(join(APP, "layout.tsx"), "utf8");
  assert.match(layout, /metadataBase: new URL\(SITE_URL\)/);
});
