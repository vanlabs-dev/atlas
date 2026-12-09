"use client";

import { useState } from "react";
import type { ScreenerRow } from "@/data/types";
import { num, polarity } from "@/lib/format";
import { figure, figureText, ownerWarning, subnetName } from "@/lib/screener";
import { SHORTLISTS, SHORTLIST_FIRST, entryId, shortlistRows, standouts, toggleEntry, type OpenEntry } from "@/lib/shortlists";

/** What stands out about one subnet, under its entry. */
function Why({ id, row, rows }: { id: string; row: ScreenerRow; rows: ScreenerRow[] }) {
  const items = standouts(row, rows);
  return (
    <div id={id} className="short-why" data-why={row.netuid}>
      <h4 className="font-semibold">What stands out</h4>
      {items.length ? (
        <ul>
          {items.map((s) => (
            <li key={s.id} data-standout={s.id} data-warn={s.warn ? "" : undefined} className={s.warn ? "font-semibold text-down" : undefined}>
              <span>{s.label}</span>
              {s.value ? <b className={`num ${polarity(s.polar)}`}>{s.value}</b> : null}
              {s.rank ? <span className="rank num">{s.rank}</span> : null}
            </li>
          ))}
        </ul>
      ) : (
        <p data-standout="none">No figure of this subnet is among the 10 highest or lowest, and no flag is set.</p>
      )}
      <a href={`#sn-${row.netuid}`}>Every figure of subnet {row.netuid}</a>
    </div>
  );
}

/**
 * The shortlists: four stated tests, each with the subnets that pass. An
 * entry opens what stands out about its subnet; one is open at a time
 * (src/lib/shortlists.ts). Nothing here moves.
 */
export function ScreenerShortlists({ rows }: { rows: ScreenerRow[] }) {
  const [open, setOpen] = useState<OpenEntry>(null);
  const [whole, setWhole] = useState<ReadonlySet<string>>(new Set());

  return (
    <section aria-labelledby="shortlists-title" className="shortlists" data-open={open ?? ""}>
      <h2 id="shortlists-title" className="font-display text-sub leading-none">
        Shortlists
      </h2>
      <p className="lede">
        Four tests on this pass, each with the subnets that pass it. A list is one test on the figures, not a verdict on a subnet. Press a
        subnet to see what stands out about it. A warning in red marks a subnet whose owner takes 33% or more of its emission.
      </p>
      <div className="shortlists-grid">
        {SHORTLISTS.map((list) => {
          const passing = shortlistRows(list, rows);
          const all = whole.has(list.id);
          const shown = all ? passing : passing.slice(0, SHORTLIST_FIRST);
          const lead = figure(list.lead);
          return (
            <section key={list.id} aria-labelledby={`short-${list.id}`} data-list={list.id} data-pass={passing.length} data-all={all ? "" : undefined}>
              <h3 id={`short-${list.id}`}>{list.title}</h3>
              <p className="test">{list.test}</p>
              <div>
                {passing.length ? (
                  <ol>
                    {shown.map((r) => {
                      const id = entryId(list.id, r.netuid);
                      const isOpen = open === id;
                      const warning = ownerWarning(r);
                      return (
                        <li key={r.netuid} data-entry-open={isOpen ? "" : undefined}>
                          <button
                            type="button"
                            className="short-entry"
                            data-entry={id}
                            aria-expanded={isOpen}
                            aria-controls={`why-${list.id}-${r.netuid}`}
                            onClick={() => setOpen((o) => toggleEntry(o, id))}
                          >
                            <span className="fig num">{r.netuid}</span>
                            <span className="min-w-0">
                              <span className="name" dir="auto">
                                {subnetName(r.name)}
                              </span>
                              <span className="line num">
                                <b className={lead.polar ? polarity(r[list.lead]) : ""}>{figureText(r, list.lead)}</b> {list.rest(r)}
                              </span>
                              {/* The open entry states it first in its list. */}
                              {warning && !isOpen ? (
                                <span className="line font-semibold text-down" data-warn="">
                                  Warning: {warning}
                                </span>
                              ) : null}
                            </span>
                          </button>
                          {isOpen ? <Why id={`why-${list.id}-${r.netuid}`} row={r} rows={rows} /> : null}
                        </li>
                      );
                    })}
                  </ol>
                ) : (
                  <p className="none" data-list-empty="">
                    No subnet passes this test in this pass.
                  </p>
                )}
                {passing.length ? (
                  <p className="count">
                    {num(passing.length)} {passing.length === 1 ? "subnet passes" : "subnets pass"}.{" "}
                    {passing.length > SHORTLIST_FIRST ? (
                      <button
                        type="button"
                        aria-expanded={all}
                        onClick={() => {
                          // An entry that the shorter list no longer shows is closed with it.
                          if (all) setOpen((o) => (o?.startsWith(`${list.id}:`) ? null : o));
                          setWhole((w) => {
                            const next = new Set(w);
                            if (!next.delete(list.id)) next.add(list.id);
                            return next;
                          });
                        }}
                      >
                        {all ? `Show the first ${SHORTLIST_FIRST}` : `Show all ${num(passing.length)}`}
                      </button>
                    ) : null}
                  </p>
                ) : null}
              </div>
            </section>
          );
        })}
      </div>
    </section>
  );
}
