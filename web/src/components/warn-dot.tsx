import { OWNER_SHARE_WARN_PCT } from "@/lib/screener";

/**
 * The owner share warning as a dot after a subnet's name, on every page
 * (DESIGN.md, "The warning dot"). `warning` is the words of
 * `ownerWarning`, or nothing for a subnet with no warning: the dot is
 * then not rendered. An `i`, not a span: the phone lists style the
 * spans of a name cell.
 */
export function WarnDot({ warning }: { warning: string | null | undefined }) {
  if (!warning) return null;
  return <i className="warn-dot" role="img" aria-label={`Warning: ${warning}`} title={`Warning: ${warning}`} data-warn-dot="" />;
}

/** What the dot means, once, near the top of a page that shows one. */
export function WarnLegend({ show, className = "" }: { show: boolean; className?: string }) {
  if (!show) return null;
  return (
    <p className={`warn-legend ${className}`} data-warn-legend="">
      <i className="warn-dot" aria-hidden="true" />
      {`A red dot after a name is a warning: the owner takes ${OWNER_SHARE_WARN_PCT}% of that subnet's emission, the most the chain allows.`}
    </p>
  );
}
