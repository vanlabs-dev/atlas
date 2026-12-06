import { test } from "node:test";
import assert from "node:assert/strict";
import { join } from "node:path";
import contract from "../../sitedata/allowlist.json" with { type: "json" };
import { FIXTURES, parseArgs } from "../scripts/export-args.ts";
import { PUBLIC_SIGNAL_CLASSES } from "../src/data/fields.ts";

// Composition, pick, rounding, binning and the read-only and no-age-limit
// rules are tested in sitedata/tests (change: supabase-data-layer).

test("composer signal classes match the site's", () => {
  assert.deepEqual([...contract.signal_classes].sort(), [...PUBLIC_SIGNAL_CLASSES].sort());
});

test("the ssh target has no built-in default", () => {
  assert.throws(() => parseArgs([], {}), /ATLAS_PI_TARGET/);
  assert.equal(parseArgs([], { ATLAS_PI_TARGET: "pi@env" }).target, "pi@env");
  assert.equal(parseArgs(["pi@arg"], { ATLAS_PI_TARGET: "pi@env" }).target, "pi@arg");
});

test("--out never targets the committed fixtures", () => {
  assert.deepEqual(parseArgs(["pi@h"], {}), { target: "pi@h", out: FIXTURES, rehearsal: false });
  assert.equal(parseArgs(["--out", "/tmp/x", "pi@h"]).out, "/tmp/x");
  assert.equal(parseArgs(["--out", "/tmp/x", "pi@h"]).target, "pi@h");
  assert.throws(() => parseArgs(["--out", FIXTURES, "pi@h"]));
  assert.throws(() => parseArgs(["--out", join(FIXTURES, "sub"), "pi@h"]));
  assert.throws(() => parseArgs(["--out", join(FIXTURES, "../fixtures/"), "pi@h"]));
  assert.throws(() => parseArgs(["--out"], {}));
});
