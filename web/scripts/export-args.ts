// Command line of the fixture export.
//
//   node scripts/export-fixtures.ts [--out <dir>] [ssh-target]
//
// The ssh target comes from the argument or from ATLAS_PI_TARGET. There is
// no built-in host or key: ssh reads both from the machine's own ssh config,
// because host aliases and key paths differ per machine.
//
// Without --out the export writes the committed fixtures. With --out it
// writes only there, and never into the committed fixture directory, so a
// rehearsal cannot overwrite what the site serves.

import { resolve } from "node:path";

export const FIXTURES = resolve(import.meta.dirname, "../src/data/fixtures");
export const TARGET_ENV = "ATLAS_PI_TARGET";

export interface ExportArgs {
  target: string;
  out: string;
  rehearsal: boolean;
}

export function parseArgs(argv: string[], env: Record<string, string | undefined> = process.env): ExportArgs {
  let out: string | null = null;
  let target = env[TARGET_ENV] ?? "";
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--out") {
      out = argv[++i] ?? "";
      if (!out) throw new Error("--out needs a directory");
    } else {
      target = argv[i];
    }
  }
  if (!target) throw new Error(`name the ssh target as an argument or in ${TARGET_ENV}`);
  if (out === null) return { target, out: FIXTURES, rehearsal: false };
  const dir = resolve(out);
  if (dir === FIXTURES || dir.startsWith(FIXTURES + "/")) {
    throw new Error("--out may not be the committed fixture directory");
  }
  return { target, out: dir, rehearsal: true };
}
