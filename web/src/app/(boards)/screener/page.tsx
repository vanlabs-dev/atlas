import type { Metadata } from "next";
import { BoardHeader } from "@/components/board-header";
import { ScreenerShortlists } from "@/components/boards/screener-shortlists";
import { ScreenerTable } from "@/components/boards/screener-table";
import { WarnDot, WarnLegend } from "@/components/warn-dot";
import { getScreener } from "@/data/screener";
import { day, num, signed } from "@/lib/format";
import { BAR_MODE, usd } from "@/lib/network";
import { SCREENER_STALE_HOURS, changeText, changeWarns, listedChanges, reasonText, subnetName, warnedSubnets } from "@/lib/screener";
import { boardMetadata } from "@/lib/site";

export const metadata: Metadata = boardMetadata("/screener");

const when = (iso: string) =>
  `${new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC`;
const plural = (n: number, one: string, many: string) => `${num(n)} ${n === 1 ? one : many}`;

export default async function ScreenerPage() {
  const { generatedAt, readAt, data } = await getScreener();
  const { network: n, rows } = data;
  const changes = data.changes === null ? null : listedChanges(data.changes);
  const rowOf = new Map(rows.map((r) => [r.netuid, r]));
  const warned = warnedSubnets(rows);

  const trend =
    n.median7dPct === null
      ? `${plural(n.subnetCount, "subnet", "subnets")} in this pass.`
      : `The median subnet price moved ${signed(n.median7dPct, 1, "%")} in 7 days${
          n.breadthPct === null ? "" : `, and ${num(n.breadthPct, 0)}% of subnets trade above their price of 30 days ago`
        }.`;
  const finding = `${trend} Flow and chain-buy figures are estimates.`;

  const passLine = [
    `Chain block ${num(n.blockNumber)}; ${n.panelBlock === null ? "no provider panel in this pass" : `provider panel block ${num(n.panelBlock)}`}.`,
    n.conflictingCount > 0 ? `${plural(n.conflictingCount, "subnet has", "subnets have")} no figures: chain and provider disagree.` : "",
    n.chainOnlyCount > 0 ? `${plural(n.chainOnlyCount, "subnet shows", "subnets show")} chain figures only.` : "",
  ]
    .filter(Boolean)
    .join(" ");

  const strip = [
    {
      value: n.rootMargin === null ? "-" : signed(n.rootMargin, 3),
      label: "root regime margin",
      note:
        n.rootMargin === null
          ? reasonText(n.rootMarginReason ?? "input-missing")
          : `At 0 or below, the chain recycles all root alpha. Chain, block ${num(n.blockNumber)}`,
    },
    {
      value: n.breadthPct === null ? "-" : `${num(n.breadthPct, 0)}%`,
      label: "of subnets priced above 30 days ago",
      note: n.breadthPct === null ? reasonText(n.breadthReason ?? "history-short", 30) : "among subnets with a 30-day price",
    },
    { value: usd(n.taoUsd), label: "TAO in USD", note: n.taoUsdDate ? `daily close of ${day(n.taoUsdDate)}` : "no close stored" },
    {
      value: n.bar === null ? "-" : `${num(n.bar * 100, 2)}%`,
      label: "emission gate bar, as a share of demand",
      note:
        n.bar === null
          ? reasonText("gate-inactive")
          : `${n.barMode ? (BAR_MODE[n.barMode] ?? n.barMode) : "Mode not recorded"}; block ${num(n.barBlock)}${n.barActive === false ? "; gate off" : ""}`,
    },
    {
      value: num(n.subnetCount),
      label: `${n.subnetCount === 1 ? "subnet" : "subnets"} registered${n.subnetLimit === null ? "" : `, of ${num(n.subnetLimit)} slots`}`,
      note: n.subnetLimitBlock === null ? `chain, block ${num(n.blockNumber)}` : `limit read at block ${num(n.subnetLimitBlock)}`,
    },
  ];

  return (
    <>
      <BoardHeader title="Subnet screener" finding={finding} at={generatedAt} readAt={readAt} staleAfterHours={SCREENER_STALE_HOURS}>
        <p className="mt-1 text-small text-ink-3" data-pass-block={n.blockNumber}>
          {passLine}
        </p>
        <WarnLegend show={Object.keys(warned).length > 0} className="mt-4" />
      </BoardHeader>

      <dl aria-label="Network" className="strip">
        {strip.map((k) => (
          <div key={k.label}>
            <dd className="num font-display text-[clamp(36px,3.6vw,56px)] leading-[0.9]">{k.value}</dd>
            <dt className="mt-2 max-w-[26ch] text-ink-2">{k.label}</dt>
            <dd className="mt-1 text-small text-ink-3">{k.note}</dd>
          </div>
        ))}
      </dl>

      {rows.length ? <ScreenerShortlists rows={rows} /> : null}

      <section aria-labelledby="changes-title" className="mt-[clamp(56px,7vw,96px)]">
        <h2 id="changes-title" className="font-display text-sub leading-none">
          Changed in 24 hours
        </h2>
        {changes === null ? (
          <p className="mt-4 max-w-[60ch] text-ink-2" data-changes="unavailable">
            No comparison pass exists, so changes cannot be listed.{" "}
            {n.changesReason === "history-gap" ? "No pass from about 24 hours ago is stored." : "The stored passes do not go back 24 hours yet."}
          </p>
        ) : changes.length === 0 ? (
          <p className="mt-4 max-w-[60ch] text-ink-2" data-changes="none">
            No flag, owner, name or gate state changed{n.changesSince ? ` since the pass of ${when(n.changesSince)}` : ""}.
          </p>
        ) : (
          <>
            <p className="mt-4 text-ink-2">
              {plural(changes.length, "change", "changes")}
              {n.changesSince ? ` since the pass of ${when(n.changesSince)}` : ""}.
            </p>
            <ul className="changes" data-changes="listed">
              {changes.map((c, i) => (
                <li key={i}>
                  <a href={`#sn-${c.netuid}`}>
                    <span className="num text-ink-3">{c.netuid}</span>
                    <span className="min-w-0">
                      <span className="font-semibold" dir="auto">
                        {subnetName(c.name)}
                      </span>
                      <WarnDot warning={warned[c.netuid]} />
                      <span className={`block ${changeWarns(c) ? "font-semibold text-down" : "text-ink-2"}`} data-warn={changeWarns(c) ? "" : undefined}>
                        {changeText(c, rowOf.get(c.netuid))}
                      </span>
                    </span>
                  </a>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section aria-labelledby="table-title" className="mt-[clamp(56px,7vw,96px)]">
        <h2 id="table-title" className="font-display text-sub leading-none">
          All subnets
        </h2>
        {rows.length ? (
          <>
            <p className="mb-6 mt-4 max-w-[64ch] text-ink-2">
              A row opens every figure of that subnet, with its source, its block and its percentile among subnets. A dash is a figure that could
              not be given; the panel says why. Flow and chain buys are estimates from hourly samples.
            </p>
            <ScreenerTable rows={rows} network={n} />
          </>
        ) : (
          <p className="mt-4 max-w-[64ch] text-ink-2" data-rows="none">
            This pass stored no subnet. The next hourly pass replaces it.
          </p>
        )}
      </section>
    </>
  );
}
