import type { Metadata } from "next";
import { Figures } from "@/components/board-shell";
import { BoardHeader } from "@/components/board-header";
import { MiningTable } from "@/components/boards/mining-table";
import { WarnLegend } from "@/components/warn-dot";
import { getLogos } from "@/data/logos";
import { getMining } from "@/data/mining";
import { getWarned } from "@/data/warnings";
import { headline, order, readBlock } from "@/lib/mining";
import { boardMetadata } from "@/lib/site";

export const metadata: Metadata = boardMetadata("/mining");

export default async function MiningPage() {
  const [{ generatedAt, readAt, data }, warned, logos] = await Promise.all([getMining(), getWarned(), getLogos()]);
  const rows = order(data);
  const block = readBlock(rows);
  const fullBurn = rows.filter((r) => (r.minerBurnPct ?? 0) >= 99.95).length;
  const at = block === null ? "the read block" : `block ${block.toLocaleString("en-GB")}`;

  const notes = [
    ["Rank", `Atlas's order from a model, not a quote: what one new independent miner would earn if paid like the lower quarter of the independent miners in that pass, or an equal share if that is lower, at the spot price of ${at}, after the slippage of selling the subnet's daily emission and after hardware cost. Atlas publishes the order, not the figures. Cut subnets follow, with the reason.`],
    ["Code", "From a scan of the miner code. Atlas never runs it. \"No GPU code found\" means the scan found none, not that a CPU is enough."],
    ["Burn", `Share of miner emission the subnet burns. ${fullBurn} subnets burn all of it.`],
    ["Top earner", "Share taken by the single largest miner, not counting the subnet owner."],
  ];

  return (
    <>
      <BoardHeader title="Mining triage" finding={headline(rows)} at={generatedAt} readAt={readAt}>
        <WarnLegend show={rows.some((r) => warned[r.netuid])} className="mt-4" />
      </BoardHeader>
      <MiningTable rows={rows} warned={warned} logos={logos} />
      <div className="mt-[clamp(72px,9vw,120px)] grid gap-12 lg:grid-cols-[4fr_8fr] lg:gap-16">
        <Figures
          items={[
            { value: rows.filter((r) => r.rank !== null).length, label: "ranked by Atlas" },
            { value: rows.filter((r) => r.verdict === "possible").length, label: "with no GPU code found" },
            { value: rows.filter((r) => r.verdict === "needs-gpu").length, label: "that need a GPU" },
            { value: fullBurn, label: "that burn all miner emission" },
          ]}
        />
        <section aria-labelledby="read-title">
          <h2 id="read-title" className="font-display text-sub leading-none">
            How to read it
          </h2>
          <dl className="mt-8 grid gap-x-12 gap-y-6 sm:grid-cols-2">
            {notes.map(([term, text]) => (
              <div key={term}>
                <dt className="font-medium">{term}</dt>
                <dd className="mt-1 text-ink-2">{text}</dd>
              </div>
            ))}
          </dl>
        </section>
      </div>
    </>
  );
}
