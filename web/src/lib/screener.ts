// The screener page's rules and words (change: subnet-screener): the table
// columns, the sort, the percentile rank, the open row, and the text for
// each figure, absent reason, flag and change entry. Pure logic, import-free
// of aliases, so the node tests can load it. The figures themselves are
// defined in docs/screener-metrics.md.

import type { ScreenerChange, ScreenerChangeKind, ScreenerReason, ScreenerRow } from "../data/types.ts";
import { day, num } from "./format.ts";

/** Hours after which the screener's data is stale. Its pass is hourly; the other boards use 48. */
export const SCREENER_STALE_HOURS = 6;

// ---------- figures ----------

type KeysOf<T, V> = { [K in keyof T]-?: T[K] extends V ? K : never }[keyof T];
export type FigureKey = Exclude<KeysOf<ScreenerRow, number | null>, "netuid">;
export type ReasonKey = KeysOf<ScreenerRow, ScreenerReason | null>;
export type FlagKey = KeysOf<ScreenerRow, boolean | null> & `flag${string}`;

export type FigureGroup = "price" | "slippage" | "flow" | "supply" | "gate" | "dereg" | "locks";

export interface Figure {
  key: FigureKey;
  label: string;
  group: FigureGroup;
  /** The row field that says why the figure is absent. */
  reason: ReasonKey;
  /** The figure's window in days, for the "history too short" wording. */
  days?: number;
  /** Where the inputs come from; a function when the row decides. */
  source: string | ((row: ScreenerRow) => string);
  text: (v: number) => string;
  /** Up in green, down in red. For price changes only. */
  polar?: true;
}

// Fixed decimals: a column of figures lines up, and 0.10% does not read as less exact than 0.26%.
const fixed = (v: number, digits: number) => v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
/** A change with its sign in the text. A value that rounds to zero carries no sign. */
function signedFixed(v: number, digits: number, unit = ""): string {
  const text = fixed(Math.abs(v), digits);
  const sign = Number(text.replace(/,/g, "")) === 0 ? "" : v > 0 ? "+" : "−";
  return `${sign}${text}${unit}`;
}
const pct2 = (v: number) => `${fixed(v, 2)}%`;
const pct1 = (v: number) => `${fixed(v, 1)}%`;
const change = (v: number) => signedFixed(v, 1, "%");
/**
 * Whether a change is a rise as the page shows it. +0.04% is shown as
 * 0.0%, with no sign: a test that says "up" must not pass a row whose
 * figure reads zero.
 */
export const showsRise = (v: number | null): v is number => v !== null && v > 0 && change(v).startsWith("+");
const ratio = (v: number) => fixed(v, 2);
/**
 * A share over the gate bar. Under 1 the subnet earns no emission, so a
 * ratio under the bar never reads 1.00: 0.996 is shown as 0.99.
 */
const gate = (v: number) => (v < 1 && Number(fixed(v, 2)) >= 1 ? "0.99" : fixed(v, 2));
const tao = (v: number) => `${num(v, v < 100 ? 1 : 0)} TAO`;
/** A price in TAO to four significant digits: 0.05804, 0.0001234. */
export const price = (v: number) => v.toLocaleString("en-GB", { maximumSignificantDigits: 4 });

const priceSource = (source: "chain" | "provider" | null) => (source === "provider" ? "provider price history" : "chain");
const slip = (side: "buy" | "sell", size: 10 | 100 | 1000): Figure => ({
  key: `${side}${size}Pct`,
  label: `${side === "buy" ? "Buy" : "Sell"} ${num(size)} TAO`,
  group: "slippage",
  reason: `slip${size}Reason`,
  source: "chain",
  text: pct2,
});

/** Every figure of a row, in panel order. The table shows 14 of them; the panel shows all. */
export const FIGURES: Figure[] = [
  { key: "poolTao", label: "Pool TAO", group: "price", reason: "alphaPriceReason", source: "chain", text: (v) => num(v) },
  { key: "alphaPrice", label: "Price in TAO", group: "price", reason: "alphaPriceReason", source: "chain", text: price },
  { key: "change7dPct", label: "Price change, 7 days", group: "price", reason: "change7dReason", days: 7, source: (r) => priceSource(r.change7dSource), text: change, polar: true },
  { key: "change30dPct", label: "Price change, 30 days", group: "price", reason: "change30dReason", days: 30, source: (r) => priceSource(r.change30dSource), text: change, polar: true },
  { key: "vsMedian7dPct", label: "7 days against the median subnet, points", group: "price", reason: "change7dReason", days: 7, source: (r) => priceSource(r.change7dSource), text: (v) => signedFixed(v, 1) },
  { key: "drawdownPct", label: "Below the 90-day high", group: "price", reason: "drawdownReason", days: 90, source: "chain, provider price history before the first pass", text: change },
  slip("buy", 10),
  slip("sell", 10),
  slip("buy", 100),
  slip("sell", 100),
  slip("buy", 1000),
  slip("sell", 1000),
  { key: "flow7dPct", label: "Net flow, 7 days, of the pool", group: "flow", reason: "flow7dReason", days: 7, source: "chain pool, provider emission", text: change },
  { key: "flow30dPct", label: "Net flow, 30 days, of the pool", group: "flow", reason: "flow30dReason", days: 30, source: "chain pool, provider emission", text: change },
  { key: "sellSupplyPct", label: "Sell supply a day, of the pool", group: "supply", reason: "sellSupplyReason", source: "chain emission and price, provider weights", text: pct2 },
  { key: "sellSupplyTao", label: "Sell supply a day", group: "supply", reason: "sellSupplyReason", source: "chain emission and price, provider weights", text: tao },
  { key: "liquidSharePct", label: "Emission to liquid classes", group: "supply", reason: "sellSupplyReason", source: "provider weights, chain miner burn", text: pct1 },
  { key: "rootSharePct", label: "Emission to root", group: "supply", reason: "sellSupplyReason", source: "provider", text: pct1 },
  { key: "ownerSharePct", label: "Owner share of emission", group: "supply", reason: "sellSupplyReason", source: "provider", text: pct1 },
  { key: "minerBurnPct", label: "Miner emission burned", group: "supply", reason: "sellSupplyReason", source: "chain", text: pct1 },
  { key: "gammaSharePct", label: "Emission diverted to another subnet", group: "supply", reason: "sellSupplyReason", source: "provider", text: pct1 },
  { key: "chainBuysPct", label: "Chain buys a day, of the pool", group: "supply", reason: "chainBuysReason", source: "provider", text: pct2 },
  { key: "chainBuysTao", label: "Chain buys a day", group: "supply", reason: "chainBuysReason", source: "provider", text: tao },
  { key: "gateRatio", label: "Demand share over the gate bar", group: "gate", reason: "gateReason", source: "provider share, chain bar", text: gate },
  { key: "liquidationRatio", label: "Dissolution payout over the price", group: "dereg", reason: "liquidationReason", source: "chain", text: ratio },
  { key: "pruneRank", label: "Prune rank", group: "dereg", reason: "deregReason", source: "provider", text: (v) => num(v) },
  { key: "lockedPct", label: "Locked, of circulating alpha", group: "locks", reason: "lockReason", source: "provider locks, chain supply", text: pct1 },
  { key: "perpetualPct", label: "Locked for good, of circulating alpha", group: "locks", reason: "lockReason", source: "provider locks, chain supply", text: pct1 },
  { key: "unlock30dPct", label: "Unlocks in 30 days, of circulating alpha", group: "locks", reason: "lockReason", source: "provider locks, chain supply", text: pct2 },
];

const FIGURE = new Map(FIGURES.map((f) => [f.key, f]));
export const figure = (key: FigureKey): Figure => FIGURE.get(key)!;

export const GROUPS: { id: FigureGroup; title: string; note?: string }[] = [
  { id: "price", title: "Price trend" },
  { id: "slippage", title: "Price impact of one trade" },
  { id: "flow", title: "Net flow", note: "An estimate: pool TAO change less what the chain added, sampled hourly. It includes trades that convert diverted emission and miner registration buys." },
  { id: "supply", title: "Sell supply against chain buys", note: "Supply that can be sold, not realised sells. Chain buys are an estimate from hourly samples." },
  { id: "gate", title: "Emission gate" },
  { id: "dereg", title: "Deregistration" },
  { id: "locks", title: "Locks" },
];

/** A figure's text: the value, or a dash when it is absent. Never zero, a default or an older value. */
export function figureText(row: ScreenerRow, key: FigureKey): string {
  const v = row[key];
  return v === null ? "-" : figure(key).text(v);
}

// ---------- absent reasons ----------

/** Why a figure is absent, in words. `days` is the figure's window. */
export function reasonText(reason: ScreenerReason, days?: number): string {
  switch (reason) {
    case "conflicting":
      return "Chain and provider disagree on this subnet's pool in this pass, so no figure is shown.";
    case "input-missing":
      return "An input was not read in this pass.";
    case "history-short":
      return days ? `${days} days of history do not exist yet.` : "The history this figure needs does not exist yet.";
    case "history-gap":
      return "The stored passes have a gap too long for this figure.";
    case "subnet-new":
      return days ? `The subnet was registered inside these ${days} days.` : "The subnet is too new for this figure.";
    case "gate-inactive":
      return "The emission gate has no bar.";
    case "pool-too-small":
      return "The trade is larger than half the pool.";
  }
}

// ---------- flags ----------

/**
 * A flag is a test on the chain or the provider. `label` is the test in words. A flag on a
 * figure names it in `value` and its bound in `bound`: the page then states the reading
 * itself ("miner burn 72%"), since the test only says which side of the bound it is on.
 * `short` is the flag in two or three words, for the line under a subnet's name.
 */
export interface Flag {
  key: FlagKey;
  kind: ScreenerChangeKind;
  label: string;
  short: string;
  source: "chain" | "provider";
  /** The figure the flag tests, when it tests one. */
  value?: "ownerSharePct" | "minerBurnPct" | "gammaSharePct";
  /** The test on that figure, in words: "above 18%". */
  bound?: string;
  /** The change entry when the flag is set, and when it is cleared. `v` is the reading now, or null. */
  set: (v: string | null) => string;
  cleared: (v: string | null) => string;
}

export const FLAGS: Flag[] = [
  {
    key: "flagOwnerShare", kind: "owner-share-high", label: "Owner share above 18%", short: "owner share high", source: "provider",
    value: "ownerSharePct", bound: "above 18%",
    set: (v) => (v ? `Owner share rose above 18%, to ${v}` : "Owner share rose above 18%"),
    cleared: (v) => (v ? `Owner share fell to ${v}` : "Owner share is no longer above 18%"),
  },
  {
    key: "flagGamma", kind: "gamma-diverted", label: "Emission diverted to another subnet", short: "emission diverted", source: "provider",
    value: "gammaSharePct", bound: "any share",
    set: (v) => (v ? `Now diverts ${v} of its emission to another subnet` : "Now diverts emission to another subnet"),
    cleared: () => "No longer diverts emission to another subnet",
  },
  {
    key: "flagMinerBurn", kind: "miner-burn-high", label: "Miner burn above 50%", short: "miner burn high", source: "chain",
    value: "minerBurnPct", bound: "above 50%",
    set: (v) => (v ? `Miner burn rose above 50%, to ${v}` : "Miner burn rose above 50%"),
    cleared: (v) => (v ? `Miner burn fell to ${v}, from above 50%` : "Miner burn fell to 50% or under"),
  },
  { key: "flagEmissionOff", kind: "emission-off", label: "TAO injection off", short: "TAO injection off", source: "chain", set: () => "TAO injection turned off", cleared: () => "TAO injection turned back on" },
  { key: "flagRegistrationOff", kind: "registration-off", label: "Registration off", short: "registration off", source: "chain", set: () => "Registration turned off", cleared: () => "Registration turned back on" },
  { key: "flagTransfersOff", kind: "transfers-off", label: "Transfers off", short: "transfers off", source: "chain", set: () => "Transfers turned off", cleared: () => "Transfers turned back on" },
  { key: "flagNullConsensus", kind: "null-consensus", label: "Null consensus", short: "null consensus", source: "chain", set: () => "Epoch consensus is now null", cleared: () => "Epoch consensus is no longer null" },
  { key: "flagNew", kind: "new-subnet", label: "Registered in the last 90 days", short: "new", source: "chain", set: () => "Registered in the last 90 days", cleared: () => "Now more than 90 days old" },
  { key: "flagContested", kind: "contested", label: "Top conviction holder is not the owner", short: "contested", source: "provider", set: () => "Top conviction holder is not the owner", cleared: () => "Top conviction holder is the owner again" },
];

/** The reading a flag tests, as text ("72%"), or null when the flag tests no figure or the figure is absent. */
export function flagReading(f: Flag, row: ScreenerRow | null | undefined): string | null {
  const v = f.value && row ? row[f.value] : null;
  // A set flag with a reading of 0 contradicts itself: the row then states the flag alone.
  return v === null || v === undefined || (v === 0 && row?.[f.key]) ? null : `${num(v, 1)}%`;
}

/** A set flag in the row's words, with its reading when it has one: "miner burn 72%". */
function flagShort(f: Flag, row: ScreenerRow): string {
  const v = flagReading(f, row);
  if (!v) return f.short;
  return f.key === "flagGamma" ? `${v} of emission diverted` : `${f.short.replace(/ high$/, "")} ${v}`;
}

/** Set flags of a row, or null when no flag was read (a conflicting row). */
export function flagCount(row: ScreenerRow): number | null {
  const read = FLAGS.map((f) => row[f.key]).filter((v) => v !== null);
  return read.length ? read.filter(Boolean).length : null;
}

/**
 * The owner share of emission, in percent, at which the page warns. It is
 * the most the chain allows (`MAX_OWNER_EMISSION`, 33 in 100; the default is
 * 18), so no share is over it and the page never says "or more". The test
 * in code is still "at or above": it holds if the chain's bound moves.
 */
export const OWNER_SHARE_WARN_PCT = 33;

/**
 * The one fact the page marks as bad (owner, 2026-12-10): the owner takes
 * OWNER_SHARE_WARN_PCT percent of the subnet's emission. The words follow
 * "Warning:", or in their short form stand first in a row's flag words; null
 * when it does not apply.
 */
export function ownerWarning(row: ScreenerRow, short = false): string | null {
  const v = row.ownerSharePct;
  return v !== null && v >= OWNER_SHARE_WARN_PCT ? `owner takes ${num(v, 1)}%${short ? "" : " of emission"}` : null;
}

/**
 * The set flags of a row in words, "no flags" when none is set, or null when no flag was read.
 * A row with the owner warning leaves out "owner share high": the warning states the share.
 */
export function flagWords(row: ScreenerRow): string | null {
  if (flagCount(row) === null) return null;
  const warned = ownerWarning(row) !== null;
  return FLAGS.filter((f) => row[f.key] && !(warned && f.key === "flagOwnerShare")).map((f) => flagShort(f, row)).join(", ") || "no flags";
}

/** Netuid to the warning's words, for the subnets that carry it. A plain object: it crosses to client components. */
export type Warned = Record<number, string>;

export function warnedSubnets(rows: ScreenerRow[]): Warned {
  const out: Warned = {};
  for (const r of rows) {
    const w = ownerWarning(r);
    if (w) out[r.netuid] = w;
  }
  return out;
}

/** A change entry that the page marks in red: the owner share rose to the warning bound or past it. */
export const changeWarns = (c: ScreenerChange): boolean => c.kind === "owner-share-rose" && c.toValue !== null && c.toValue >= OWNER_SHARE_WARN_PCT;

// ---------- change list ----------

const FLAG_BY_KIND = new Map(FLAGS.map((f) => [f.kind, f]));

/**
 * The change entries the page lists. Two entries of one subnet can state one fact: the share
 * that rose is also the flag "owner share above 18%" turning on, and a registration is also
 * the flag "registered in the last 90 days" turning on. The flag entry is then left out.
 */
export function listedChanges(changes: ScreenerChange[]): ScreenerChange[] {
  const has = (netuid: number, kind: ScreenerChangeKind) => changes.some((c) => c.netuid === netuid && c.kind === kind);
  return changes.filter((c) => {
    if (c.state !== "set") return true;
    if (c.kind === "owner-share-high") return !has(c.netuid, "owner-share-rose");
    if (c.kind === "new-subnet") return !has(c.netuid, "registered");
    return true;
  });
}

/** The name on show. An owner can leave it unset, empty or blank on chain. */
export const subnetName = (name: string | null): string => name?.trim() || "unnamed";

/** The listed changes of one subnet. */
export interface ChangeGroup {
  netuid: number;
  name: string | null;
  entries: ScreenerChange[];
  /** One of the entries is the owner share rising to the warning bound. */
  warns: boolean;
}

/**
 * The change list as one entry per subnet: the subnets with a warning entry first, then by
 * netuid. Inside a subnet the warning entry leads; the rest keep the board's order.
 */
export function groupChanges(changes: ScreenerChange[]): ChangeGroup[] {
  const groups = new Map<number, ChangeGroup>();
  for (const c of listedChanges(changes)) {
    const g = groups.get(c.netuid) ?? { netuid: c.netuid, name: c.name, entries: [], warns: false };
    if (changeWarns(c)) {
      g.entries.unshift(c);
      g.warns = true;
    } else g.entries.push(c);
    groups.set(c.netuid, g);
  }
  return [...groups.values()].sort((x, y) => Number(y.warns) - Number(x.warns) || x.netuid - y.netuid);
}

/**
 * One change entry in words. No address, and no direction cue. `row` is the subnet's row in
 * this pass: a flag on a figure then states the reading now, not only the bound it crossed.
 */
export function changeText(c: ScreenerChange, row?: ScreenerRow | null): string {
  const flag = FLAG_BY_KIND.get(c.kind);
  if (flag) {
    // The reading must agree with the entry: a set flag with the flag now off states no figure.
    const agrees = row ? row[flag.key] === (c.state !== "cleared") : false;
    const v = agrees ? flagReading(flag, row) : null;
    return c.state === "cleared" ? flag.cleared(v) : flag.set(v);
  }
  switch (c.kind) {
    case "owner-share-rose":
      return c.fromValue !== null && c.toValue !== null
        ? `Owner share rose from ${num(c.fromValue, 1)}% to ${num(c.toValue, 1)}%`
        : "Owner share rose";
    case "owner-changed":
      return "Owner changed";
    case "registered":
      return "Registered";
    case "renamed":
      return c.previousName ? `Renamed from ${c.previousName}` : "Renamed";
    case "gate-rose-above":
      return c.at ? `Rose above the gate bar on ${day(c.at)}` : "Rose above the gate bar";
    case "gate-fell-below":
      return c.at ? `Fell below the gate bar on ${day(c.at)}` : "Fell below the gate bar";
    default:
      return c.kind;
  }
}

// ---------- the table ----------

export type ColumnId = "subnet" | "flags" | FigureKey;

export type ViewId = "market" | "trading" | "risk";

export interface Column {
  id: ColumnId;
  label: string;
  /** What the header means, for the title and the phone panel. */
  hint: string;
}

/**
 * Every column the table can show: the subnet, 15 figures and the flag count. One view shows
 * six of them (design D9), so a figure has room for its mark and a name is not cut. Every
 * other figure is in the detail panel only.
 */
export const COLUMNS: Column[] = [
  { id: "subnet", label: "Subnet", hint: "Subnet number and name" },
  { id: "poolTao", label: "Pool TAO", hint: "TAO in the subnet's pool" },
  { id: "alphaPrice", label: "Price", hint: "Alpha price in TAO, from the pool reserves" },
  { id: "change7dPct", label: "7 d", hint: "Price change over 7 days" },
  { id: "change30dPct", label: "30 d", hint: "Price change over 30 days" },
  { id: "drawdownPct", label: "From 90-day high", hint: "Price below the highest daily price of the last 90 days" },
  { id: "buy100Pct", label: "Buy 100 TAO", hint: "Price impact of buying 100 TAO of alpha" },
  { id: "sell100Pct", label: "Sell 100 TAO", hint: "Price impact of selling 100 TAO of alpha" },
  { id: "flow7dPct", label: "Flow 7 d", hint: "Estimate: pool TAO change over 7 days less what the chain added, as a share of the pool" },
  { id: "sellSupplyPct", label: "Sell supply", hint: "Alpha emitted a day to liquid classes, valued in TAO, as a share of the pool" },
  { id: "chainBuysPct", label: "Chain buys", hint: "Estimate: TAO a day the chain spends buying alpha, as a share of the pool" },
  { id: "gateRatio", label: "Times the gate bar", hint: "Demand share over the emission gate bar; above 1 is over the bar" },
  { id: "ownerSharePct", label: "Owner share", hint: "The owner's share of the subnet's emission; the chain's default is 18% and its limit is 33%, which carries the warning" },
  { id: "minerBurnPct", label: "Miner burn", hint: "Share of miner emission the subnet burns" },
  { id: "lockedPct", label: "Locked", hint: "Locked alpha as a share of circulating alpha" },
  { id: "liquidationRatio", label: "Liquidation", hint: "TAO per alpha on dissolution over the price" },
  { id: "flags", label: "Flags", hint: "Count of set flags" },
];

/** The three views. A view shows the subnet and its six columns, in the order of COLUMNS. */
export const VIEWS: { id: ViewId; title: string; columns: ColumnId[] }[] = [
  { id: "market", title: "Market", columns: ["poolTao", "alphaPrice", "change7dPct", "change30dPct", "drawdownPct", "lockedPct"] },
  { id: "trading", title: "Trading", columns: ["poolTao", "buy100Pct", "sell100Pct", "flow7dPct", "sellSupplyPct", "chainBuysPct"] },
  { id: "risk", title: "Risk", columns: ["gateRatio", "ownerSharePct", "minerBurnPct", "lockedPct", "liquidationRatio", "flags"] },
];

const VIEW = new Map(VIEWS.map((v) => [v.id, v]));
/** Whether a view shows a column. The subnet is in every view. */
export const inView = (view: ViewId, column: ColumnId): boolean => column === "subnet" || VIEW.get(view)!.columns.includes(column);

/** The value a column sorts by: the netuid, the count of set flags, or the figure. Null is absent. */
export function sortValue(row: ScreenerRow, column: ColumnId): number | null {
  if (column === "subnet") return row.netuid;
  if (column === "flags") return flagCount(row);
  return row[column];
}

/** A cell's text. */
export function cellText(row: ScreenerRow, column: ColumnId): string {
  if (column === "subnet") return String(row.netuid);
  if (column === "flags") return num(flagCount(row));
  return figureText(row, column);
}

// ---------- state machine: the sort ----------

export type SortDir = "asc" | "desc";

/** The column and direction on show. In the DOM: data-sort="poolTao:desc" on the table, aria-sort on the header. */
export interface SortState {
  column: ColumnId;
  dir: SortDir;
}

export const FIRST_SORT: SortState = { column: "poolTao", dir: "desc" };

/** A column's first direction: figures largest first, the subnet column by netuid upward. */
const firstDir = (column: ColumnId): SortDir => (column === "subnet" ? "asc" : "desc");

/** The sort after the visitor activates a header: the same column flips, another starts in its first direction. */
export function sortStep(state: SortState, column: ColumnId): SortState {
  if (state.column !== column) return { column, dir: firstDir(column) };
  return { column, dir: state.dir === "asc" ? "desc" : "asc" };
}

export const sortAttr = (s: SortState) => `${s.column}:${s.dir}`;

export function ariaSort(state: SortState, column: ColumnId): "ascending" | "descending" | undefined {
  if (state.column !== column) return undefined;
  return state.dir === "asc" ? "ascending" : "descending";
}

/** The rows in order. A row with no figure in the column is last in both directions; ties go by netuid. */
export function sortRows(rows: ScreenerRow[], state: SortState): ScreenerRow[] {
  const sign = state.dir === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const x = sortValue(a, state.column);
    const y = sortValue(b, state.column);
    if (x === null || y === null) return x === y ? a.netuid - b.netuid : x === null ? 1 : -1;
    return x === y ? a.netuid - b.netuid : sign * (x - y);
  });
}

// ---------- state machine: the view ----------

/**
 * The view on show and the sort, held together so the column in order is always on screen.
 * In the DOM: data-view on the table, beside data-sort.
 */
export interface TableState {
  view: ViewId;
  sort: SortState;
}

export const FIRST_TABLE: TableState = { view: "market", sort: FIRST_SORT };

/** The table after a column is activated (a header, or the phone's order control): a column of another view brings its view. */
export function pickColumn(state: TableState, column: ColumnId): TableState {
  const view = inView(state.view, column) ? state.view : VIEWS.find((v) => v.columns.includes(column))!.id;
  return { view, sort: sortStep(state.sort, column) };
}

/** The table after a view is chosen: the sort holds when the view shows its column, else the view's first column leads. */
export function pickView(state: TableState, view: ViewId): TableState {
  if (inView(view, state.sort.column)) return { view, sort: state.sort };
  return { view, sort: { column: VIEW.get(view)!.columns[0]!, dir: "desc" } };
}

// ---------- the filters ----------

export type FilterId = "no-warning" | "over-gate" | "pool" | "up-7d" | "no-flags";

/** The pool floor of the pool filter and of the shortlists that use one. */
export const POOL_FLOOR_TAO = 1000;

/** Five tests a visitor can switch on. Each is a fact of the row, stated in its label. A row with the figure absent does not pass. */
export const FILTERS: { id: FilterId; label: string; pass: (row: ScreenerRow) => boolean }[] = [
  { id: "no-warning", label: "No warning", pass: (r) => ownerWarning(r) === null },
  { id: "over-gate", label: "Over the gate bar", pass: (r) => r.gateRatio !== null && r.gateRatio >= 1 },
  { id: "pool", label: `Pool ${num(POOL_FLOOR_TAO)} TAO or more`, pass: (r) => r.poolTao !== null && r.poolTao >= POOL_FLOOR_TAO },
  { id: "up-7d", label: "Up in 7 days", pass: (r) => showsRise(r.change7dPct) },
  { id: "no-flags", label: "No flags", pass: (r) => flagCount(r) === 0 },
];

/** What the visitor asked the table to show. In the DOM: data-screen on the table wrapper, aria-pressed on each filter. */
export interface Screen {
  /** Search words, as typed. */
  query: string;
  filters: ReadonlySet<FilterId>;
}

export const NO_SCREEN: Screen = { query: "", filters: new Set() };

/** A subnet matches a search by its number or by a part of its name, in any case. */
export function matches(row: ScreenerRow, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return /^\d+$/.test(q) ? String(row.netuid).startsWith(q) || subnetName(row.name).toLowerCase().includes(q) : subnetName(row.name).toLowerCase().includes(q);
}

/**
 * The rows the table shows: those that match the search, pass every filter that is on, and
 * pass the shortlist's test when one is chosen. `keep` is a subnet a link named: it stays,
 * since the visitor asked for it.
 */
export function screenRows(rows: ScreenerRow[], screen: Screen, inList: ((row: ScreenerRow) => boolean) | null = null, keep: number | null = null): ScreenerRow[] {
  const on = FILTERS.filter((f) => screen.filters.has(f.id));
  return rows.filter((r) => r.netuid === keep || (matches(r, screen.query) && on.every((f) => f.pass(r)) && (inList === null || inList(r))));
}

export function toggleFilter(screen: Screen, id: FilterId): Screen {
  const filters = new Set(screen.filters);
  if (!filters.delete(id)) filters.add(id);
  return { ...screen, filters };
}

// ---------- the marks ----------

/**
 * The mark under a figure: its size at a glance. A fixed scale for each column, so a bar means
 * the same in every pass. A mark is drawn from the figure and adds no fact.
 *
 * bar:    a length from 0 to 100.
 * change: a length from the middle, to the right for a rise and to the left for a fall.
 * gate:   a dot against the gate bar's line at the middle; `under` is below the bar.
 * share:  a length with fixed lines on it (owner share: 18% and 33%; miner burn: 50%).
 */
export type Mark =
  | { kind: "bar"; pct: number }
  | { kind: "change"; pct: number; side: "up" | "down" | "none" }
  | { kind: "gate"; at: number; under: boolean }
  | { kind: "share"; pct: number; lines: number[]; warn: boolean };

const clamp = (v: number, max = 100) => Math.max(0, Math.min(max, v));
const bar = (v: number, full: number): Mark => ({ kind: "bar", pct: clamp((100 * v) / full) });
const twoWay = (v: number, span: number): Mark => ({ kind: "change", pct: clamp((50 * Math.abs(v)) / span, 50), side: Math.abs(v) < 0.05 ? "none" : v > 0 ? "up" : "down" });

/** The largest pool on the board: the pool bar's full length. */
export const poolScale = (rows: ScreenerRow[]): number => Math.max(1, ...rows.map((r) => r.poolTao ?? 0));

/** A column's mark for a row, or null when the column has none or the figure is absent. */
export function mark(row: ScreenerRow, column: ColumnId, poolMax: number): Mark | null {
  if (column === "subnet" || column === "flags" || column === "alphaPrice") return null;
  const v = row[column];
  if (v === null) return null;
  switch (column) {
    case "poolTao":
      // A square root: the largest pools are 30 times the median, and a plain length would leave most bars empty.
      return { kind: "bar", pct: clamp(100 * Math.sqrt(Math.max(0, v) / poolMax)) };
    case "change7dPct":
    case "flow7dPct":
      return twoWay(v, 20);
    case "change30dPct":
      return twoWay(v, 50);
    case "drawdownPct":
      return bar(-v, 100);
    case "buy100Pct":
    case "sell100Pct":
      // A square root on a 10% span: most pools move under 1% on 100 TAO, and the thin ones move 10% or more.
      return { kind: "bar", pct: clamp(100 * Math.sqrt(Math.max(0, v) / 10)) };
    case "sellSupplyPct":
      return bar(v, 2);
    case "chainBuysPct":
      return bar(v, 1);
    case "liquidationRatio":
      return bar(v, 4);
    case "lockedPct":
      return bar(v, 100);
    case "gateRatio":
      // A log scale about the bar: 1 is the middle, 25 times the bar is the right end.
      return { kind: "gate", at: clamp(50 + 36 * Math.log10(Math.max(v, 0.04))), under: v < 1 };
    case "ownerSharePct":
      return { kind: "share", pct: clamp(2 * v), lines: [36, 66], warn: v >= OWNER_SHARE_WARN_PCT };
    case "minerBurnPct":
      return { kind: "share", pct: clamp(v), lines: [50], warn: false };
    default:
      return null;
  }
}

// ---------- percentile ----------

/** The share of the subnets that have the figure whose value is smaller, 0 to 100. */
export function percentile(value: number, values: number[]): number {
  if (!values.length) return 0;
  return Math.round((100 * values.filter((v) => v < value).length) / values.length);
}

/** A row's percentile for one figure among the rows that have it; null when the row has none. */
export function rowPercentile(row: ScreenerRow, key: FigureKey, rows: ScreenerRow[]): number | null {
  const v = row[key];
  if (v === null) return null;
  return percentile(v, rows.map((r) => r[key]).filter((x): x is number => x !== null));
}

export function ordinal(n: number): string {
  const tens = n % 100;
  const suffix = tens >= 11 && tens <= 13 ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${suffix}`;
}

// ---------- state machine: the open row ----------

/** The subnet a hash such as "#sn-64" names, or null. */
export function hashRow(hash: string): number | null {
  const m = /^#sn-(\d+)$/.exec(hash);
  return m ? Number(m[1]) : null;
}

/** What the visitor last did to the panels, and the URL hash at that moment. */
export interface OpenChoice {
  netuid: number | null;
  atHash: string;
}

/**
 * none:    no panel is open.
 * link:    the URL names a subnet on the board; its panel is open.
 * visitor: the visitor opened or closed a row after the URL last named one.
 */
export type OpenSource = "none" | "link" | "visitor";

/**
 * The one open panel. The visitor's choice holds until the hash moves to
 * another subnet: that is a newer intent, so the link wins again. In the
 * DOM: data-open on the table wrapper, aria-expanded on each row's button.
 */
export function openRow(
  hash: string,
  onBoard: (netuid: number) => boolean,
  choice: OpenChoice | null,
): { open: number | null; source: OpenSource } {
  const linked = hashRow(hash);
  const target = linked !== null && onBoard(linked) ? linked : null;
  if (choice && (choice.atHash === hash || target === null)) {
    return { open: choice.netuid, source: choice.netuid === null && target === null ? "none" : "visitor" };
  }
  if (target !== null) return { open: target, source: "link" };
  return { open: null, source: "none" };
}

/** The row to open after a row is activated: the same row closes, another replaces it. */
export const toggleRow = (open: number | null, netuid: number): number | null => (open === netuid ? null : netuid);
