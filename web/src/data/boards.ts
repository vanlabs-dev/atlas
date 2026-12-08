// The boards, checked. Each parser takes the stored data of one
// board and returns it typed, or throws BoardShapeError: a wrong-typed
// board is refused whole, never rendered in part. The store reader
// (source-core.ts) and the page getters use the same parsers, so a stored
// board and a committed fixture pass the same check. Pure logic,
// import-free of aliases, so the node tests can load it.

import { FIELDS, mismatch, BoardShapeError, only, onlyAll, publicSignals, record } from "./fields.ts";
import type { Fleet, MiningRow, Network, Screener, Upgrades } from "./types.ts";

function mining(data: unknown): MiningRow[] {
  if (!Array.isArray(data)) throw new BoardShapeError("mining", "is not a list");
  return onlyAll(FIELDS.mining, data, "mining");
}

function fleet(data: unknown): Fleet {
  const d = record(data, "fleet");
  return {
    rows: onlyAll(FIELDS.fleet, d.rows, "fleet.rows"),
    counts: only(FIELDS.fleetCounts, d.counts, "fleet.counts"),
    signals: publicSignals(onlyAll(FIELDS.signal, d.signals, "fleet.signals")),
    activity: onlyAll(FIELDS.activity, d.activity, "fleet.activity"),
  };
}

function network(data: unknown): Network {
  const d = record(data, "network");
  const since = d.emissionSince ?? null;
  const problem = mismatch("iso?", since);
  if (problem) throw new BoardShapeError("network.emissionSince", problem);
  return {
    vitals: onlyAll(FIELDS.vitals, d.vitals, "network.vitals"),
    gate: d.gate == null ? null : only(FIELDS.gate, d.gate, "network.gate"),
    crossings: onlyAll(FIELDS.crossing, d.crossings, "network.crossings"),
    emission: onlyAll(FIELDS.emission, d.emission, "network.emission"),
    emissionSince: since as string | null,
    params: onlyAll(FIELDS.param, d.params, "network.params"),
  };
}

function upgrades(data: unknown): Upgrades {
  const d = record(data, "upgrades");
  return {
    events: onlyAll(FIELDS.upgrade, d.events, "upgrades.events"),
    releases: onlyAll(FIELDS.release, d.releases, "upgrades.releases"),
    job: d.job == null ? null : only(FIELDS.upgradeJob, d.job, "upgrades.job"),
  };
}

function screener(data: unknown): Screener {
  const d = record(data, "screener");
  return {
    network: only(FIELDS.screenerNetwork, d.network, "screener.network"),
    rows: onlyAll(FIELDS.screenerRow, d.rows, "screener.rows"),
    // Null means no comparison pass exists. It must not become an empty
    // list: that would state that nothing changed.
    changes: d.changes == null ? null : onlyAll(FIELDS.screenerChange, d.changes, "screener.changes"),
  };
}

export const parseBoard = { mining, fleet, network, upgrades, screener };
