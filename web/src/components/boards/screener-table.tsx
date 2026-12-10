"use client";

import { Fragment, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { SubnetLogo } from "@/components/subnet-logo";
import { WarnDot } from "@/components/warn-dot";
import type { LogoMap } from "@/data/logos-core";
import type { ScreenerNetwork, ScreenerRow } from "@/data/types";
import { num, polarity } from "@/lib/format";
import {
  COLUMNS,
  FIGURES,
  FILTERS,
  FIRST_TABLE,
  FLAGS,
  GROUPS,
  NO_SCREEN,
  VIEWS,
  ariaSort,
  cellText,
  figure,
  figureText,
  flagCount,
  flagReading,
  flagWords,
  inView,
  mark,
  openRow,
  ordinal,
  ownerWarning,
  pickColumn,
  pickView,
  poolScale,
  reasonText,
  rowPercentile,
  screenRows,
  sortAttr,
  sortRows,
  subnetName,
  toggleFilter,
  toggleRow,
  type Column,
  type ColumnId,
  type FigureGroup,
  type Mark,
  type OpenChoice,
  type Screen,
  type SortState,
  type TableState,
  type ViewId,
} from "@/lib/screener";
import { inShortlist, shortlist } from "@/lib/shortlists";

const subscribeHash = (cb: () => void) => {
  window.addEventListener("hashchange", cb);
  return () => window.removeEventListener("hashchange", cb);
};

const block = (n: number | null) => (n === null ? "block not recorded" : `block ${num(n)}`);

/** Where and when a group's inputs were read. */
function groupAt(group: FigureGroup, row: ScreenerRow, net: ScreenerNetwork): string {
  const chain = `Chain, ${block(net.blockNumber)}`;
  const panel = net.panelBlock === null ? "no provider panel in this pass" : `provider panel, ${block(net.panelBlock)}`;
  switch (group) {
    case "price":
    case "slippage":
      return chain;
    case "flow":
    case "supply":
      return `${chain}; ${panel}`;
    case "gate":
      return net.bar === null ? "No gate pass stored" : `Gate pass, ${block(net.barBlock)}; bar ${num(net.bar * 100, 3)}% of demand`;
    case "dereg":
      return `${chain}; ${panel}`;
    case "locks":
      return `Provider locks, ${block(row.lockBlock)}; chain supply, ${block(net.blockNumber)}`;
  }
}

const yesNo = (v: boolean | null) => (v === null ? "-" : v ? "Yes" : "No");

/** Every figure of one subnet: its value, source, block and percentile, or the reason it is absent. */
function Detail({ row, rows, network }: { row: ScreenerRow; rows: ScreenerRow[]; network: ScreenerNetwork }) {
  if (row.status === "conflicting") {
    return <p className="max-w-[60ch] text-ink-2">{reasonText("conflicting")} The pass stores the chain values; the next pass checks again.</p>;
  }
  const warning = ownerWarning(row);
  return (
    <div className="detail-grid">
      {warning ? (
        <p className="detail-wide font-semibold text-down" data-warn="">
          Warning: {warning}.
        </p>
      ) : null}
      {row.status === "chain-only" ? (
        <p className="detail-wide text-ink-2">The provider panel was not usable for this subnet in this pass. Figures that need it are absent.</p>
      ) : null}
      {GROUPS.map((g) => (
        <section key={g.id} aria-label={g.title}>
          <h3 className="font-semibold">{g.title}</h3>
          <p className="mt-0.5 text-small text-ink-3">{groupAt(g.id, row, network)}</p>
          <dl className="mt-3">
            {FIGURES.filter((f) => f.group === g.id).map((f) => {
              const value = row[f.key];
              const rank = rowPercentile(row, f.key, rows);
              const reason = row[f.reason];
              return (
                <div key={f.key} className="detail-fig" data-figure={f.key} data-absent={value === null ? "" : undefined}>
                  <dt>
                    {f.label}
                    <span className="block text-small text-ink-3">{typeof f.source === "string" ? f.source : f.source(row)}</span>
                  </dt>
                  <dd className="num text-right">
                    <span className={f.polar ? polarity(value) : ""}>{figureText(row, f.key)}</span>
                    {/* Where the figure stands among the subnets that have it: the dot's place on the line. */}
                    {rank === null ? null : (
                      <span className="rank-track" aria-hidden="true" data-rank={rank}>
                        <b style={{ left: `${rank}%` }} />
                      </span>
                    )}
                    <span className="block text-small text-ink-3">
                      {value === null ? reasonText(reason ?? "input-missing", f.days) : `${ordinal(rank ?? 0)} percentile`}
                    </span>
                  </dd>
                </div>
              );
            })}
            {g.id === "dereg" ? (
              <div className="detail-fig" data-figure="immune">
                <dt>
                  Immune from deregistration
                  <span className="block text-small text-ink-3">provider</span>
                </dt>
                <dd className="text-right">{yesNo(row.immune)}</dd>
              </div>
            ) : null}
          </dl>
          {g.note ? <p className="mt-3 text-small text-ink-3">{g.note}</p> : null}
        </section>
      ))}
      <section aria-label="Flags">
        <h3 className="font-semibold">Flags</h3>
        <p className="mt-0.5 text-small text-ink-3">State at {block(network.blockNumber)}</p>
        <ul className="mt-3">
          {FLAGS.map((f) => {
            const on = row[f.key];
            return (
              <li key={f.key} className="detail-fig" data-flag={f.key} data-on={on === null ? undefined : String(on)}>
                <span className={on ? "" : "text-ink-2"}>
                  {f.label}
                  <span className="block text-small text-ink-3">{f.source}</span>
                </span>
                <span className={`text-right ${on ? "font-semibold" : "text-ink-2"}`}>
                  {yesNo(on)}
                  {on && flagReading(f, row) ? `, ${flagReading(f, row)}` : ""}
                  {on === null ? <span className="block text-small text-ink-3">{reasonText("input-missing")}</span> : null}
                </span>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}

const th = "px-3.5 pb-3 align-bottom text-small font-normal text-ink-3";
const td = "whitespace-nowrap border-t border-rule px-3.5 py-3 align-middle"; // taste-skill-ignore: rules only in real tables (DESIGN.md)

/** The mark under a figure (src/lib/screener.ts, "the marks"). For the eye only: the figure is the text above it. */
function MarkView({ m }: { m: Mark }) {
  switch (m.kind) {
    case "bar":
      return (
        <span className="mark" data-mark="bar" aria-hidden="true">
          <i style={{ width: `${m.pct}%` }} />
        </span>
      );
    case "change":
      return (
        <span className="mark" data-mark="change" aria-hidden="true">
          <u style={{ left: "50%" }} />
          {m.side === "none" ? null : <i data-side={m.side} style={m.side === "down" ? { left: "auto", right: "50%", width: `${m.pct}%` } : { left: "50%", width: `${m.pct}%` }} />}
        </span>
      );
    case "gate":
      return (
        <span className="mark" data-mark="gate" aria-hidden="true">
          <u style={{ left: "50%" }} />
          <b data-under={m.under ? "" : undefined} style={{ left: `${m.at}%` }} />
        </span>
      );
    case "share":
      return (
        <span className="mark" data-mark="share" aria-hidden="true">
          <i data-warn={m.warn ? "" : undefined} style={{ width: `${m.pct}%` }} />
          {m.lines.map((l) => (
            <u key={l} style={{ left: `${l}%` }} />
          ))}
        </span>
      );
  }
}

function Header({ column, sort, off, onSort }: { column: Column; sort: SortState; off: boolean; onSort: () => void }) {
  const dir = ariaSort(sort, column.id);
  const first = column.id === "subnet";
  return (
    <th role="columnheader" scope="col" aria-sort={dir} data-off={off ? "" : undefined} className={`${th} ${first ? "text-left" : "text-right"}`}>
      <button type="button" title={column.hint} onClick={onSort} className={`sort ${dir ? "text-ink" : ""}`}>
        {column.label}
        {/* The mark keeps its room when the column is not the sort, so a re-sort moves nothing. */}
        <svg aria-hidden="true" viewBox="0 0 8 8" className="sort-mark" data-dir={dir}>
          <path d="M4 1.5 7 6.5H1Z" fill="currentColor" />
        </svg>
      </button>
    </th>
  );
}

const STATUS_NOTE: Partial<Record<ScreenerRow["status"], string>> = {
  conflicting: "Chain and provider disagree",
  "chain-only": "Chain figures only",
};

export function ScreenerTable({
  rows,
  network,
  logos,
  list,
  onClearList,
}: {
  rows: ScreenerRow[];
  network: ScreenerNetwork;
  logos: LogoMap;
  /** The shortlist whose test filters the table, by id, or null. */
  list: string | null;
  onClearList: () => void;
}) {
  // The view and the sort move together, so the column in order is always on screen (src/lib/screener.ts).
  const [state, setState] = useState<TableState>(FIRST_TABLE);
  const { view, sort } = state;
  const [screen, setScreen] = useState<Screen>(NO_SCREEN);
  // The one open panel is decided in src/lib/screener.ts from the hash (/screener#sn-64) and the
  // visitor's last action: the newer wins.
  const hash = useSyncExternalStore(subscribeHash, () => window.location.hash, () => "");
  const [choice, setChoice] = useState<OpenChoice | null>(null);
  // A panel opened with a pointer fades in. One opened with the keyboard or by a link is there at once.
  const [byPointer, setByPointer] = useState(false);
  const { open, source } = openRow(hash, (n) => rows.some((r) => r.netuid === n), choice);
  const top = useRef<HTMLDivElement>(null);

  // Looked up inside this table, not by document id: Next keeps visited pages alive off screen.
  const linked = source === "link" ? open : null;
  useEffect(() => {
    if (linked !== null) top.current?.querySelector(`[data-sn="${linked}"]`)?.scrollIntoView({ block: "start" });
  }, [linked]);

  const chosen = shortlist(list);
  // A subnet that a link named stays in the table whatever the filters say.
  const shown = sortRows(screenRows(rows, screen, chosen ? (r) => inShortlist(chosen, r) : null, linked), sort);
  const screened = screen.query.trim() !== "" || screen.filters.size > 0 || chosen !== null;
  const poolMax = poolScale(rows);
  const pick = (column: ColumnId) => setState((s) => pickColumn(s, column));

  return (
    <div ref={top} className="screener-bleed" data-open={open ?? ""} data-open-source={source} data-shown={shown.length}>
      {/* What to show: a search, five tests with the count that pass each, the shortlist's test when one is chosen, and the view. */}
      <div className="screener-tools">
        <input
          type="search"
          className="tool-search"
          placeholder="Name or number"
          aria-label="Find a subnet by name or number"
          value={screen.query}
          onChange={(e) => setScreen((s) => ({ ...s, query: e.target.value }))}
        />
        <div className="tool-filters" role="group" aria-label="Show only">
          {FILTERS.map((f) => (
            <button key={f.id} type="button" className="tool-chip" data-filter={f.id} aria-pressed={screen.filters.has(f.id)} onClick={() => setScreen((s) => toggleFilter(s, f.id))}>
              {f.label}
              <span className="num">{num(rows.filter(f.pass).length)}</span>
            </button>
          ))}
          {chosen ? (
            <button type="button" className="tool-chip" data-list-chip={chosen.id} aria-pressed="true" onClick={onClearList}>
              {chosen.title}
              <span className="sr-only">, remove this filter</span>
              <span aria-hidden="true">×</span>
            </button>
          ) : null}
        </div>
        <div className="tool-views" role="group" aria-label="Columns">
          {VIEWS.map((v) => (
            <button key={v.id} type="button" data-view={v.id} aria-pressed={v.id === view} onClick={() => setState((s) => pickView(s, v.id as ViewId))}>
              {v.title}
            </button>
          ))}
        </div>
        <p className="tool-count" aria-live="polite">
          <b className="num">{num(shown.length)}</b> of {num(rows.length)} subnets
        </p>
      </div>
      {/* On a phone the header row is not on screen, so the order is a native control. */}
      <div className="screener-order">
        <label htmlFor="screener-order">Order by</label>
        <select id="screener-order" value={sort.column} onChange={(e) => pick(e.target.value as ColumnId)}>
          {COLUMNS.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </select>
        <button type="button" onClick={() => pick(sort.column)}>
          {sort.dir === "desc" ? "Largest first" : "Smallest first"}
        </button>
      </div>
      {/* A sideways swipe at the table's end stays in the table: it does not turn into the browser's back gesture. */}
      <div className="overflow-x-auto overscroll-x-contain max-sm:overflow-visible">
        <table className="rowlist screener w-full border-collapse text-[15px]" role="table" data-sort={sortAttr(sort)} data-view={view}>
          <caption className="sr-only">One row per subnet. A row opens a panel with every figure of that subnet.</caption>
          <thead role="rowgroup">
            {/* Every column is in the table; the view decides which six are on show. */}
            <tr role="row">
              {COLUMNS.map((c) => (
                <Header key={c.id} column={c} sort={sort} off={!inView(view, c.id)} onSort={() => pick(c.id)} />
              ))}
            </tr>
          </thead>
          <tbody role="rowgroup">
            {shown.length === 0 ? (
              <tr role="row" className="screener-none">
                <td role="cell" colSpan={COLUMNS.length} data-rows-none="">
                  No subnet passes {screened ? "this search and these filters" : "in this pass"}.{" "}
                  {screened ? (
                    <button
                      type="button"
                      onClick={() => {
                        setScreen(NO_SCREEN);
                        onClearList();
                      }}
                    >
                      Show all {num(rows.length)}
                    </button>
                  ) : null}
                </td>
              </tr>
            ) : null}
            {shown.map((r) => {
              const isOpen = open === r.netuid;
              const note = STATUS_NOTE[r.status];
              const flags = flagCount(r);
              const words = flagWords(r);
              const warning = ownerWarning(r);
              return (
                <Fragment key={r.netuid}>
                  <tr
                    id={`sn-${r.netuid}`}
                    role="row"
                    data-sn={r.netuid}
                    data-status={r.status}
                    data-row-open={isOpen ? "" : undefined}
                    data-warn={warning ? "" : undefined}
                    className="screener-row"
                    onClick={(e) => {
                      // A drag that selects text is not a press on the row.
                      if (window.getSelection()?.toString()) return;
                      // A click from the keyboard has no click count.
                      setByPointer(e.detail > 0);
                      setChoice({ netuid: toggleRow(open, r.netuid), atHash: window.location.hash });
                    }}
                  >
                    <td role="cell" data-cell="subnet" className={`${td} text-left`}>
                      {/* The row's control for the keyboard and assistive technology; its click reaches the row's handler. */}
                      <button type="button" aria-expanded={isOpen} aria-controls={`sn-${r.netuid}-panel`} className="row-open">
                        <span className="row-id num">{r.netuid}</span>
                        {/* dir: a right-to-left name keeps its own order beside the netuid. title: the whole name, when the column cuts it. */}
                        <span className="row-title">
                          <SubnetLogo netuid={r.netuid} name={r.name} logo={logos[r.netuid]} />
                          <span className="row-name" dir="auto" title={subnetName(r.name)}>
                            {subnetName(r.name)}
                          </span>
                          <WarnDot warning={warning} />
                        </span>
                        {/* The set flags in words; a row with no flag read has its note instead. */}
                        {/* The owner warning stands first, in red, so a cut line still shows it. */}
                        {words ? (
                          <span className="row-flags" title={warning ? `Warning: ${warning}${words === "no flags" ? "" : `, ${words}`}` : words}>
                            {warning ? <span className="row-warn">{ownerWarning(r, true)}</span> : null}
                            <span className="row-rest">{warning ? (words === "no flags" ? "" : `, ${words}`) : words}</span>
                          </span>
                        ) : null}
                      </button>
                      {note ? <small className="row-note">{note}</small> : null}
                    </td>
                    {COLUMNS.slice(1).map((c) => {
                      const f = c.id === "flags" || c.id === "subnet" ? null : figure(c.id);
                      // The column the table is ordered by is in ink; the others step back. Colour only: a weight would move the columns on a re-sort.
                      const rest = c.id === sort.column ? "text-ink" : c.id === "flags" && !flags ? "text-ink-3" : "text-ink-2";
                      const tone = (f?.polar ? polarity(r[f.key]) : "") || rest;
                      const m = mark(r, c.id, poolMax);
                      return (
                        <td
                          key={c.id}
                          role="cell"
                          data-cell="fig"
                          data-col={c.id}
                          data-label={c.label}
                          data-off={inView(view, c.id) ? undefined : ""}
                          data-sorted={c.id === sort.column ? "" : undefined}
                          className={`${td} num text-right ${tone}`}
                        >
                          {cellText(r, c.id)}
                          {m ? <MarkView m={m} /> : null}
                        </td>
                      );
                    })}
                  </tr>
                  {isOpen ? (
                    <tr id={`sn-${r.netuid}-panel`} role="row" className="screener-panel" data-panel={r.netuid} data-enter={byPointer && source === "visitor" ? "" : undefined}>
                      <td role="cell" colSpan={COLUMNS.length}>
                        <Detail row={r} rows={rows} network={network} />
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
