export interface BoardLink {
  href: string;
  label: string;
  short: string;
  question: string;
}

// The four boards, in reading order. One list for every nav on the site.
export const BOARDS: BoardLink[] = [
  { href: "/mining", label: "Mining triage", short: "Mining", question: "Where can a new miner still earn?" },
  { href: "/fleet", label: "Fleet attention", short: "Fleet", question: "Whose code moved, and does price agree?" },
  { href: "/network", label: "Network pulse", short: "Network", question: "How is the whole chain doing?" },
  { href: "/upgrades", label: "Runtime upgrades", short: "Upgrades", question: "How often does the chain runtime change?" },
];

/** The subnet screener: a page of its own, not one of the four boards. */
export const SCREENER: BoardLink = {
  href: "/screener",
  label: "Subnet screener",
  short: "Screener",
  question: "What does each subnet's pool, emission and lock state look like today?",
};

/** Every page but home, in reading order. The header, the bottom bar, the footer, the page list and the sitemap read this list. */
export const NAV: BoardLink[] = [SCREENER, ...BOARDS];

export const SOURCE = "https://github.com/vanlabs-dev/atlas";
