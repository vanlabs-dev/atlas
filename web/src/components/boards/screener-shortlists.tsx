"use client";

import { useState } from "react";
import { SubnetLogo } from "@/components/subnet-logo";
import type { LogoMap } from "@/data/logos-core";
import type { ScreenerRow } from "@/data/types";
import { num, polarity } from "@/lib/format";
import { OWNER_SHARE_WARN_PCT, figure, figureText, subnetName, warnedSubnets } from "@/lib/screener";
import { SHORTLISTS, SHORTLIST_FIRST, entryId, entryShare, shortlistRows, standouts, toggleEntry, type OpenEntry } from "@/lib/shortlists";

/** What stands out about one subnet, under its entry. */
function Why({ id, row, rows }: { id: string; row: ScreenerRow; rows: ScreenerRow[] }) {
  const items = standouts(row, rows);
  return (
    <div id={id} className="short-why" data-why={row.netuid}>
      <h4 className="font-semibold">What stands out</h4>
      {items.length ? (
        <ul>
          {items.map((s) => (
            <li key={s.id} data-standout={s.id}>
              <span>{s.label}</span>
              {s.value ? <b className={`num ${polarity(s.polar)}`}>{s.value}</b> : null}
              <span className="rank num">{s.rank}</span>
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
export function ScreenerShortlists({
  rows,
  logos,
  filter,
  onFilter,
}: {
  rows: ScreenerRow[];
  logos: LogoMap;
  /** The list whose test filters the table, by id, or null. */
  filter: string | null;
  onFilter: (id: string | null) => void;
}) {
  const [open, setOpen] = useState<OpenEntry>(null);
  const [whole, setWhole] = useState<ReadonlySet<string>>(new Set());
  const leftOut = Object.keys(warnedSubnets(rows)).length;

  return (
    <section aria-labelledby="shortlists-title" className="shortlists" data-open={open ?? ""}>
      <h2 id="shortlists-title" className="font-display text-sub leading-none">
        Shortlists
      </h2>
      <p className="lede">
        Four tests on this pass, each with the subnets that pass it. A list is one test on the figures, not a verdict on a subnet. Press a
        subnet to see what stands out about it; a bar is its figure against the list&apos;s first.{" "}
        <span data-left-out={leftOut}>
          {leftOut === 0
            ? `A subnet whose owner takes ${OWNER_SHARE_WARN_PCT}% of its emission, the most the chain allows, is left out of every list.`
            : `${num(leftOut)} ${leftOut === 1 ? "subnet is" : "subnets are"} left out of every list: the owner takes ${OWNER_SHARE_WARN_PCT}% of the emission, the most the chain allows.`}
        </span>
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
                            {/* The row's fill is its figure against the list's first. */}
                            <i className="fill" aria-hidden="true" style={{ width: `${entryShare(list, r, passing)}%` }} />
                            <span className="fig num">{r.netuid}</span>
                            <span className="min-w-0">
                              <span className="name">
                                <SubnetLogo netuid={r.netuid} name={r.name} logo={logos[r.netuid]} />
                                <span dir="auto">{subnetName(r.name)}</span>
                              </span>
                              <span className="line num">{list.rest(r)}</span>
                            </span>
                            <b className={`val num ${lead.polar ? polarity(r[list.lead]) : ""}`}>{figureText(r, list.lead)}</b>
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
                    <span>
                      {num(passing.length)} {passing.length === 1 ? "passes" : "pass"}.
                    </span>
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
                    <button type="button" data-list-filter={list.id} aria-pressed={filter === list.id} onClick={() => onFilter(filter === list.id ? null : list.id)}>
                      {filter === list.id ? "Remove the table filter" : "Filter the table"}
                    </button>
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
