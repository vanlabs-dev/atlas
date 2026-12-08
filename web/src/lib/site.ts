// The site's address and what every page tells a crawler or a link preview
// (audit 2026-12-07, M3-7). No "@/" import: the tests load this file.
import type { Metadata } from "next";
import { NAV } from "../components/boards.ts";

/** The host a visitor lands on: the bare domain redirects here. */
export const SITE_URL = "https://www.subnt.dev";
export const SITE_NAME = "subnt.dev";
export const SITE_TITLE = "subnt.dev: Atlas reads every Bittensor subnet";
export const SITE_DESCRIPTION =
  "Atlas is a self-hosted system on a Raspberry Pi. It reads the code of every Bittensor subnet, the chain and the market, and shows what changed.";

/** Every page of the site, home first. The sitemap is this list. */
export const PAGE_PATHS = ["/", ...NAV.map((b) => b.href)];

export const pageUrl = (path: string) => new URL(path, SITE_URL).href;

/**
 * One page's address and link card. A page that sets `openGraph` replaces the whole object
 * of its layout, so each page gets the full card from here. Paths are relative to
 * `metadataBase` in the root layout. No image: the card is text.
 */
export function pageMetadata(path: string, title?: string, description = SITE_DESCRIPTION): Metadata {
  return {
    ...(title ? { title } : {}),
    description,
    alternates: { canonical: path },
    openGraph: {
      type: "website",
      siteName: SITE_NAME,
      locale: "en_US",
      url: path,
      title: title ?? SITE_TITLE,
      description,
    },
    twitter: { card: "summary" },
  };
}

/** A board's page, or the screener: its name as the title, its question as the description. */
export function boardMetadata(href: string): Metadata {
  const board = NAV.find((b) => b.href === href);
  if (!board) throw new Error(`no board at ${href}`);
  return pageMetadata(board.href, board.label, board.question);
}
