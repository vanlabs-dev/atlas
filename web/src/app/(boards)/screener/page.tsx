import type { Metadata } from "next";
import { BoardHeader } from "@/components/board-header";
import { ScreenerBoard } from "@/components/boards/screener-board";
import { SubnetLogo } from "@/components/subnet-logo";
import { WarnDot, WarnLegend } from "@/components/warn-dot";
import { getLogos } from "@/data/logos";
import { getScreener } from "@/data/screener";
import { day, num, polarity, signed } from "@/lib/format";
import { BAR_MODE, usd } from "@/lib/network";
import { SCREENER_STALE_HOURS, changeText, changeWarns, groupChanges, reasonText, subnetName, warnedSubnets } from "@/lib/screener";
import { boardMetadata } from "@/lib/site";

export const metadata: Metadata = boardMetadata("/screener");

const when = (iso: string) =>
  `${new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC`;
const plural = (n: number, one: string, many: string) => `${num(n)} ${n === 1 ? one : many}`;

export default async function ScreenerPage() {
  const [{ generatedAt, readAt, data }, logos] = await Promise.all([getScreener(), getLogos()]);
  const { network: n, rows } = data;
  const groups = data.changes === null ? null : groupChanges(data.changes);
  const rowOf = new Map(rows.map((r) => [r.netuid, r]));
  const warned = warnedSubnets(rows);

  const trend =
    n.median7dPct === null
      ? `${plural(n.subnetCount, "subnet", "subnets")} in this pass.`
      : `The median subnet price moved ${signed(n.median7dPct, 1, "%")} in 7 days${
          n.breadthPct === null ? "" : `, and ${num(n.breadthPct, 0)}% of subnets trade above their price of 30 days ago`
        }.`;
  const warnedCount = Object.keys(warned).length;
  const finding = `${trend}${warnedCount ? ` ${plural(warnedCount, "subnet carries", "subnets carry")} the owner warning.` : ""} Flow and chain-buy figures are estimates.`;

  const passLine = [
    `Chain block ${num(n.blockNumber)}; ${n.panelBlock === null ? "no provider panel in this pass" : `provider panel block ${num(n.panelBlock)}`}.`,
    n.conflictingCount > 0 ? `${plural(n.conflictingCount, "subnet has", "subnets have")} no figures: chain and provider disagree.` : "",
    n.chainOnlyCount > 0 ? `${plural(n.chainOnlyCount, "subnet shows", "subnets show")} chain figures only.` : "",
  ]
    .filter(Boolean)
    .join(" ");

  // Six figures of the whole network, in one strip. The first is the page's finding as a figure.
  const strip: { label: string; value: string; tone?: string; note: string }[] = [
    {
      label: "Median price, 7 days",
      value: n.median7dPct === null ? "-" : signed(n.median7dPct, 1, "%"),
      tone: polarity(n.median7dPct),
      note: "the median subnet",
    },
    {
      label: "Above their 30-day price",
      value: n.breadthPct === null ? "-" : `${num(n.breadthPct, 0)}%`,
      note: n.breadthPct === null ? reasonText(n.breadthReason ?? "history-short", 30) : "of subnets with a 30-day price",
    },
    { label: "TAO in USD", value: usd(n.taoUsd), note: n.taoUsdDate ? `daily close of ${day(n.taoUsdDate)}` : "no close stored" },
    {
      label: "Emission gate bar",
      value: n.bar === null ? "-" : `${num(n.bar * 100, 2)}%`,
      note:
        n.bar === null
          ? reasonText("gate-inactive")
          : `share of emission. ${n.barMode ? (BAR_MODE[n.barMode] ?? n.barMode) : "Mode not recorded"}; block ${num(n.barBlock)}${n.barActive === false ? "; gate off" : ""}`,
    },
    {
      label: n.subnetCount === 1 ? "Subnet registered" : "Subnets registered",
      value: num(n.subnetCount),
      note: `${n.subnetLimit === null ? "" : `of ${num(n.subnetLimit)} slots; `}${n.subnetLimitBlock === null ? `chain, block ${num(n.blockNumber)}` : `limit read at block ${num(n.subnetLimitBlock)}`}`,
    },
    {
      label: "Root regime margin",
      value: n.rootMargin === null ? "-" : signed(n.rootMargin, 3),
      note:
        n.rootMargin === null
          ? reasonText(n.rootMarginReason ?? "input-missing")
          : `At 0 or below, the chain recycles all root alpha. Chain, block ${num(n.blockNumber)}`,
    },
  ];

  const changeList = (
    <section aria-labelledby="changes-title" className="mt-[clamp(48px,6vw,80px)]">
      <h2 id="changes-title" className="font-display text-sub leading-none">
        Changed in 24 hours
      </h2>
      {groups === null ? (
        <p className="mt-4 max-w-[60ch] text-ink-2" data-changes="unavailable">
          No comparison pass exists, so changes cannot be listed.{" "}
          {n.changesReason === "history-gap" ? "No pass from about 24 hours ago is stored." : "The stored passes do not go back 24 hours yet."}
        </p>
      ) : groups.length === 0 ? (
        <p className="mt-4 max-w-[60ch] text-ink-2" data-changes="none">
          No flag, owner, name or gate state changed{n.changesSince ? ` since the pass of ${when(n.changesSince)}` : ""}.
        </p>
      ) : (
        <>
          <p className="mt-4 text-ink-2">
            {plural(groups.reduce((sum, g) => sum + g.entries.length, 0), "change", "changes")} on {plural(groups.length, "subnet", "subnets")}
            {n.changesSince ? ` since the pass of ${when(n.changesSince)}` : ""}.
          </p>
          {/* One entry per subnet, the subnets with a warning first. */}
          <ul className="changes" data-changes="listed">
            {groups.map((g) => (
              <li key={g.netuid} data-change-group={g.netuid}>
                <a href={`#sn-${g.netuid}`}>
                  <span className="num text-ink-3">{g.netuid}</span>
                  <span className="min-w-0">
                    <SubnetLogo netuid={g.netuid} name={g.name} logo={logos[g.netuid]} />
                    <span className="font-semibold" dir="auto">
                      {subnetName(g.name)}
                    </span>
                    <WarnDot warning={warned[g.netuid]} />
                    {g.entries.map((c, i) => (
                      <span key={i} className={`block ${changeWarns(c) ? "font-semibold text-down" : "text-ink-2"}`} data-change={c.kind} data-warn={changeWarns(c) ? "" : undefined}>
                        {changeText(c, rowOf.get(c.netuid))}
                      </span>
                    ))}
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );

  return (
    <>
      <BoardHeader title="Subnet screener" finding={finding} at={generatedAt} readAt={readAt} staleAfterHours={SCREENER_STALE_HOURS} compact>
        <p className="mt-1 text-small text-ink-3" data-pass-block={n.blockNumber}>
          {passLine}
        </p>
        <WarnLegend show={warnedCount > 0} className="wide mt-3" />
      </BoardHeader>

      <dl aria-label="Network" className="strip">
        {strip.map((k) => (
          <div key={k.label}>
            <dt>{k.label}</dt>
            <dd className={`strip-value num ${k.tone ?? ""}`}>{k.value}</dd>
            <dd className="strip-note">{k.note}</dd>
          </div>
        ))}
      </dl>

      {rows.length ? (
        <ScreenerBoard rows={rows} network={n} logos={logos}>
          {changeList}
        </ScreenerBoard>
      ) : (
        <>
          {changeList}
          <section aria-labelledby="table-title" className="mt-[clamp(56px,7vw,96px)]">
            <h2 id="table-title" className="font-display text-sub leading-none">
              All subnets
            </h2>
            <p className="mt-4 max-w-[64ch] text-ink-2" data-rows="none">
              This pass stored no subnet. The next hourly pass replaces it.
            </p>
          </section>
        </>
      )}
    </>
  );
}
