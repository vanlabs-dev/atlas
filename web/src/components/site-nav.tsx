"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { sitePath } from "@/state/site-path";
import { NAV } from "./boards";

/** The screener and the four boards in the top bar, from md up. */
export function SiteNav() {
  const pathname = sitePath(usePathname());
  return (
    <nav aria-label="Main">
      <ul className="flex gap-x-7 text-[15px] font-semibold">
        {NAV.map((b) => {
          const on = pathname === b.href;
          return (
            <li key={b.href}>
              <Link
                href={b.href}
                aria-current={on ? "page" : undefined}
                className={`relative inline-block py-1 transition-colors duration-150 ${on ? "text-ink" : "text-ink-2 hover:text-ink"}`}
              >
                {b.short}
                {on ? <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-0.5 bg-accent" /* taste-skill-ignore: 2px accent tab line (DESIGN.md) */ /> : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

const TABS = [{ href: "/", short: "Home" }, ...NAV];

/**
 * The phone's bottom bar: home, the screener and the four boards, in thumb reach on every page. A plain
 * bar one tone above the page, text only; the accent line marks the page on show, as in the
 * top bar. Hidden from md up, where SiteNav takes over.
 */
export function SiteTabs() {
  const pathname = sitePath(usePathname());
  return (
    <nav aria-label="Pages" className="fixed inset-x-0 bottom-0 z-30 bg-s2 pb-[env(safe-area-inset-bottom)] md:hidden">
      {/* Six labels do not fit six equal tabs below 390px: each tab takes its label's width and a share of the rest. */}
      <ul className="mx-auto flex max-w-[560px] px-[max(10px,env(safe-area-inset-left))] text-[clamp(11.5px,3.6vw,13px)] font-semibold">
        {TABS.map((t) => {
          const on = pathname === t.href;
          return (
            <li key={t.href} className="min-w-11 flex-auto">
              <Link
                href={t.href}
                aria-current={on ? "page" : undefined}
                className={`flex h-(--tabbar-h) items-stretch justify-center transition-colors duration-150 active:bg-rule ${on ? "text-ink" : "text-ink-2"}`}
              >
                <span className="relative flex items-center">
                  {t.short}
                  {on ? <span aria-hidden="true" className="absolute inset-x-0 top-0 h-0.5 bg-accent" /* taste-skill-ignore: 2px accent tab line (DESIGN.md) */ /> : null}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
