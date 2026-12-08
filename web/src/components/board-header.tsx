import type { ReactNode } from "react";
import { DataAge } from "./data-age";

// Title of a board: what it is, its one finding, and the data age.
export function BoardHeader({
  title,
  finding,
  at,
  readAt,
  staleAfterHours,
  children,
}: {
  title: string;
  finding: string;
  at: string;
  readAt: string;
  /** The page's own stale bound; the boards' 48 hours when left out. */
  staleAfterHours?: number;
  children?: ReactNode;
}) {
  return (
    <header className="pb-12 pt-[clamp(48px,8vw,112px)]">
      <h1 className="font-display text-section leading-none tracking-[-0.02em]">{title}</h1>
      <p className="mt-5 max-w-[52ch] text-lead text-ink-2">{finding}</p>
      <div className="mt-4">
        <DataAge at={at} readAt={readAt} staleAfterHours={staleAfterHours} />
      </div>
      {children}
    </header>
  );
}
