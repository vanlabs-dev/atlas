"use client";

import { useRef, useState, type ReactNode } from "react";
import type { LogoMap } from "@/data/logos-core";
import type { ScreenerNetwork, ScreenerRow } from "@/data/types";
import { ScreenerShortlists } from "./screener-shortlists";
import { ScreenerTable } from "./screener-table";

/**
 * The shortlists and the table, which share one choice: the shortlist whose test filters the
 * table. `children` is what stands between them on the page (the change list).
 */
export function ScreenerBoard({ rows, network, logos, children }: { rows: ScreenerRow[]; network: ScreenerNetwork; logos: LogoMap; children: ReactNode }) {
  const [list, setList] = useState<string | null>(null);
  const table = useRef<HTMLElement>(null);
  return (
    <>
      <ScreenerShortlists
        rows={rows}
        logos={logos}
        filter={list}
        onFilter={(id) => {
          setList(id);
          // The visitor asked for the table: bring it to them. No animation: the page's scroll is theirs.
          if (id !== null) table.current?.scrollIntoView({ block: "start" });
        }}
      />
      {children}
      <section ref={table} aria-labelledby="table-title" className="screener-section mt-[clamp(56px,7vw,96px)]" data-list-filter={list ?? ""}>
        <h2 id="table-title" className="font-display text-sub leading-none">
          All subnets
        </h2>
        <p className="mb-5 mt-4 max-w-[72ch] text-ink-2">
          Search, or switch on a test.{" "}
          <span className="max-sm:hidden">Market, Trading and Risk each show six figures; the line under a figure shows its size. </span>A row opens
          every figure of that subnet, with its source, its block and its percentile. A dash is a figure that could not be given; the panel says
          why. Flow and chain buys are estimates from hourly samples.
        </p>
        <ScreenerTable rows={rows} network={network} logos={logos} list={list} onClearList={() => setList(null)} />
      </section>
    </>
  );
}
