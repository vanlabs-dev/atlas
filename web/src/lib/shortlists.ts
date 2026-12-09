// The screener's shortlists and "what stands out" (change: subnet-screener,
// design D8). A shortlist is one stated test over the board's own figures,
// ordered by one figure. It is a view of the table, not a verdict: no list
// combines figures into a score, and no title uses a word of advice. Pure logic, import-free of aliases, so the
// node tests can load it.

import type { ScreenerRow } from "../data/types.ts";
import { num } from "./format.ts";
import { FLAGS, POOL_FLOOR_TAO, figure, figureText, flagReading, ordinal, ownerWarning, type FigureKey } from "./screener.ts";

/** The figure a flag tests, named as a figure. */
const FIGURE_OF_FLAG: Partial<Record<string, string>> = { flagOwnerShare: "Owner share", flagMinerBurn: "Miner burn", flagGamma: "Emission diverted to another subnet" };

/** The pool floor of the lists that use one: a smaller pool moves too far on one trade. */
export const SHORTLIST_POOL_TAO = POOL_FLOOR_TAO;
/** Entries a list shows before the visitor asks for all of them. */
export const SHORTLIST_FIRST = 4;

export interface Shortlist {
  id: string;
  title: string;
  /** The test in words, as the page states it. */
  test: string;
  pass: (row: ScreenerRow) => boolean;
  /** The figure the list is ordered by, largest first. */
  by: FigureKey;
  /** The figure an entry leads with. */
  lead: FigureKey;
  /** The words under the name: what the entry's figure is. */
  rest: (row: ScreenerRow) => string;
}

const atLeast = (v: number | null, min: number): v is number => v !== null && v >= min;
const pool = (r: ScreenerRow) => atLeast(r.poolTao, SHORTLIST_POOL_TAO);
const floor = `Pool of ${num(SHORTLIST_POOL_TAO)} TAO or more.`;

export const SHORTLISTS: Shortlist[] = [
  {
    id: "beating",
    title: "Ahead of the market",
    test: `7-day price change at least 10 points above the median subnet. ${floor}`,
    pass: (r) => pool(r) && atLeast(r.vsMedian7dPct, 10),
    by: "vsMedian7dPct",
    lead: "change7dPct",
    rest: () => "7-day price change",
  },
  {
    id: "turning",
    title: "Down hard, turning up",
    test: `At least 50% below the 90-day high, and up over 7 days. ${floor}`,
    pass: (r) => pool(r) && r.drawdownPct !== null && r.drawdownPct <= -50 && r.change7dPct !== null && r.change7dPct > 0,
    by: "change7dPct",
    lead: "change7dPct",
    rest: (r) => `in 7 days, ${num(Math.abs(r.drawdownPct ?? 0), 0)}% below the high`,
  },
  {
    id: "gate",
    title: "Over the gate bar, cheap to trade",
    test: "Demand share over the emission gate bar, and selling 100 TAO moves the price under 1%.",
    pass: (r) => atLeast(r.gateRatio, 1) && r.sell100Pct !== null && r.sell100Pct < 1,
    by: "gateRatio",
    lead: "gateRatio",
    rest: () => "times the gate bar",
  },
  {
    id: "locked",
    title: "Held tight",
    test: `At least 30% of circulating alpha locked. ${floor}`,
    pass: (r) => pool(r) && atLeast(r.lockedPct, 30),
    by: "lockedPct",
    lead: "lockedPct",
    rest: () => "of alpha locked",
  },
];

/** Whether a row is in a list: it has the list's figure, carries no warning and passes the test. */
export const inShortlist = (list: Shortlist, r: ScreenerRow): boolean =>
  r.status !== "conflicting" && r[list.by] !== null && ownerWarning(r) === null && list.pass(r);

/** A list by its id, or null. */
export const shortlist = (id: string | null): Shortlist | null => SHORTLISTS.find((l) => l.id === id) ?? null;

/** An entry's bar: its figure against the list's best, 0 to 100. The first entry is the full length. */
export function entryShare(list: Shortlist, row: ScreenerRow, passing: ScreenerRow[]): number {
  const best = passing[0]?.[list.by] ?? null;
  const v = row[list.by];
  if (best === null || v === null || best <= 0) return 0;
  return Math.max(0, Math.min(100, (100 * v) / best));
}

/**
 * The rows that pass a list's test, largest first by its figure; ties go by netuid.
 * A subnet with the owner warning is in no list (owner, 2026-12-10).
 */
export function shortlistRows(list: Shortlist, rows: ScreenerRow[]): ScreenerRow[] {
  return rows
    .filter((r) => inShortlist(list, r))
    .sort((a, b) => (b[list.by] as number) - (a[list.by] as number) || a.netuid - b.netuid);
}

// ---------- what stands out ----------

/** A figure stands out when the subnet is among this many highest or lowest. */
export const STANDOUT_RANKS = 10;
/** Below this many subnets with the figure, a rank says too little to state. */
export const STANDOUT_MIN_SUBNETS = 30;

/** The words for each end of a figure. A figure with no `low` says nothing at its low end. */
const ENDS: { key: FigureKey; high: string; low?: string }[] = [
  { key: "poolTao", high: "largest", low: "smallest" },
  { key: "change7dPct", high: "highest", low: "lowest" },
  { key: "change30dPct", high: "highest", low: "lowest" },
  { key: "drawdownPct", high: "nearest to the high", low: "furthest below the high" },
  { key: "sell100Pct", high: "largest", low: "smallest" },
  { key: "flow7dPct", high: "highest", low: "lowest" },
  { key: "sellSupplyPct", high: "largest" },
  { key: "chainBuysPct", high: "largest" },
  { key: "gateRatio", high: "highest" },
  { key: "liquidationRatio", high: "highest" },
  { key: "lockedPct", high: "largest" },
  { key: "unlock30dPct", high: "largest" },
];

export interface Standout {
  /** The figure or flag key. */
  id: string;
  label: string;
  /** The figure's text; empty for a flag. */
  value: string;
  /** Where the subnet stands: "2nd highest of 132", or "flag". */
  rank: string;
  /** The figure itself when it takes green and red. */
  polar: number | null;
}

const place = (rank: number, word: string, count: number) => `${rank === 1 ? "" : `${ordinal(rank)} `}${word} of ${num(count)}`;

/**
 * What stands out about one subnet: each figure where it is among the
 * STANDOUT_RANKS highest or lowest of the subnets that have it, then each
 * set flag. Facts only, good and bad together, in the panel's figure order.
 */
export function standouts(row: ScreenerRow, rows: ScreenerRow[]): Standout[] {
  const out: Standout[] = [];
  if (row.status === "conflicting") return out;
  for (const end of ENDS) {
    const v = row[end.key];
    if (v === null) continue;
    const values = rows.map((r) => r[end.key]).filter((x): x is number => x !== null);
    if (values.length < STANDOUT_MIN_SUBNETS) continue;
    // The place is the count of larger (or smaller) figures plus one. A tie counts whole: when more
    // subnets than STANDOUT_RANKS share a figure, such as a zero, none of them stands out.
    const larger = values.filter((x) => x > v).length;
    const smaller = values.filter((x) => x < v).length;
    const same = values.length - larger - smaller;
    const word = larger + same <= STANDOUT_RANKS ? place(larger + 1, end.high, values.length)
      : end.low !== undefined && smaller + same <= STANDOUT_RANKS ? place(smaller + 1, end.low, values.length)
      : null;
    if (word === null) continue;
    const f = figure(end.key);
    out.push({ id: end.key, label: f.label, value: figureText(row, end.key), rank: word, polar: f.polar ? v : null });
  }
  // A flag on a figure states the reading; its test stands where a figure's rank does.
  for (const f of FLAGS) {
    if (!row[f.key]) continue;
    const v = flagReading(f, row);
    out.push(v && f.bound ? { id: f.key, label: FIGURE_OF_FLAG[f.key] ?? f.label, value: v, rank: `flag: ${f.bound}`, polar: null } : { id: f.key, label: f.label, value: "", rank: "flag", polar: null });
  }
  return out;
}

// ---------- state machine: the open entry ----------

/** The one open entry, as "list:netuid", or null. In the DOM: data-open on the section, aria-expanded on each entry. */
export type OpenEntry = string | null;

export const entryId = (list: string, netuid: number): string => `${list}:${netuid}`;

/** The entry open after one is activated: the same entry closes, another replaces it. */
export const toggleEntry = (open: OpenEntry, entry: string): OpenEntry => (open === entry ? null : entry);
