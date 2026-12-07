// The field set each page may receive, and the type of each field. The
// data layer checks and projects every record through these specs, so:
// - a key a stored board still carries (from an older export) never
//   reaches the HTML or the client payload;
// - a value of the wrong type never reaches a page: the board is refused
//   whole, and the caller keeps the last good copy.
// Each spec must name every field of its type with a tag that matches the
// field's TypeScript type: the mapped type below fails the typecheck when
// a type gains a field, loses one, or changes a field's type.

import type {
  FleetCounts,
  FleetRow,
  EmissionShare,
  GateCrossing,
  Gate,
  MiningRow,
  ParamEvent,
  Release,
  SignalEvent,
  SpecUpgrade,
  SubnetActivity,
  UpgradeJob,
  Vitals,
} from "./types.ts";

/** A closed set of text values; `nullable` also admits null. */
interface OneOf<V extends string, N extends boolean> {
  oneOf: readonly V[];
  nullable: N;
}

/** The tag a field of type V must carry. A tag ending in "?" admits null. */
type TagOf<V> = [V] extends [number]
  ? "number"
  : [V] extends [number | null]
    ? "number?"
    : [V] extends [boolean]
      ? "boolean"
      : [V] extends [string]
        ? string extends V
          ? "string" | "iso"
          : OneOf<V & string, false>
        : [V] extends [string | null]
          ? string extends V
            ? "string?" | "iso?"
            : OneOf<NonNullable<V> & string, true>
          : [V] extends [number[] | null]
            ? "numbers?"
            : never;

export type Tag = "number" | "number?" | "boolean" | "string" | "string?" | "iso" | "iso?" | "numbers?" | OneOf<string, boolean>;

export type Spec<T> = { readonly [K in keyof T]-?: TagOf<T[K]> };

const spec =
  <T>() =>
  <const S extends Spec<T>>(s: S & Record<Exclude<keyof S, keyof T>, never>) =>
    s as Spec<T>;

const oneOf = <const V extends string>(...values: V[]) => ({ oneOf: values, nullable: false }) as const;
const oneOfOrNull = <const V extends string>(...values: V[]) => ({ oneOf: values, nullable: true }) as const;

export const FIELDS = {
  mining: spec<MiningRow>()({
    netuid: "number",
    name: "string?",
    rank: "number?",
    verdict: oneOfOrNull("possible", "needs-gpu", "unknown", "closed", "stub"),
    gpuFloor: "string?",
    vramGb: "number?",
    gpuMentionFiles: "number?",
    cutReason: "string?",
    unratedReason: "string?",
    minerBurnPct: "number?",
    earnerCount: "number?",
    top1SharePct: "number?",
    top10SharePct: "number?",
    regCostTao: "number?",
    blockRef: "number?",
  }),
  fleet: spec<FleetRow>()({
    netuid: "number",
    name: "string?",
    tier: oneOf("head", "mid", "quiet"),
    score: "number",
    why: "string?",
    divergence: "number?",
    cold: "boolean",
    commits7: "number?",
    commits30: "number?",
    authors30: "number?",
    daysSinceCommit: "number?",
    momentum7d: "number?",
    momentum30d: "number?",
    activityClass: "string?",
    emissionOpaque: "boolean",
  }),
  fleetCounts: spec<FleetCounts>()({
    diverging: "number",
    emission: "number",
    cold: "number",
    quiet: "number",
    invisible: "number",
  }),
  signal: spec<SignalEvent>()({ class: "string", tier: "string", netuid: "number?", createdAt: "iso" }),
  activity: spec<SubnetActivity>()({ netuid: "number", daily: "numbers?" }),
  vitals: spec<Vitals>()({
    date: "string",
    totalStakedTao: "number?",
    rootStakeTao: "number?",
    subnetsSharePct: "number?",
    regCostTao: "number?",
    totalAccounts: "number?",
    newAccountsToday: "number?",
    taoUsd: "number?",
  }),
  gate: spec<Gate>()({ observedAt: "iso", active: "boolean", theta: "number?", aboveCount: "number?", barMode: "string?" }),
  crossing: spec<GateCrossing>()({
    observedAt: "iso",
    netuid: "number",
    direction: "string",
    share: "number?",
    theta: "number?",
    eligibility: "string?",
  }),
  emission: spec<EmissionShare>()({ netuid: "number", pct: "number?", pctThen: "number?" }),
  param: spec<ParamEvent>()({ item: "string", prevValue: "string?", newValue: "string?", observedAt: "iso", block: "number?" }),
  upgrade: spec<SpecUpgrade>()({ observedAt: "iso", prevSpec: "number?", newSpec: "number", block: "number?", source: "string?" }),
  release: spec<Release>()({
    spec: "number",
    pending: "boolean",
    since: "iso",
    bundled: "string?",
    commits: "number",
    files: "number",
    adds: "number",
    dels: "number",
    partial: "boolean",
    headline: "string?",
    headline2: "string?",
    headline3: "string?",
    filesRuntime: "number",
    filesPallets: "number",
    filesEvm: "number",
    filesNode: "number",
    filesSdk: "number",
    filesDocs: "number",
    filesTooling: "number",
  }),
  upgradeJob: spec<UpgradeJob>()({ spec: "number?", status: "string?" }),
};

/** A stored value does not have the type its field declares. */
export class BoardShapeError extends Error {
  constructor(where: string, problem: string) {
    super(`${where} ${problem}`);
    this.name = "BoardShapeError";
  }
}

const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** What is wrong with `value` under `tag`, or null when it fits. Null and a missing value are the same. */
export function mismatch(tag: Tag, value: unknown): string | null {
  if (value === null || value === undefined) {
    const nullable = typeof tag === "string" ? tag.endsWith("?") : tag.nullable;
    return nullable ? null : "is missing";
  }
  if (typeof tag !== "string") {
    return typeof value === "string" && tag.oneOf.includes(value) ? null : `is not one of ${tag.oneOf.join(", ")}`;
  }
  switch (tag) {
    case "number":
    case "number?":
      return isNumber(value) ? null : "is not a number";
    case "boolean":
      return typeof value === "boolean" ? null : "is not true or false";
    case "string":
    case "string?":
      return typeof value === "string" ? null : "is not text";
    case "iso":
    case "iso?":
      return typeof value === "string" && !Number.isNaN(Date.parse(value)) ? null : "is not a time";
    case "numbers?":
      return Array.isArray(value) && value.every(isNumber) ? null : "is not a list of numbers";
  }
}

/** The record as a plain object, or a BoardShapeError. */
export function record(value: unknown, where: string): Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) throw new BoardShapeError(where, "is not a record");
  return value as Record<string, unknown>;
}

/**
 * Copy only the listed fields, each checked against its tag. A missing
 * nullable field becomes null. Throws BoardShapeError on a missing
 * required field or a value of the wrong type.
 */
export function only<T>(fields: Spec<T>, value: unknown, where = "record"): T {
  const src = record(value, where);
  const out: Record<string, unknown> = {};
  for (const [k, tag] of Object.entries(fields) as [string, Tag][]) {
    const v = src[k] ?? null;
    const problem = mismatch(tag, v);
    if (problem) throw new BoardShapeError(`${where}.${k}`, problem);
    out[k] = v;
  }
  return out as T;
}

/** Every record of a list through `only`. A missing list is empty; anything else that is not a list is refused. */
export function onlyAll<T>(fields: Spec<T>, list: unknown, where = "list"): T[] {
  if (list === null || list === undefined) return [];
  if (!Array.isArray(list)) throw new BoardShapeError(where, "is not a list");
  return list.map((r, i) => only<T>(fields, r, `${where}[${i}]`));
}

/** Signal classes the site names. Anything else, and every shadow tier, is dropped. */
export const PUBLIC_SIGNAL_CLASSES: ReadonlySet<string> = new Set([
  "econ-code",
  "narrative-cluster",
  "signal-digest",
]);

export function publicSignals(list: SignalEvent[]): SignalEvent[] {
  return list.filter((s) => PUBLIC_SIGNAL_CLASSES.has(s.class) && s.tier !== "shadow");
}
