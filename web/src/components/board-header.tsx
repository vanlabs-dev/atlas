import type { ReactNode } from "react";
import { DataAge } from "./data-age";

// Title of a board: what it is, its one finding, and the data age.
export function BoardHeader({
  title,
  finding,
  at,
  readAt,
  staleAfterHours,
  compact,
  children,
}: {
  title: string;
  finding: string;
  at: string;
  readAt: string;
  /** The page's own stale bound; the boards' 48 hours when left out. */
  staleAfterHours?: number;
  /** A working screen: a small title, so the board itself starts on the first screen (DESIGN.md, "Screener"). */
  compact?: boolean;
  children?: ReactNode;
}) {
  return (
    <header className={compact ? "pb-7 pt-[clamp(28px,3.4vw,44px)]" : "pb-12 pt-[clamp(48px,8vw,112px)]"}>
      <h1 className={`font-display leading-none ${compact ? "text-[clamp(28px,2.3vw,34px)] tracking-[-0.03em]" : "text-section tracking-[-0.02em]"}`}>{title}</h1>
      <p className={compact ? "mt-3 max-w-[76ch] text-[17px] leading-snug text-ink-2" : "mt-5 max-w-[52ch] text-lead text-ink-2"}>{finding}</p>
      <div className="mt-4">
        <DataAge at={at} readAt={readAt} staleAfterHours={staleAfterHours} />
      </div>
      {children}
    </header>
  );
}
