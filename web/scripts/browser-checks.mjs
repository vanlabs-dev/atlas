// Browser checks for the explicit state machines and the phone layout (README, "State
// machines"). They read the states the page publishes in the DOM (data-flight, data-field,
// data-scene, data-cycle, data-filter, data-filter-source, data-sort, data-open,
// data-open-source) in a real Chromium. The screener's conflicting, absent and change-entry
// states are checked only against the test board of scripts/mock-store.mjs.
//
//   npm run build && npm run start -- -p 3100     # in one shell
//   npm run check:browser                         # in another; optional base URL argument
//   npm run check:browser -- https://www.subnt.dev   # after each deploy: only Vercel's build
//                                                 # shows some hydration faults
//
// Needs the CDP helper of the design-taste-frontend skill (override its path with CDP_LIB)
// and an installed Chromium. It is not part of `npm test`, which needs no browser.
import { homedir } from "node:os";
import { BAD_LOGO, TEST_LOGOS } from "./mock-store.mjs";

const lib = process.env.CDP_LIB ?? `${homedir()}/.claude/skills/design-taste-frontend/scripts/lib/cdp.mjs`;
const { Browser, sleep } = await import(lib);
const base = process.argv[2] ?? "http://localhost:3100";
const browser = await Browser.launch({ width: 390, height: 844 });
let bad = 0;
const check = (name, ok, detail = "") => { if (!ok) bad++; console.log(`${ok ? "OK  " : "FAIL"} ${name} ${detail}`); };
const state = (page) => page.eval(() => ({
  path: location.pathname + location.hash,
  flight: document.documentElement.dataset.flight,
  field: document.querySelector(".figure")?.dataset.field,
  scene: document.querySelector(".stage")?.dataset.scene,
  cycle: document.querySelector(".leadp")?.dataset.cycle,
  filter: document.querySelector("[data-filter]")?.dataset.filter,
  source: document.querySelector("[data-filter-source]")?.dataset.filterSource,
  overflowX: document.documentElement.scrollWidth - innerWidth,
}));
try {
  // ---- phone ----
  const page = await browser.newPage({ width: 390, height: 844, dsf: 1, mobile: true });
  await page.goto(base + "/", { settleMs: 2500 });
  let s = await state(page);
  check("phone home: swipe mode, field live, first scene", s.flight === "swipe" && s.field === "live" && s.scene === "rows", JSON.stringify(s));
  check("phone home: no sideways page scroll", s.overflowX <= 0, `overflow ${s.overflowX}`);
  check("phone home: lead cycle waits off screen", s.cycle === "offscreen", s.cycle);

  // lead panel: cycling in view, taken after a tab
  await page.eval(() => document.querySelector(".leadp").scrollIntoView({ block: "start" }));
  await sleep(700);
  s = await state(page);
  check("lead cycle runs in view", s.cycle === "cycling", s.cycle);
  await page.eval(() => document.querySelectorAll(".leadp [role=tab]")[2].click());
  await sleep(300);
  const tab = await page.eval(() => ({ cycle: document.querySelector(".leadp").dataset.cycle, sel: [...document.querySelectorAll(".leadp [role=tab]")].findIndex((b) => b.getAttribute("aria-selected") === "true") }));
  check("lead cycle: a taken tab stays taken", tab.cycle === "taken" && tab.sel === 2, JSON.stringify(tab));

  // deep link from the home watch list, by client navigation
  const first = await page.eval(() => { const a = document.querySelector(".wrow a"); a.click(); return a.getAttribute("href"); });
  await sleep(1800);
  s = await state(page);
  const row1 = await page.eval(() => { const el = document.querySelector(location.hash); const b = el?.getBoundingClientRect(); return el ? { top: Math.round(b.top), h: Math.round(b.height), vis: b.top >= 0 && b.bottom <= innerHeight } : null; });
  check(`deep link ${first}: the row's tab opens and the row is on screen`, s.path === first && s.source === "link" && row1?.vis, JSON.stringify({ ...s, row1 }));

  // the visitor picks Quiet, goes home, follows a link to a row in another tier
  await page.eval(() => [...document.querySelectorAll("[role=radio]")].find((b) => b.textContent.startsWith("Quiet")).click());
  await sleep(300);
  s = await state(page);
  check("fleet: a chosen tab wins over the old link", s.filter === "quiet" && s.source === "visitor", JSON.stringify(s));
  await page.eval(() => document.querySelector('nav[aria-label="Pages"] a[href="/"]').click());
  await sleep(1800);
  s = await state(page);
  check("back home by the bottom bar: field live again", s.path === "/" && s.field === "live" && s.flight === "swipe", JSON.stringify(s));
  const second = await page.eval(() => { const a = document.querySelectorAll(".wrow a")[1]; a.click(); return a.getAttribute("href"); });
  await sleep(1800);
  s = await state(page);
  const row2 = await page.eval(() => { const el = document.querySelector(location.hash); const b = el?.getBoundingClientRect(); return el ? { vis: b.top >= 0 && b.bottom <= innerHeight } : null; });
  check(`new deep link ${second} after a choice: the link wins, the row shows`, s.path === second && s.source === "link" && row2?.vis === true, JSON.stringify({ ...s, row2 }));
  check("phone fleet: no sideways page scroll", s.overflowX <= 0, `overflow ${s.overflowX}`);

  // filter keyboard: arrow keys move the choice
  await page.eval(() => document.querySelector("[role=radio][aria-checked=true]").focus());
  await page.send("Input.dispatchKeyEvent", { type: "keyDown", key: "ArrowRight", code: "ArrowRight", windowsVirtualKeyCode: 39 });
  await page.send("Input.dispatchKeyEvent", { type: "keyUp", key: "ArrowRight", code: "ArrowRight", windowsVirtualKeyCode: 39 });
  await sleep(200);
  const kb = await page.eval(() => ({ checked: document.querySelector("[role=radio][aria-checked=true]").textContent, focused: document.activeElement.textContent, tabstops: document.querySelectorAll("[role=radio][tabindex='0']").length }));
  check("filter: the arrow key moves choice and focus, one tab stop", kb.checked === kb.focused && kb.tabstops === 1, JSON.stringify(kb));
  check("phone: no page errors", page.consoleErrors.length === 0, JSON.stringify(page.consoleErrors));
  await page.close();

  // ---- the same row id on two live pages: mining first, then a fleet deep link ----
  const dup = await browser.newPage({ width: 390, height: 844, dsf: 1, mobile: true });
  await dup.goto(base + "/mining", { settleMs: 1500 });
  await dup.eval(() => document.querySelector('nav[aria-label="Pages"] a[href="/"]').click());
  await sleep(2000);
  const href = await dup.eval(() => { const a = document.querySelector(".wrow a"); a.click(); return a.getAttribute("href"); });
  await sleep(1800);
  const d2 = await dup.eval(() => {
    const same = document.querySelectorAll(`[id="${location.hash.slice(1)}"]`).length;
    const el = document.querySelector(".rowlist.fleet [data-linked]");
    const b = el?.getBoundingClientRect();
    return { path: location.pathname + location.hash, same, vis: !!el && b.top >= 0 && b.bottom <= innerHeight, bg: el ? getComputedStyle(el).backgroundColor : null, ground: getComputedStyle(document.body).backgroundColor };
  });
  check(`deep link ${href} with mining kept alive: the fleet row shows, marked`, d2.path === href && d2.vis && d2.bg !== d2.ground && d2.bg !== "rgba(0, 0, 0, 0)", JSON.stringify(d2));
  await dup.close();

  // ---- a tablet turns: the mode follows the width ----
  const tab2 = await browser.newPage({ width: 820, height: 1180, dsf: 1, mobile: true });
  await tab2.goto(base + "/", { settleMs: 2500 });
  s = await state(tab2);
  check("tablet upright: swipe mode", s.flight === "swipe" && s.field === "live", JSON.stringify(s));
  await tab2.setViewport({ width: 1180, height: 820, dsf: 1, mobile: true });
  await sleep(2500);
  s = await state(tab2);
  const stage = await tab2.eval(() => ({ h: Math.round(document.querySelector(".stage").offsetHeight / innerHeight * 100), canvases: document.querySelectorAll(".figure canvas").length, strip: document.querySelector(".stops").hasAttribute("tabindex") }));
  check("tablet turned: fly mode, one canvas, a 420vh stage", s.flight === "fly" && s.field === "live" && s.scene === "hero" && stage.h === 420 && stage.canvases === 1 && !stage.strip, JSON.stringify({ ...s, stage }));
  await tab2.setViewport({ width: 820, height: 1180, dsf: 1, mobile: true });
  await sleep(2500);
  s = await state(tab2);
  const back = await tab2.eval(() => ({ canvases: document.querySelectorAll(".figure canvas").length, inline: document.querySelector(".hero-copy").getAttribute("style"), stops: [...document.querySelectorAll(".stop")].map((x) => x.getAttribute("style")) }));
  check("tablet upright again: swipe mode, no leftovers", s.flight === "swipe" && s.field === "live" && back.canvases === 1 && !back.inline && back.stops.every((x) => !x), JSON.stringify({ ...s, back }));
  check("tablet: no page errors", tab2.consoleErrors.length === 0, JSON.stringify(tab2.consoleErrors));
  await tab2.close();

  // ---- reduced motion ----
  const rm = await browser.newPage({ width: 390, height: 844, dsf: 1, mobile: true, reducedMotion: true });
  await rm.goto(base + "/", { settleMs: 2000 });
  s = await state(rm);
  check("reduced motion, phone: still mode", s.flight === "still" && s.field === "live" && s.scene === undefined, JSON.stringify(s));
  await rm.eval(() => document.querySelector(".leadp").scrollIntoView({ block: "start" }));
  await sleep(600);
  s = await state(rm);
  check("reduced motion: the cycle is still", s.cycle === "still", s.cycle);
  await rm.close();
  const rmd = await browser.newPage({ width: 1280, height: 720, reducedMotion: true });
  await rmd.goto(base + "/", { settleMs: 2000 });
  s = await state(rmd);
  check("reduced motion, desktop: overlay mode", s.flight === "overlay" && s.field === "live", JSON.stringify(s));
  await rmd.close();

  // ---- desktop flight ----
  const d = await browser.newPage({ width: 1280, height: 720 });
  await d.goto(base + "/", { settleMs: 2500 });
  // A failed hydration renders <html> again and clears data-flight, and the field never builds.
  const hydration = d.consoleErrors.filter((e) => /#418|#423|#425|hydrat/i.test(e));
  check("desktop: the home page hydrates, no server/browser mismatch", hydration.length === 0, JSON.stringify(hydration));
  s = await state(d);
  check("desktop: fly mode at the hero", s.flight === "fly" && s.field === "live" && s.scene === "hero", JSON.stringify(s));
  const scenes = [];
  for (const f of [0.34, 0.67, 0.95]) {
    await d.eval((ff) => { const st = document.querySelector(".stage"); window.scrollTo(0, (st.offsetHeight - innerHeight) * ff); }, f);
    await sleep(500);
    scenes.push(await d.eval(() => ({ scene: document.querySelector(".stage").dataset.scene, seen: [...document.querySelectorAll(".stop")].map((x) => getComputedStyle(x).visibility === "visible") })));
  }
  check("desktop: the scroll passes rows, days, moving, one statement each", scenes.map((x) => x.scene).join() === "rows,days,moving" && scenes.every((x, i) => x.seen.filter(Boolean).length === 1 && x.seen[i]), JSON.stringify(scenes));
  check("desktop: bottom bar hidden, top nav shown", await d.eval(() => getComputedStyle(document.querySelector('nav[aria-label="Pages"]')).display === "none" && getComputedStyle(document.querySelector('nav[aria-label="Main"]')).display !== "none"));
  check("desktop: no page errors", d.consoleErrors.length === 0, JSON.stringify(d.consoleErrors));
  await d.close();

  // ---- the phone's bars: step down every page and hit-test each line of text of 24px or more ----
  for (const path of ["/", "/screener", "/mining", "/fleet", "/network", "/upgrades"]) {
    const cover = await browser.newPage({ width: 390, height: 844, mobile: true });
    await cover.goto(base + path, { settleMs: 2000 });
    const total = await cover.eval(() => document.documentElement.scrollHeight);
    const other = new Set(); let byBar = 0, steps = 0;
    for (let y = 0; y < total; y += 211, steps++) {
      await cover.eval((yy) => window.scrollTo(0, yy), y);
      await sleep(60);
      const r = await cover.eval(() => {
        const bar = document.querySelector('nav[aria-label="Pages"]');
        const out = { bar: 0, other: [] };
        for (const el of document.querySelectorAll("h1,h2,h3,p,li,a,span,div,b,dd")) {
          let direct = ""; for (const n of el.childNodes) if (n.nodeType === 3) direct += n.nodeValue;
          if (direct.trim().length < 3) continue;
          const cs = getComputedStyle(el);
          if (parseFloat(cs.fontSize) < 24 || cs.visibility === "hidden" || +cs.opacity < 0.3) continue;
          const range = document.createRange();
          for (const node of el.childNodes) {
            if (node.nodeType !== 3 || !node.nodeValue.trim()) continue;
            range.selectNodeContents(node);
            for (const b of range.getClientRects()) {
              if (b.width < 6 || b.bottom < 0 || b.top > innerHeight) continue;
              for (const fx of [0.15, 0.5, 0.85]) {
                const x = b.left + b.width * fx, y = b.top + b.height * 0.55;
                if (x < 0 || x >= innerWidth || y < 0 || y >= innerHeight) continue;
                const hit = document.elementFromPoint(x, y);
                if (!hit || hit === el || el.contains(hit) || hit.contains(el)) continue;
                if (bar.contains(hit)) out.bar++;
                else if (hit.closest(".filter-tabs")) out.bar++;
                else out.other.push(`${direct.trim().slice(0, 30)} <- ${hit.tagName}.${hit.className?.baseVal ?? hit.className}`.slice(0, 90));
              }
            }
          }
        }
        return out;
      });
      byBar += r.bar; r.other.forEach((o) => other.add(o));
    }
    const end = await cover.eval(() => {
      window.scrollTo(0, document.documentElement.scrollHeight);
      const bar = document.querySelector('nav[aria-label="Pages"]').getBoundingClientRect();
      const last = [...document.querySelectorAll("footer p, footer a")].pop().getBoundingClientRect();
      return { barTop: Math.round(bar.top), lastBottom: Math.round(last.bottom) };
    });
    check(`phone ${path}: only the bars pass over large text, and the last line clears the bottom bar`, other.size === 0 && end.lastBottom <= end.barTop, `under the bars ${byBar}, other covers ${other.size}, last text ${end.lastBottom} <= bar ${end.barTop} ${[...other].slice(0, 5).join(" | ")}`);
    await cover.close();
  }

  // ---- the screener (README, "State machines": sort and open row) ----
  // A real mouse press and real keys, so the row handler, the header button and the focus
  // order are the ones a visitor gets.
  const press = async (p, selector) => {
    const at = await p.eval((sel) => { const el = document.querySelector(sel); el.scrollIntoView({ block: "center" }); const b = el.getBoundingClientRect(); return { x: b.left + Math.min(b.width / 2, 40), y: b.top + b.height / 2 }; }, selector);
    for (const type of ["mousePressed", "mouseReleased"]) await p.send("Input.dispatchMouseEvent", { type, x: at.x, y: at.y, button: "left", clickCount: 1 });
    await sleep(250);
  };
  const key = async (p, name, code) => {
    for (const type of ["keyDown", "keyUp"]) await p.send("Input.dispatchKeyEvent", { type, key: name, code: name, windowsVirtualKeyCode: code, nativeVirtualKeyCode: code, ...(type === "keyDown" && name === "Enter" ? { text: "\r" } : {}) });
    await sleep(250);
  };
  const table = (p) => p.eval(() => {
    const t = document.querySelector("table.screener");
    const wrap = document.querySelector(".screener-bleed");
    const sorted = t.querySelector("th[aria-sort]");
    return {
      sort: t.dataset.sort,
      aria: sorted ? `${sorted.textContent.trim()}:${sorted.getAttribute("aria-sort")}` : null,
      open: wrap.dataset.open, source: wrap.dataset.openSource,
      panels: [...t.querySelectorAll("[data-panel]")].map((x) => x.dataset.panel),
      expanded: [...t.querySelectorAll('.row-open[aria-expanded="true"]')].map((b) => b.closest("[data-sn]").dataset.sn),
      first: [...t.querySelectorAll("[data-sn]")].slice(0, 3).map((r) => r.dataset.sn),
      // The warning dot's ring runs on its own; nothing else in the table may move.
      moving: document.getAnimations().filter((a) => t.contains(a.effect?.target) && !a.effect.target.matches(".warn-dot")).length,
      overflowX: document.documentElement.scrollWidth - innerWidth,
    };
  });

  const sc = await browser.newPage({ width: 1600, height: 1000 });
  await sc.goto(base + "/screener", { settleMs: 2000 });
  const shape = await sc.eval(() => ({
    cols: document.querySelectorAll("table.screener th[role=columnheader]").length,
    view: document.querySelector("table.screener").dataset.view,
    shownCols: [...document.querySelectorAll("table.screener th[role=columnheader]")].filter((x) => { const b = x.getBoundingClientRect(); return b.width > 0 && b.left >= 0 && b.right <= innerWidth + 1; }).length,
    strip: document.querySelectorAll(".strip > div").length,
    titlePx: parseFloat(getComputedStyle(document.querySelector("h1")).fontSize),
    bandTop: Math.round(document.querySelector(".shortlists").getBoundingClientRect().top + scrollY),
    rows: document.querySelectorAll("table.screener [data-sn]").length,
    order: getComputedStyle(document.querySelector(".screener-order")).display,
    block: document.querySelector("[data-pass-block]")?.dataset.passBlock,
    age: document.querySelector("[data-age]")?.dataset.age,
    changes: document.querySelector("[data-changes]")?.dataset.changes,
    testBoard: !!document.querySelector('table.screener [data-status="conflicting"]') && document.querySelectorAll("table.screener [data-sn]").length === 160,
  }));
  let t = await table(sc);
  check("screener 1,600px: the Market view shows the subnet and six of the 17 columns, a row per subnet, no sideways page scroll", shape.cols === 17 && shape.shownCols === 7 && shape.view === "market" && shape.rows > 100 && t.overflowX <= 0 && shape.order === "none", JSON.stringify({ ...shape, overflowX: t.overflowX }));
  check("screener 1,600px: a small title and a strip of six figures, so the shortlists start on the first screen", shape.titlePx <= 34 && shape.strip === 6 && shape.bandTop < 1000, JSON.stringify({ titlePx: shape.titlePx, strip: shape.strip, bandTop: shape.bandTop }));
  check("screener: the pass block and the data age are stated", /^\d+$/.test(shape.block ?? "") && !!shape.age, JSON.stringify(shape));
  // subnet logos: an image of this origin on its tile, or the name's first letter
  const tiles = await sc.eval(() => {
    const all = [...document.querySelectorAll(".sn-logo")];
    const imgs = all.map((x) => x.querySelector("img")).filter(Boolean);
    const seen = imgs.filter((i) => { const b = i.getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight; });
    return {
      tiles: all.length,
      rows: document.querySelectorAll("table.screener [data-sn]").length,
      images: imgs.length,
      misfit: all.filter((x) => { const b = x.getBoundingClientRect(); return b.width > 0 && (Math.round(b.width) !== 20 || Math.round(b.height) !== 20); }).length,
      spoken: all.filter((x) => x.getAttribute("aria-hidden") !== "true").length + imgs.filter((i) => i.alt !== "").length,
      outside: imgs.filter((i) => new URL(i.currentSrc || i.src, location.href).origin !== location.origin || !/\/logos\/|%2Flogos%2F/.test(i.currentSrc || i.src)).length,
      unloaded: seen.filter((i) => !i.complete || i.naturalWidth === 0).length,
      seen: seen.length,
      letters: all.filter((x) => x.dataset.logo === "none" && [...x.textContent].length > 1).length,
    };
  });
  check("logos: every named subnet has a 20px tile, hidden from a screen reader, with an image of this origin or one letter; the images on screen are loaded", tiles.tiles >= tiles.rows && tiles.misfit === 0 && tiles.spoken === 0 && tiles.outside === 0 && tiles.unloaded === 0 && tiles.letters === 0, JSON.stringify(tiles));
  check("screener: first order is the largest pool, no row open", t.sort === "poolTao:desc" && t.aria === "Pool TAO:descending" && t.open === "" && t.panels.length === 0, JSON.stringify(t));

  // sort: by mouse, then by keyboard
  const before = t.first.join();
  await press(sc, 'table.screener th:nth-child(4) .sort');
  t = await table(sc);
  check("screener sort, mouse: a header press orders by that column, with no motion", t.sort === "change7dPct:desc" && t.aria === "7 d:descending" && t.first.join() !== before && t.moving === 0, JSON.stringify(t));
  await press(sc, 'table.screener th:nth-child(4) .sort');
  t = await table(sc);
  check("screener sort, mouse: a second press reverses it", t.sort === "change7dPct:asc" && t.aria === "7 d:ascending", JSON.stringify(t));
  await sc.eval(() => document.querySelector("table.screener th:nth-child(1) .sort").focus());
  await key(sc, "Enter", 13);
  t = await table(sc);
  const focused = await sc.eval(() => document.activeElement?.closest("th")?.textContent.trim());
  check("screener sort, keyboard: Enter on a focused header orders by it and keeps the focus", t.sort === "subnet:asc" && t.aria === "Subnet:ascending" && focused === "Subnet", JSON.stringify({ ...t, focused }));
  const ordered = await sc.eval(() => { const n = [...document.querySelectorAll("table.screener [data-sn]")].map((r) => +r.dataset.sn); return n.every((v, i) => i === 0 || n[i - 1] < v); });
  check("screener sort: the rows follow the stated order", ordered);

  // the views, the marks, the filters and the search (README, "State machines": view, filters)
  const tools = (p) => p.eval(() => {
    const tb = document.querySelector("table.screener");
    const rows = [...tb.querySelectorAll("[data-sn]")];
    return {
      view: tb.dataset.view, sort: tb.dataset.sort,
      cols: [...tb.querySelectorAll("th[role=columnheader]")].filter((x) => x.getBoundingClientRect().width > 0).map((x) => x.textContent.trim()).join("|"),
      viewOn: [...document.querySelectorAll(".tool-views [aria-pressed=true]")].map((x) => x.dataset.view).join(),
      filtersOn: [...document.querySelectorAll(".tool-filters [data-filter][aria-pressed=true]")].map((x) => x.dataset.filter).join(),
      counts: Object.fromEntries([...document.querySelectorAll(".tool-filters [data-filter]")].map((x) => [x.dataset.filter, +x.querySelector(".num").textContent.replace(/,/g, "")])),
      chip: document.querySelector("[data-list-chip]")?.dataset.listChip ?? "",
      rows: rows.length, warnRows: rows.filter((r) => r.hasAttribute("data-warn")).length,
      shown: +document.querySelector(".screener-bleed").dataset.shown,
      count: document.querySelector(".tool-count").textContent.trim(),
      query: document.querySelector(".tool-search").value,
      none: !!tb.querySelector("[data-rows-none]"),
      names: rows.slice(0, 40).map((r) => r.querySelector(".row-name").textContent),
      sevenDay: rows.map((r) => r.querySelector('[data-col="change7dPct"]').textContent.trim()),
      toolsTop: Math.round(document.querySelector(".screener-tools").getBoundingClientRect().top),
      moving: document.getAnimations().filter((a) => tb.contains(a.effect?.target) && !a.effect.target.matches(".warn-dot")).length,
      overflowX: document.documentElement.scrollWidth - innerWidth,
    };
  });
  const type = async (p, text) => {
    await p.eval((v) => { const i = document.querySelector(".tool-search"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(i, v); i.dispatchEvent(new Event("input", { bubbles: true })); }, text);
    await sleep(300);
  };
  const all = shape.rows;
  await press(sc, '.tool-views [data-view="trading"]');
  let v = await tools(sc);
  check("screener view: Trading shows its six columns, keeps a sort that it shows, and moves nothing", v.view === "trading" && v.viewOn === "trading" && v.cols === "Subnet|Pool TAO|Buy 100 TAO|Sell 100 TAO|Flow 7 d|Sell supply|Chain buys" && v.sort === "subnet:asc" && v.moving === 0 && v.overflowX <= 0, JSON.stringify({ view: v.view, cols: v.cols, sort: v.sort, moving: v.moving }));
  await press(sc, "table.screener th:nth-child(8) .sort");
  await press(sc, '.tool-views [data-view="risk"]');
  v = await tools(sc);
  check("screener view: Risk shows its six columns, and the sort goes to its first when the sorted column is not in it", v.view === "risk" && v.cols === "Subnet|Times the gate bar|Owner share|Miner burn|Locked|Liquidation|Flags" && v.sort === "gateRatio:desc" && v.overflowX <= 0, JSON.stringify({ view: v.view, cols: v.cols, sort: v.sort }));
  const riskMarks = await sc.eval(() => {
    const probe = document.body.appendChild(document.createElement("i")); probe.style.color = "var(--down)"; const red = getComputedStyle(probe).color; probe.remove();
    const owner = [...document.querySelectorAll('table.screener tr[data-sn] td[data-col="ownerSharePct"] .mark i')];
    return {
      lines: [...new Set([...document.querySelectorAll('table.screener td[data-col="ownerSharePct"] .mark')].map((m) => m.querySelectorAll("u").length))].join(),
      redOnWarned: owner.filter((i) => i.closest("tr").hasAttribute("data-warn")).every((i) => getComputedStyle(i).backgroundColor === red),
      redElsewhere: owner.filter((i) => !i.closest("tr").hasAttribute("data-warn") && getComputedStyle(i).backgroundColor === red).length,
      gate: document.querySelectorAll('table.screener td[data-col="gateRatio"] .mark[data-mark="gate"] b').length,
      gateFigures: [...document.querySelectorAll('table.screener td[data-col="gateRatio"]')].filter((c) => c.textContent.trim() !== "-").length,
      hollow: [...document.querySelectorAll('table.screener td[data-col="gateRatio"] .mark b')].every((b) => b.hasAttribute("data-under") === (parseFloat(b.closest("td").textContent.replace(/,/g, "")) < 1)),
    };
  });
  check("screener marks, Risk: owner share has its two lines and is red only at the warning bound; every gate figure has its dot, hollow under the bar", riskMarks.lines === "2" && riskMarks.redOnWarned && riskMarks.redElsewhere === 0 && riskMarks.gate === riskMarks.gateFigures && riskMarks.hollow, JSON.stringify(riskMarks));
  await press(sc, '.tool-views [data-view="market"]');
  v = await tools(sc);
  check("screener view: back in Market the first order returns", v.view === "market" && v.sort === "poolTao:desc" && v.cols === "Subnet|Pool TAO|Price|7 d|30 d|From 90-day high|Locked", JSON.stringify({ view: v.view, cols: v.cols, sort: v.sort }));
  const marks = await sc.eval(() => {
    const tb = document.querySelector("table.screener");
    const vis = [...tb.querySelectorAll("tbody .mark")].filter((m) => m.getBoundingClientRect().width > 0);
    const ink = (name) => { const pr = document.body.appendChild(document.createElement("i")); pr.style.color = `var(${name})`; const c = getComputedStyle(pr).color; pr.remove(); return c; };
    const down = vis.map((m) => m.querySelector('i[data-side="down"]')).filter(Boolean);
    const up = vis.map((m) => m.querySelector('i[data-side="up"]')).filter(Boolean);
    const mid = (m) => { const b = m.closest(".mark").getBoundingClientRect(); return b.left + b.width / 2; };
    return {
      cols: [...new Set(vis.map((m) => m.closest("td").dataset.col))].join(),
      count: vis.length,
      misfit: vis.filter((m) => { const b = m.getBoundingClientRect(); const c = m.closest("td").getBoundingClientRect(); return Math.round(b.width) !== 96 || Math.round(b.height) !== 4 || b.left < c.left || b.right > c.right + 0.5 || [...m.querySelectorAll("i")].some((x) => { const r = x.getBoundingClientRect(); return r.left < b.left - 0.5 || r.right > b.right + 0.5; }); }).length,
      hidden: vis.filter((m) => m.getAttribute("aria-hidden") !== "true").length,
      conflicting: tb.querySelectorAll('[data-status="conflicting"] .mark').length,
      absent: [...tb.querySelectorAll("td[data-cell=fig]")].filter((c) => c.textContent.trim() === "-" && c.querySelector(".mark")).length,
      downLeft: down.every((i) => Math.abs(i.getBoundingClientRect().right - mid(i)) < 1) && down.every((i) => getComputedStyle(i).backgroundColor === ink("--down")),
      upRight: up.every((i) => Math.abs(i.getBoundingClientRect().left - mid(i)) < 1) && up.every((i) => getComputedStyle(i).backgroundColor === ink("--up")),
      sorted: [...new Set([...tb.querySelectorAll('td[data-sorted] .mark[data-mark="bar"] i')].map((i) => getComputedStyle(i).backgroundColor))].join() === ink("--ink"),
      rest: [...new Set([...tb.querySelectorAll('td[data-col="lockedPct"] .mark i')].map((i) => getComputedStyle(i).backgroundColor))].join() === ink("--ink-3"),
      rowH: Math.round(tb.querySelector("[data-sn]:nth-of-type(5)")?.getBoundingClientRect().height ?? 0),
    };
  });
  check("screener marks, Market: a 96px line under each figure but the price, inside its cell, none on an absent figure, hidden from a screen reader", marks.cols === "poolTao,change7dPct,change30dPct,drawdownPct,lockedPct" && marks.count > 300 && marks.misfit === 0 && marks.hidden === 0 && marks.conflicting === 0 && marks.absent === 0, JSON.stringify(marks));
  check("screener marks: a fall runs left of the middle in red, a rise right in green; the sorted column is in ink and the rest are quiet", marks.downLeft && marks.upRight && marks.sorted && marks.rest, JSON.stringify(marks));

  await press(sc, '.tool-filters [data-filter="no-warning"]');
  v = await tools(sc);
  check("screener filter: a test that is switched on leaves the rows that pass it, and the count says how many", v.filtersOn === "no-warning" && v.rows === v.counts["no-warning"] && v.shown === v.rows && v.warnRows === 0 && v.count === `${v.rows} of ${all} subnets` && v.moving === 0, JSON.stringify({ on: v.filtersOn, rows: v.rows, counts: v.counts, count: v.count }));
  await press(sc, '.tool-filters [data-filter="up-7d"]');
  v = await tools(sc);
  check("screener filter: two tests leave the rows that pass both", v.filtersOn === "no-warning,up-7d" && v.rows > 0 && v.rows <= v.counts["up-7d"] && v.warnRows === 0 && v.sevenDay.every((x) => x.startsWith("+")), JSON.stringify({ on: v.filtersOn, rows: v.rows }));
  await type(sc, "zzzzzz");
  v = await tools(sc);
  check("screener search: no match is a sentence with a way back, not an empty table", v.rows === 0 && v.none && v.count === `0 of ${all} subnets`, JSON.stringify({ rows: v.rows, none: v.none, count: v.count }));
  await press(sc, "[data-rows-none] button");
  v = await tools(sc);
  check("screener search: the way back clears the search and the filters", v.rows === all && v.filtersOn === "" && v.query === "" && !v.none, JSON.stringify({ rows: v.rows, on: v.filtersOn, query: v.query }));
  const word = v.names.map((n) => n.toLowerCase().match(/[a-z]{4,}/)?.[0]).find(Boolean);
  await type(sc, word.slice(0, 4).toUpperCase());
  v = await tools(sc);
  check("screener search: a part of a name finds its subnets, in any case", v.rows > 0 && v.rows < all && v.names.every((n) => n.toLowerCase().includes(word.slice(0, 4))), JSON.stringify({ word, rows: v.rows }));
  await sc.eval(() => scrollTo(0, document.querySelector("table.screener").getBoundingClientRect().top + scrollY + 60));
  await type(sc, "");
  await sc.eval(() => scrollTo(0, document.querySelector("table.screener").getBoundingClientRect().top + scrollY + 1800));
  await sleep(200);
  v = await tools(sc);
  check("screener tools: they stay at the top of the screen while the rows scroll", v.toolsTop === 0 && v.rows === all, JSON.stringify({ toolsTop: v.toolsTop }));

  // open row: two rows in turn, by mouse, then the keyboard
  // Two rows that hold figures: on the test board the first rows are the worst cases.
  const [a, b] = await sc.eval(() => [...document.querySelectorAll('table.screener [data-sn][data-status="ok"]')].slice(0, 2).map((r) => r.dataset.sn));
  await press(sc, `table.screener [data-sn="${a}"] td:nth-child(3)`);
  t = await table(sc);
  check("screener row: a press anywhere on a row opens its panel", t.open === a && t.source === "visitor" && t.panels.join() === a && t.expanded.join() === a, JSON.stringify(t));
  const figs = await sc.eval(() => { const p = document.querySelector("[data-panel]"); return { figures: p.querySelectorAll("[data-figure]").length, flags: p.querySelectorAll("[data-flag]").length, text: p.textContent }; });
  check("screener row: the panel gives every figure with its block, and the flags", figs.figures >= 29 && figs.flags === 9 && /block [\d,]+/.test(figs.text) && !/undefined|NaN|null/.test(figs.text), `${figs.figures} figures, ${figs.flags} flags`);
  await press(sc, `table.screener [data-sn="${b}"] td:nth-child(3)`);
  t = await table(sc);
  check("screener row: a second row replaces the first, one panel at a time", t.open === b && t.panels.join() === b && t.expanded.join() === b, JSON.stringify(t));
  await sc.eval((n) => document.querySelector(`table.screener [data-sn="${n}"] .row-open`).focus(), b);
  await key(sc, "Enter", 13);
  t = await table(sc);
  check("screener row, keyboard: Enter on the open row's control closes it", t.open === "" && t.panels.length === 0 && t.expanded.length === 0, JSON.stringify(t));
  await key(sc, " ", 32);
  t = await table(sc);
  check("screener row, keyboard: Space opens it again", t.open === b && t.panels.join() === b, JSON.stringify(t));
  // the shortlists (README, "State machines": shortlist entry)
  const lists = (p) => p.eval(() => {
    const s = document.querySelector(".shortlists");
    return {
      open: s.dataset.open,
      lists: [...s.querySelectorAll("[data-list]")].map((l) => ({ id: l.dataset.list, pass: +l.dataset.pass, shown: l.querySelectorAll(".short-entry").length, empty: !!l.querySelector("[data-list-empty]"), all: l.hasAttribute("data-all") })),
      expanded: [...s.querySelectorAll('.short-entry[aria-expanded="true"]')].map((x) => x.dataset.entry),
      why: [...s.querySelectorAll("[data-why]")].map((w) => ({ n: w.dataset.why, items: w.querySelectorAll("[data-standout]").length, href: w.querySelector("a").getAttribute("href"), text: w.textContent })),
      tops: [...s.querySelectorAll("[data-list] > div")].map((d) => Math.round(d.getBoundingClientRect().top)),
      moving: document.getAnimations().filter((a) => s.contains(a.effect?.target)).length,
      wide: [...s.querySelectorAll("*")].filter((x) => x.getBoundingClientRect().right > innerWidth + 1).length,
      minH: Math.min(...[...s.querySelectorAll(".short-entry")].map((x) => Math.round(x.getBoundingClientRect().height))),
      overflowX: document.documentElement.scrollWidth - innerWidth,
    };
  });
  let sl = await lists(sc);
  check("shortlists 1,600px: four lists that start level, each with its first 4 passing subnets or a sentence", sl.lists.map((l) => l.id).join() === "beating,turning,gate,locked" && sl.lists.every((l) => (l.pass ? l.shown === Math.min(l.pass, 4) && !l.empty : l.shown === 0 && l.empty)) && new Set(sl.tops).size === 1 && sl.open === "" && sl.why.length === 0, JSON.stringify(sl.lists));
  // the owner share warning: red words and the dot on the row, and the subnet in no shortlist
  const warned = (p) => p.eval(() => {
    const probe = document.body.appendChild(document.createElement("i"));
    probe.style.color = "var(--down)";
    const red = getComputedStyle(probe).color;
    probe.remove();
    const rows = [...document.querySelectorAll("table.screener tr[data-warn]")];
    const on = (n) => !!document.querySelector(`table.screener tr[data-sn="${n}"][data-warn]`);
    return {
      rows: rows.length,
      said: rows.every((r) => { const w = r.querySelector(".row-warn"); const b = w?.getBoundingClientRect(); return w && /^owner takes [\d.,]+%$/.test(w.textContent) && getComputedStyle(w).color === red && b.width > 0 && b.right <= innerWidth + 1; }),
      dots: rows.every((r) => { const d = r.querySelector(".row-title .warn-dot"); const b = d?.getBoundingClientRect(); return d && /^Warning: owner takes/.test(d.getAttribute("aria-label")) && getComputedStyle(d).backgroundColor === red && Math.round(b.width) === 7 && b.left >= 0 && b.right <= innerWidth; }),
      stray: document.querySelectorAll("table.screener tr:not([data-warn]) .row-warn, table.screener tr:not([data-warn]) .warn-dot").length,
      entries: [...document.querySelectorAll(".short-entry")].filter((e) => on(e.dataset.entry.split(":")[1])).length,
      leftOut: Number(document.querySelector("[data-left-out]")?.dataset.leftOut),
      legend: document.querySelectorAll("[data-warn-legend]").length,
    };
  });
  const w16 = await warned(sc);
  if (w16.rows) check("screener warning 1,600px: an owner share of 33% or more is red words and a dot on its row and on no other, the subnet is in no shortlist, and the page says so", w16.said && w16.dots && w16.stray === 0 && w16.entries === 0 && w16.leftOut === w16.rows && w16.legend === 1, JSON.stringify(w16));
  else console.log("NOTE no subnet's owner takes 33% on this board: the warning checks are not run");
  const full = sl.lists.find((l) => l.pass > 4) ?? sl.lists.find((l) => l.pass > 1);
  if (full) {
    const [e1, e2] = await sc.eval((id) => [...document.querySelectorAll(`[data-list="${id}"] .short-entry`)].slice(0, 2).map((x) => x.dataset.entry), full.id);
    await press(sc, `[data-entry="${e1}"]`);
    sl = await lists(sc);
    const n1 = e1.split(":")[1];
    check("shortlist entry: a press opens what stands out about that subnet, with no motion", sl.open === e1 && sl.expanded.join() === e1 && sl.why.length === 1 && sl.why[0].n === n1 && sl.why[0].items >= 1 && sl.why[0].href === `#sn-${n1}` && !/undefined|NaN|null/.test(sl.why[0].text) && sl.moving === 0, JSON.stringify({ open: sl.open, why: sl.why.map((w) => [w.n, w.items, w.href]), moving: sl.moving }));
    await press(sc, `[data-entry="${e2}"]`);
    sl = await lists(sc);
    check("shortlist entry: a second entry replaces the first, one at a time", sl.open === e2 && sl.expanded.join() === e2 && sl.why.length === 1, JSON.stringify({ open: sl.open, expanded: sl.expanded }));
    await sc.eval((e) => document.querySelector(`[data-entry="${e}"]`).focus(), e2);
    await key(sc, "Enter", 13);
    sl = await lists(sc);
    check("shortlist entry, keyboard: Enter on the open entry closes it", sl.open === "" && sl.expanded.length === 0 && sl.why.length === 0, JSON.stringify({ open: sl.open }));
    if (full.pass > 4) {
      await press(sc, `[data-list="${full.id}"] .count button`);
      sl = await lists(sc);
      const now = sl.lists.find((l) => l.id === full.id);
      const last = await sc.eval((id) => [...document.querySelectorAll(`[data-list="${id}"] .short-entry`)].at(-1).dataset.entry, full.id);
      await press(sc, `[data-entry="${last}"]`);
      const opened = (await lists(sc)).open;
      await press(sc, `[data-list="${full.id}"] .count button`);
      sl = await lists(sc);
      check("shortlist: the whole list on request, and the first 4 again with no entry left open", now.all && now.shown === full.pass && opened === last && sl.lists.find((l) => l.id === full.id).shown === 4 && sl.open === "", JSON.stringify({ shown: now.shown, pass: full.pass, opened, open: sl.open }));
    }
    // the list as a filter of the table
    await press(sc, `[data-list-filter="${full.id}"]`);
    let lf = await sc.eval((id) => ({
      rows: document.querySelectorAll("table.screener [data-sn]").length, chip: document.querySelector("[data-list-chip]")?.dataset.listChip ?? "",
      pressed: document.querySelector(`[data-list-filter="${id}"]`).getAttribute("aria-pressed"), label: document.querySelector(`[data-list-filter="${id}"]`).textContent.trim(),
      inList: [...document.querySelectorAll("table.screener [data-sn]")].every((r) => !r.hasAttribute("data-warn")),
      top: Math.round(document.querySelector(".screener-section").getBoundingClientRect().top), section: document.querySelector(".screener-section").dataset.listFilter,
    }), full.id);
    check("shortlist filter: the table shows the list's subnets, says so in a chip, and comes into view", lf.rows === full.pass && lf.chip === full.id && lf.section === full.id && lf.pressed === "true" && lf.label === "Remove the table filter" && lf.inList && lf.top >= 0 && lf.top < 200, JSON.stringify({ ...lf, pass: full.pass }));
    await press(sc, "[data-list-chip]");
    lf = await sc.eval((id) => ({ rows: document.querySelectorAll("table.screener [data-sn]").length, chip: !!document.querySelector("[data-list-chip]"), pressed: document.querySelector(`[data-list-filter="${id}"]`).getAttribute("aria-pressed") }), full.id);
    check("shortlist filter: the chip removes it", lf.rows === shape.rows && !lf.chip && lf.pressed === "false", JSON.stringify(lf));
    const bars = await sc.eval((id) => { const fills = [...document.querySelectorAll(`[data-list="${id}"] .short-entry .fill`)].map((f) => f.getBoundingClientRect().width / f.parentElement.getBoundingClientRect().width); return { first: fills[0], falling: fills.every((w, i) => i === 0 || w <= fills[i - 1] + 0.001), inside: fills.every((w) => w >= 0 && w <= 1.001) }; }, full.id);
    check("shortlist entry: its fill is its figure against the list's first, which is full", Math.abs(bars.first - 1) < 0.01 && bars.falling && bars.inside, JSON.stringify(bars));
    await press(sc, `[data-entry="${e1}"]`);
    await sc.eval(() => document.querySelector("[data-why] a").click());
    await sleep(500);
    t = await table(sc);
    check("shortlist entry: its link opens that subnet's row in the table", t.open === n1 && t.source === "link" && t.panels.join() === n1, JSON.stringify(t));
  } else {
    console.log("NOTE no shortlist holds two subnets on this board: the entry checks are not run");
  }
  check("screener 1,600px: no page errors", sc.consoleErrors.length === 0, JSON.stringify(sc.consoleErrors));

  // deep link, on a full load: the row that is last in the first order, so the page must move to it
  const far = await sc.eval(() => { const pools = [...document.querySelectorAll("table.screener [data-sn]")]; return pools[Math.floor(pools.length * 0.6)].dataset.sn; });
  await sc.goto(`${base}/screener#sn-${far}`, { settleMs: 2000 });
  t = await table(sc);
  const linkRow = await sc.eval((n) => { const r = document.querySelector(`table.screener [data-sn="${n}"]`).getBoundingClientRect(); const bar = document.querySelector(".screener-tools").getBoundingClientRect(); return { top: Math.round(r.top), bar: Math.round(bar.bottom), onScreen: r.top >= bar.bottom - 1 && r.top < innerHeight }; }, far);
  check(`screener deep link /screener#sn-${far}: the row is open and on screen, clear of the tools`, t.open === far && t.source === "link" && t.panels.join() === far && linkRow.onScreen, JSON.stringify({ ...t, linkRow }));
  const other = t.first.find((n) => n !== far);
  await press(sc, `table.screener [data-sn="${other}"] td:nth-child(3)`);
  t = await table(sc);
  check("screener deep link: a row the visitor opens wins over the link", t.open === other && t.source === "visitor", JSON.stringify(t));

  // the test board of scripts/mock-store.mjs: states the live board seldom holds
  if (shape.testBoard) {
    await sc.goto(base + "/screener", { settleMs: 2000 });
    // the three logos of the mock store: a PNG, an SVG, and an SVG with script
    const [pngLogo, svgLogo] = TEST_LOGOS;
    const part = (row) => row.content_hash.slice(0, 16);
    const lg = await sc.eval(async (q) => {
      const tile = (n) => document.querySelector(`table.screener [data-sn="${n}"] .sn-logo`);
      const img = (n) => tile(n).querySelector("img");
      for (const n of [q.png, q.svg]) tile(n).scrollIntoView({ block: "center" });
      await new Promise((r) => setTimeout(r, 1200));
      const head = async (path) => { const r = await fetch(path); return { status: r.status, type: r.headers.get("content-type"), csp: r.headers.get("content-security-policy"), cache: r.headers.get("cache-control"), sniff: r.headers.get("x-content-type-options"), bytes: (await r.arrayBuffer()).byteLength }; };
      return {
        png: { kind: tile(q.png).dataset.logo, src: img(q.png).currentSrc.replace(location.origin, ""), w: img(q.png).naturalWidth },
        svg: { kind: tile(q.svg).dataset.logo, src: img(q.svg).currentSrc.replace(location.origin, ""), w: img(q.svg).naturalWidth },
        bad: tile(q.bad).dataset.logo,
        others: [...document.querySelectorAll("table.screener .sn-logo")].filter((x) => x.dataset.logo !== "none").length,
        served: await head(`/logos/${q.svg}/${q.svgPart}`),
        refused: await head(`/logos/${q.bad}/${q.badPart}`),
        wrongHash: await head(`/logos/${q.png}/${"0".repeat(16)}`),
        resized: await head(`/_next/image?url=${encodeURIComponent(`/logos/${q.png}/${q.pngPart}`)}&w=48&q=75`),
        notALogo: await head(`/_next/image?url=${encodeURIComponent("/icon.svg")}&w=48&q=75`),
        title: document.title,
      };
    }, { png: pngLogo.netuid, svg: svgLogo.netuid, bad: BAD_LOGO.netuid, pngPart: part(pngLogo), svgPart: part(svgLogo), badPart: part(BAD_LOGO) });
    check("logos, test board: the PNG is shown resized by this site, the SVG as stored, and every other subnet has its letter", lg.png.kind === "image" && lg.png.src.startsWith("/_next/image?url=%2Flogos%2F3%2F") && lg.png.w > 0 && lg.svg.kind === "svg" && lg.svg.src === `/logos/${svgLogo.netuid}/${part(svgLogo)}` && lg.svg.w > 0 && lg.bad === "none" && lg.others === 2, JSON.stringify(lg));
    check("logos, test board: a logo is served with a policy that runs nothing, for a year; an SVG with script, a wrong hash and a file that is no logo are refused", lg.served.status === 200 && lg.served.type === "image/svg+xml" && lg.served.csp === "default-src 'none'; style-src 'unsafe-inline'; sandbox" && lg.served.sniff === "nosniff" && /immutable/.test(lg.served.cache) && lg.refused.status === 404 && lg.refused.bytes === 0 && lg.wrongHash.status === 404 && lg.resized.status === 200 && lg.resized.type !== "image/svg+xml" && lg.notALogo.status === 400 && !lg.title.includes("run"), JSON.stringify(lg));
    const tb = await sc.eval(() => {
      const cells = (n) => [...document.querySelectorAll(`table.screener [data-sn="${n}"] [data-cell=fig]`)].map((c) => c.textContent.trim());
      const row = (n) => document.querySelector(`table.screener [data-sn="${n}"]`);
      return {
        age: document.querySelector("[data-age]").dataset.age,
        changes: document.querySelector("[data-changes]").dataset.changes,
        entries: [...document.querySelectorAll(".changes a")].map((x) => x.getAttribute("href")),
        lines: document.querySelectorAll(".changes [data-change]").length,
        warnFirst: (() => { const g = [...document.querySelectorAll(".changes li")].map((li) => !!li.querySelector("[data-warn]")); return g.lastIndexOf(true) < (g.indexOf(false) === -1 ? g.length : g.indexOf(false)); })(),
        tableW: document.querySelector("table.screener").getBoundingClientRect().width,
        conflicting: cells(1), conflictNote: row(1).querySelector(".row-note")?.textContent,
        chainOnly: cells(2), chainNote: row(2).querySelector(".row-note")?.textContent,
        reasons: cells(7), unnamed: row(8).querySelector(".row-name").textContent,
        blank: [13, 14].map((n) => row(n).querySelector(".row-name").textContent),
        markup: row(12).querySelectorAll(".row-name *").length, oneLine: row(18).getBoundingClientRect().height === row(10).getBoundingClientRect().height,
        longNameW: row(3).querySelector("td").getBoundingClientRect().width,
      };
    });
    check("test board: the stale label shows on a 7 hour old pass", tb.age === "stale", tb.age);
    check("test board: 20 changes in one entry per subnet, the warned first, each a link to its row", tb.changes === "listed" && tb.lines === 20 && tb.entries.length === new Set(tb.entries).size && tb.entries.length < 20 && tb.warnFirst && tb.entries.every((h) => /^#sn-\d+$/.test(h)), JSON.stringify({ lines: tb.lines, entries: tb.entries }));
    check("test board: a conflicting row shows no figure and says why", tb.conflicting.length === 16 && tb.conflicting.every((c) => c === "-") && /disagree/.test(tb.conflictNote ?? ""), JSON.stringify(tb.conflicting));
    check("test board: a chain-only row keeps its chain figures and marks the rest absent", /only/.test(tb.chainNote ?? "") && tb.chainOnly[0] !== "-" && tb.chainOnly.includes("-"), JSON.stringify(tb.chainOnly));
    check("test board: an absent figure is a dash, never a zero or an empty cell", tb.reasons.filter((c) => c === "-").length >= 8 && tb.reasons.every((c) => c !== ""), JSON.stringify(tb.reasons));
    check("test board: a subnet with no name or a blank one is labelled, and a long name does not widen its column", tb.unnamed === "unnamed" && tb.blank.join() === "unnamed,unnamed" && tb.longNameW < 0.42 * tb.tableW, `${tb.unnamed}, ${tb.blank}, ${Math.round(tb.longNameW)}px of ${Math.round(tb.tableW)}px`);
    check("test board: a name from the chain is text on one line, never markup", tb.markup === 0 && tb.oneLine, `${tb.markup} elements, one line ${tb.oneLine}`);
    await press(sc, 'table.screener [data-sn="3"] td:nth-child(3)');
    const whole = await sc.eval(() => { const n = document.querySelector('table.screener [data-sn="3"] .row-name'); return { cut: n.scrollWidth > n.clientWidth + 1, title: n.title.length, w: Math.round(n.closest("td").getBoundingClientRect().width) }; });
    check("test board: the open row shows a long name whole, in the same column width", !whole.cut && whole.title > 90 && Math.abs(whole.w - tb.longNameW) < 1, JSON.stringify(whole));
    await press(sc, 'table.screener [data-sn="1"] td:nth-child(3)');
    const conflictPanel = await sc.eval(() => { const p = document.querySelector('[data-panel="1"]'); return { figures: p.querySelectorAll("[data-figure]").length, text: p.textContent.trim() }; });
    check("test board: the conflicting row's panel holds the reason and no figure", conflictPanel.figures === 0 && /disagree/.test(conflictPanel.text), JSON.stringify(conflictPanel));
    await press(sc, 'table.screener [data-sn="7"] td:nth-child(3)');
    const absent = await sc.eval(() => [...document.querySelectorAll('[data-panel="7"] [data-figure][data-absent]')].map((f) => ({ figure: f.dataset.figure, value: f.querySelector("dd > span").textContent.trim(), why: f.querySelector("dd > span + span").textContent.trim() })));
    const whys = new Set(absent.map((f) => f.why));
    check("test board: each absent figure in the panel states its reason in words", absent.length >= 12 && absent.every((f) => f.value === "-" && f.why.length > 10 && !/-(short|gap|new|missing|inactive|small)\b/.test(f.why)) && whys.size >= 6, `${absent.length} absent, ${whys.size} distinct reasons`);
    await sc.eval(() => document.querySelector(".changes a").click());
    await sleep(500);
    t = await table(sc);
    check("test board: a change entry opens its row", t.open === tb.entries[0].slice(4) && t.source === "link", JSON.stringify(t));
  } else {
    console.log(`NOTE ${base} does not serve the test board: conflicting, absent and change-entry checks not run (scripts/mock-store.mjs)`);
  }
  await sc.close();

  // phone: a list, an order control, a panel under the tapped row
  const sp = await browser.newPage({ width: 390, height: 844, dsf: 2, mobile: true });
  await sp.goto(base + "/screener", { settleMs: 2000 });
  const list = await sp.eval(() => {
    const row = document.querySelector("table.screener [data-sn]");
    const shown = [...row.querySelectorAll("td")].filter((c) => getComputedStyle(c).display !== "none");
    return {
      // The header row stays for assistive technology, clipped to a point.
      head: Math.round(document.querySelector("table.screener thead").getBoundingClientRect().width),
      order: getComputedStyle(document.querySelector(".screener-order")).display,
      shown: shown.map((c) => c.dataset.col ?? c.dataset.cell),
      // The marks are for a column of figures: a list row has none.
      marks: [...document.querySelectorAll("table.screener .mark")].filter((m) => m.getBoundingClientRect().width > 0).length,
      views: getComputedStyle(document.querySelector(".tool-views")).display,
      search: Math.round(document.querySelector(".tool-search").getBoundingClientRect().height),
      searchFont: parseFloat(getComputedStyle(document.querySelector(".tool-search")).fontSize),
      chipH: Math.min(...[...document.querySelectorAll(".tool-chip")].map((c) => Math.round(c.getBoundingClientRect().height))),
      rowH: Math.round(row.getBoundingClientRect().height),
      wide: [...document.querySelectorAll("table.screener [data-sn]")].filter((r) => r.getBoundingClientRect().right > innerWidth + 1).length,
      overflowX: document.documentElement.scrollWidth - innerWidth,
    };
  });
  check("screener 390px: a list of subnet, 7 day change and flags, with an order control", list.head <= 1 && list.order !== "none" && list.shown.join() === "subnet,change7dPct,flags" && list.marks === 0 && list.rowH >= 44 && list.wide === 0 && list.overflowX <= 0, JSON.stringify(list));
  check("screener 390px: a search and the tests as 44px targets, no view control, no zoom on focus", list.views === "none" && list.search >= 44 && list.searchFont >= 16 && list.chipH >= 44 && list.overflowX <= 0, JSON.stringify({ views: list.views, search: list.search, searchFont: list.searchFont, chipH: list.chipH }));
  await sp.eval(() => document.querySelector('.tool-filters [data-filter="no-warning"]').click());
  await sleep(300);
  const pf = await sp.eval(() => ({ rows: document.querySelectorAll("table.screener [data-sn]").length, warn: document.querySelectorAll("table.screener tr[data-warn]").length, n: +document.querySelector('.tool-filters [data-filter="no-warning"] .num').textContent, overflowX: document.documentElement.scrollWidth - innerWidth }));
  check("screener 390px: a test filters the list, inside the screen", pf.rows === pf.n && pf.warn === 0 && pf.overflowX <= 0, JSON.stringify(pf));
  await sp.eval(() => document.querySelector('.tool-filters [data-filter="no-warning"]').click());
  await sleep(300);
  await sp.eval(() => { const s = document.querySelector("#screener-order"); const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set; set.call(s, "lockedPct"); s.dispatchEvent(new Event("change", { bubbles: true })); });
  await sleep(300);
  t = await table(sp);
  check("screener 390px: the order control sorts the list", t.sort === "lockedPct:desc", JSON.stringify(t));
  const tapped = t.first[1];
  await sp.eval((n) => document.querySelector(`table.screener [data-sn="${n}"] .row-open`).click(), tapped);
  await sleep(400);
  t = await table(sp);
  const panel = await sp.eval(() => { const p = document.querySelector("[data-panel]"); const b = p.getBoundingClientRect(); const wide = [...p.querySelectorAll("*")].filter((x) => x.getBoundingClientRect().right > innerWidth + 1).length; return { left: Math.round(b.left), right: Math.round(b.right), wide, figures: p.querySelectorAll("[data-figure]").length }; });
  check("screener 390px: a tapped row opens its panel inside the screen", t.open === tapped && panel.left >= 0 && panel.right <= 390 && panel.wide === 0 && t.overflowX <= 0, JSON.stringify({ ...t, panel }));
  const w390 = await warned(sp);
  if (w390.rows) check("screener warning 390px: a warned row keeps its warning and its dot in the list, inside the screen", w390.said && w390.dots && w390.stray === 0 && w390.entries === 0 && w390.legend === 1, JSON.stringify(w390));
  const firstEntry = await sp.eval(() => document.querySelector(".short-entry")?.dataset.entry ?? null);
  if (firstEntry) {
    await sp.eval((e) => document.querySelector(`[data-entry="${e}"]`).click(), firstEntry);
    await sleep(300);
    const ph = await lists(sp);
    check("shortlists 390px: one list under the other, an open entry inside the screen, 44px targets", new Set(ph.tops).size === ph.tops.length && ph.open === firstEntry && ph.why.length === 1 && ph.wide === 0 && ph.minH >= 44 && ph.overflowX <= 0, JSON.stringify({ open: ph.open, wide: ph.wide, minH: ph.minH, overflowX: ph.overflowX }));
  }
  // Six labels in one bar: whole, on one line, apart from each other, at every phone width.
  const readBar = (p) => p.eval(() => {
    const tabs = [...document.querySelectorAll('nav[aria-label="Pages"] a')].map((x) => {
      const b = x.getBoundingClientRect();
      const r = document.createRange(); r.selectNode(x.querySelector("span").firstChild); const tx = r.getBoundingClientRect();
      return { label: x.textContent.trim(), w: Math.round(b.width), h: Math.round(b.height), left: tx.left, right: tx.right, whole: tx.left >= b.left - 0.5 && tx.right <= b.right + 0.5 && tx.height < 24 };
    });
    return { labels: tabs.map((x) => x.label).join(), whole: tabs.every((x) => x.whole), gap: Math.round(Math.min(...tabs.slice(1).map((x, i) => x.left - tabs[i].right))), minW: Math.min(...tabs.map((x) => x.w)), minH: Math.min(...tabs.map((x) => x.h)), font: getComputedStyle(tabs[0] ? document.querySelector('nav[aria-label="Pages"] a') : document.body).fontSize };
  });
  const barOk = (b) => b.labels === "Home,Screener,Mining,Fleet,Network,Upgrades" && b.whole && b.gap >= 4 && b.minW >= 44 && b.minH >= 44;
  let bar = await readBar(sp);
  check("phone bottom bar, 390px: six pages, every label whole and apart, 44px targets", barOk(bar), JSON.stringify(bar));
  for (const width of [360, 320]) {
    await sp.setViewport({ width, height: 740, dsf: 2, mobile: true });
    await sleep(300);
    bar = await readBar(sp);
    const fit = await sp.eval(() => document.documentElement.scrollWidth - innerWidth);
    check(`phone bottom bar, ${width}px: every label whole and apart, 44px targets, no sideways page scroll`, barOk(bar) && fit <= 0, JSON.stringify({ ...bar, overflowX: fit }));
  }
  check("screener 390px: no page errors", sp.consoleErrors.length === 0, JSON.stringify(sp.consoleErrors));
  await sp.close();

  // the narrowest width with the top nav: five links and the block readout share one row
  const st = await browser.newPage({ width: 768, height: 900 });
  await st.goto(base + "/screener", { settleMs: 1500 });
  const head = await st.eval(() => ({ clockH: Math.round(document.querySelector("header [data-clock]").getBoundingClientRect().height), nav: getComputedStyle(document.querySelector('nav[aria-label="Main"]')).display, overflowX: document.documentElement.scrollWidth - innerWidth }));
  check("tablet 768px: the header is one row with the top nav, no sideways page scroll", head.clockH < 30 && head.nav !== "none" && head.overflowX <= 0, JSON.stringify(head));
  await st.close();

  // reduced motion: the finished state at once
  const sr = await browser.newPage({ width: 1280, height: 900, reducedMotion: true });
  await sr.goto(base + "/screener", { settleMs: 1500 });
  await press(sr, "table.screener [data-sn] td:nth-child(3)");
  const still = await sr.eval(() => ({
    entries: [...document.querySelectorAll(".changes li")].filter((x) => getComputedStyle(x).animationName !== "none" || getComputedStyle(x).opacity !== "1").length,
    panel: [...document.querySelectorAll("[data-panel] > td > *")].every((x) => parseFloat(getComputedStyle(x).transitionDuration) < 0.001 && getComputedStyle(x).opacity === "1"),
    running: document.getAnimations().length,
  }));
  check("screener, reduced motion: the change list and the panel are in their finished state", still.entries === 0 && still.panel && still.running === 0, JSON.stringify(still));
  await sr.close();

  // ---- the warning dot on every page (DESIGN.md, "The warning dot") ----
  // The screener says which subnets carry the warning; each other page must dot those names and no other.
  const wd = await browser.newPage({ width: 1280, height: 900 });
  await wd.goto(base + "/screener", { settleMs: 1500 });
  const warnedSet = await wd.eval(() => [...document.querySelectorAll("table.screener tr[data-warn]")].map((r) => r.dataset.sn));
  const dotsOn = (p, set) => p.eval((set) => {
    const probe = document.body.appendChild(document.createElement("i"));
    probe.style.color = "var(--down)";
    const red = getComputedStyle(probe).color;
    probe.remove();
    const dots = [...document.querySelectorAll("[data-warn-dot]")];
    // A table row states its netuid: its name has a dot exactly when the screener warns of it.
    const rows = [...document.querySelectorAll('tbody tr[id^="sn"]')].filter((r) => r.getBoundingClientRect().height > 0);
    return {
      dots: dots.length,
      legend: document.querySelectorAll("[data-warn-legend]").length,
      rows: rows.length,
      wrongRows: rows.filter((r) => !!r.querySelector("[data-warn-dot]") !== set.includes(r.id.replace(/\D/g, ""))).length,
      bad: dots.filter((d) => { const b = d.getBoundingClientRect(); return !/^Warning: owner takes [\d.,]+% of emission$/.test(d.getAttribute("aria-label")) || getComputedStyle(d).backgroundColor !== red || (b.width > 0 && (Math.round(b.width) !== 7 || b.left < 0 || b.right > innerWidth)); }).length,
      // The pulse: a ring on transform and opacity only; the dot itself does not move.
      pulse: dots.length === 0 || document.getAnimations().filter((a) => a.effect?.target?.matches?.(".warn-dot")).every((a) => a.effect.pseudoElement === "::after" && a.animationName === "warn-ping" && a.effect.getKeyframes().every((k) => Object.keys(k).filter((x) => !["offset", "easing", "composite", "computedOffset"].includes(x)).sort().join() === "opacity,transform")),
      overflowX: document.documentElement.scrollWidth - innerWidth,
    };
  }, set);
  if (warnedSet.length) {
    for (const [path, mobile] of [["/fleet", false], ["/mining", false], ["/network", false], ["/", false], ["/fleet", true], ["/mining", true], ["/network", true], ["/", true]]) {
      await wd.setViewport(mobile ? { width: 390, height: 844, dsf: 2, mobile: true } : { width: 1280, height: 900 });
      await wd.goto(base + path, { settleMs: 1500 });
      const r = await dotsOn(wd, warnedSet);
      check(`warning dot ${path} ${mobile ? "390px" : "1,280px"}: a dot after each warned name and no other, in the screen, with the legend when a dot shows`, r.wrongRows === 0 && r.bad === 0 && r.pulse && r.legend === (r.dots ? 1 : 0) && r.overflowX <= 0, JSON.stringify(r));
    }
  }
  await wd.close();

  // ---- security policy (src/lib/security-headers.ts) ----
  // The site's own pages must not trip the policy, and markup that reaches the
  // page must not turn into code. `example.invalid` never resolves.
  const sec = await browser.newPage({ width: 1280, height: 900 });
  await sec.send("Page.addScriptToEvaluateOnNewDocument", { source: `window.__csp=[];document.addEventListener("securitypolicyviolation",(e)=>window.__csp.push(e.effectiveDirective+" "+(e.blockedURI||"inline")));` });
  await sec.goto(base + "/", { settleMs: 2500 });
  for (const path of ["/screener", "/fleet", "/mining", "/network", "/upgrades", "/"]) {
    await sec.eval((p) => [...document.querySelectorAll("a")].find((a) => a.getAttribute("href") === p)?.click(), path);
    await sleep(1500);
    await sec.eval(async () => { for (const b of document.querySelectorAll("[role=tab],[role=radio],button")) { b.click(); await new Promise((r) => setTimeout(r, 40)); } });
  }
  const own = await sec.eval(() => ({ at: location.pathname, v: window.__csp, flight: document.documentElement.dataset.flight, canvas: !!document.querySelector("canvas") }));
  check("policy: every page by client navigation, every control, no violation", own.at === "/" && own.v.length === 0, JSON.stringify(own.v));
  check("policy: the home field still draws", !!own.flight && own.canvas, JSON.stringify(own));

  const hostile = await sec.eval(async () => {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const tried = (fn) => { try { fn(); return "written"; } catch (e) { return "refused: " + e.name; } };
    window.__csp.length = 0;
    const host = document.createElement("div");
    document.body.appendChild(host);
    const markup = [
      '<img src="/no-such.png" onerror="window.__ran_img=1">',
      '<svg onload="window.__ran_svg=1"></svg>',
      '<iframe srcdoc="<script>parent.__ran_srcdoc=1</scr' + 'ipt>"></iframe>',
      '<iframe src="javascript:parent.__ran_frame=1"></iframe>',
      '<a id="hostile-link" href="javascript:window.__ran_link=1">x</a>',
    ].join("");
    // The write a markup sink would make. Spelled this way because the lint rule bans the plain form.
    const html = tried(() => { host["inner" + "HTML"] = markup; });
    await wait(500);
    document.getElementById("hostile-link")?.click();
    const text = tried(() => { const s = document.createElement("script"); s.textContent = "window.__ran_text=1"; document.head.appendChild(s); });
    const src = tried(() => { const s = document.createElement("script"); s.src = "https://example.invalid/x.js"; document.head.appendChild(s); });
    const evaled = tried(() => (0, eval)("window.__ran_eval=1"));
    let sent = "sent";
    try { await fetch("https://example.invalid/x", { mode: "no-cors" }); } catch (e) { sent = "refused: " + e.name; }
    new Image().src = "https://example.invalid/beacon.png";
    await wait(700);
    host.remove();
    return {
      trustedTypes: !!window.trustedTypes?.defaultPolicy,
      ran: Object.keys(window).filter((k) => k.startsWith("__ran")),
      html, text, src, evaled, sent,
      blocked: [...new Set(window.__csp.map((v) => v.split(" ")[0]))],
    };
  });
  const detail = JSON.stringify(hostile);
  check("policy: no inline handler, script text, eval or outside script runs", hostile.ran.every((k) => !["__ran_img", "__ran_svg", "__ran_text", "__ran_eval"].includes(k)) && hostile.evaled.startsWith("refused"), detail);
  check("policy: no request leaves for another origin", hostile.sent.startsWith("refused") && hostile.blocked.includes("img-src"), detail);
  // Trusted Types closes the markup sink itself. A browser without it keeps the checks above.
  if (hostile.trustedTypes) {
    check("policy: a markup string, a script text and an outside script URL are refused at the sink", hostile.ran.length === 0 && [hostile.html, hostile.text, hostile.src].every((r) => r.startsWith("refused")), detail);
  } else {
    console.log("NOTE this browser has no Trusted Types: `javascript:` and inline-document frames in written markup are not covered " + detail);
  }
  await sec.close();
} finally {
  await browser.close();
}
console.log(bad ? `${bad} FAILED` : "all browser checks pass");
process.exit(bad ? 1 : 0);
