"use client"; // An error boundary must be a client component.

import Link from "next/link";
import { useEffect } from "react";

// What a visitor sees when a page throws while it renders, in place of a
// blank screen. It sits inside the root layout, so the top bar, the footer
// and the tabs stay. A board the store returns with a wrong type does not
// come here: that is a failed read, and the last good page stays
// (src/data/source-core.ts). No board data is shown, and the error's own
// text is not shown: in production Next replaces it with a reference.
export default function PageError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  const digest = error instanceof Error && "digest" in error && typeof error.digest === "string" ? error.digest : null;

  return (
    <main className="wrap">
      <section aria-labelledby="page-error-title" className="pb-12 pt-[clamp(48px,8vw,112px)]">
        <h1 id="page-error-title" className="font-display text-section leading-none tracking-[-0.02em]">
          This page did not load
        </h1>
        <p role="alert" className="mt-5 max-w-[52ch] text-lead text-ink-2">
          An error stopped the page while it was drawn. The data Atlas published is not affected.
        </p>
        <div className="mt-8 flex flex-wrap items-baseline gap-x-8 gap-y-2 text-body">
          <button
            type="button"
            onClick={() => retry()}
            className="py-3 font-semibold underline decoration-ink-3 decoration-1 underline-offset-[5px] transition-colors duration-150 hover:decoration-current"
          >
            Try again
          </button>
          <Link
            href="/"
            className="py-3 font-semibold underline decoration-ink-3 decoration-1 underline-offset-[5px] transition-colors duration-150 hover:decoration-current"
          >
            Go to the home page
          </Link>
        </div>
        {digest ? <p className="mt-6 text-small text-ink-3">Reference {digest}</p> : null}
      </section>
    </main>
  );
}
