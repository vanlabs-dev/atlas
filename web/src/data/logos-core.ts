// Subnet logos from the hosted store (change: subnet-logos). Pure logic
// only, so the node tests can load it: the cached server wrapper is in
// logos.ts and the route that serves the bytes is app/logos. Import-free
// of aliases.
//
// The Pi fetches each owner's logo, checks it and stores it (sitedata/
// logos.py). The site serves it from its own origin, so no page asks an
// owner's host for anything. The stored image began as owner-controlled
// input, so the checks are repeated here before a byte is served.

import type { StoreConfig } from "./source-core.ts";

export const LOGO_TYPES = ["image/png", "image/jpeg", "image/webp", "image/svg+xml"] as const;
export type LogoType = (typeof LOGO_TYPES)[number];

/** The most bytes one logo may hold, as the Pi allows. */
export const MAX_LOGO_BYTES = 1024 * 1024;
/** How much of the content hash a logo's address carries. */
export const HASH_CHARS = 16;

/** One subnet's logo as a page needs it: where it is served, and whether it is an SVG. */
export interface LogoRef {
  path: string;
  svg: boolean;
}
export type LogoMap = Record<number, LogoRef>;

const NETUID = /^[1-9][0-9]{0,4}$/;
const HASH = /^[0-9a-f]{64}$/;
const isType = (v: unknown): v is LogoType => (LOGO_TYPES as readonly unknown[]).includes(v);
const isNetuid = (v: unknown): v is number => Number.isInteger(v) && (v as number) >= 1 && (v as number) <= 65_535;

/** The address of a logo on this site. It changes when the image changes, so it can be cached for good. */
export function logoPath(netuid: number, contentHash: string): string {
  return `/logos/${netuid}/${contentHash.slice(0, HASH_CHARS)}`;
}

/** The store's list as a map by netuid. A row of the wrong shape is left out. */
export function parseLogoList(rows: unknown): LogoMap {
  const out: LogoMap = {};
  if (!Array.isArray(rows)) return out;
  for (const row of rows as { netuid?: unknown; content_type?: unknown; content_hash?: unknown }[]) {
    if (!row || !isNetuid(row.netuid) || !isType(row.content_type)) continue;
    if (typeof row.content_hash !== "string" || !HASH.test(row.content_hash)) continue;
    out[row.netuid] = { path: logoPath(row.netuid, row.content_hash), svg: row.content_type === "image/svg+xml" };
  }
  return out;
}

type Fetch = (url: string, init: { headers: Record<string, string>; cache: "no-store" }) => Promise<{
  ok: boolean;
  status: number;
  json(): Promise<unknown>;
}>;

const headers = (config: StoreConfig) => ({ apikey: config.key, Accept: "application/json" });

/** Which subnets have a logo. Throws on a failed read. */
export async function fetchLogoList(config: StoreConfig, fetchImpl: Fetch = fetch): Promise<LogoMap> {
  const res = await fetchImpl(`${config.url}/rest/v1/subnet_logos?select=netuid,content_type,content_hash`, {
    headers: headers(config),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`logos: HTTP ${res.status}`);
  return parseLogoList(await res.json());
}

/** The netuid and the hash part of a logo address, or null when either is of the wrong shape. */
export function parseLogoParams(netuid: string, hash: string): { netuid: number; hash: string } | null {
  if (!NETUID.test(netuid) || Number(netuid) > 65_535) return null;
  if (hash.length !== HASH_CHARS || !/^[0-9a-f]+$/.test(hash)) return null;
  return { netuid: Number(netuid), hash };
}

const starts = (bytes: Uint8Array, at: number, text: string) => [...text].every((c, i) => bytes[at + i] === c.charCodeAt(0));
const SVG_BANNED = /<\s*(script|foreignobject|iframe|embed|object|use\b[^>]*https?:)|javascript:|<!entity|\son[a-z]+\s*=/i;

/** Whether the bytes are of the stored type. An SVG that holds script is not. */
export function matchesType(bytes: Uint8Array, type: LogoType): boolean {
  if (type === "image/png") return bytes[0] === 0x89 && starts(bytes, 1, "PNG\r\n\x1a\n");
  if (type === "image/jpeg") return bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff;
  if (type === "image/webp") return starts(bytes, 0, "RIFF") && starts(bytes, 8, "WEBP");
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return false;
  }
  return /<svg[\s>]/i.test(text.slice(0, 2048)) && !SVG_BANNED.test(text);
}

export interface Logo {
  type: LogoType;
  bytes: Uint8Array<ArrayBuffer>;
}

/**
 * One stored logo, checked: the hash part of its address, its type, its
 * size and its first bytes. Null when the subnet has no such logo.
 * Throws on a failed read, so a store that is down is not cached as
 * "no logo".
 */
export async function fetchLogo(netuid: number, hash: string, config: StoreConfig, fetchImpl: Fetch = fetch): Promise<Logo | null> {
  const res = await fetchImpl(`${config.url}/rest/v1/subnet_logos?netuid=eq.${netuid}&select=content_type,content_hash,body`, {
    headers: headers(config),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`logo ${netuid}: HTTP ${res.status}`);
  const rows = await res.json();
  if (!Array.isArray(rows) || rows.length !== 1) return null;
  const row = rows[0] as { content_type?: unknown; content_hash?: unknown; body?: unknown };
  if (!isType(row.content_type) || typeof row.content_hash !== "string" || typeof row.body !== "string") return null;
  if (!HASH.test(row.content_hash) || !row.content_hash.startsWith(hash)) return null;
  if (row.body.length > Math.ceil(MAX_LOGO_BYTES / 3) * 4 || !/^[A-Za-z0-9+/]*={0,2}$/.test(row.body)) return null;
  const bytes = Uint8Array.from(Buffer.from(row.body, "base64"));
  if (bytes.length === 0 || bytes.length > MAX_LOGO_BYTES || !matchesType(bytes, row.content_type)) return null;
  return { type: row.content_type, bytes };
}

/** A year: the address changes with the image. */
export const LOGO_CACHE = "public, max-age=31536000, s-maxage=31536000, immutable";
/** A missing logo is asked for again soon. */
export const NO_LOGO_CACHE = "public, max-age=60, s-maxage=60";

/**
 * The headers of a served logo. Its security headers, the sandbox policy
 * among them, are set for the whole route in next.config.ts
 * (src/lib/security-headers.ts).
 */
export function logoHeaders(type: LogoType): Record<string, string> {
  return {
    "Content-Type": type,
    "Cache-Control": LOGO_CACHE,
    "Cross-Origin-Resource-Policy": "same-origin",
  };
}

/** The first letter or digit of a name, for a subnet with no logo. */
export function initial(name: string | null | undefined): string {
  const match = (name ?? "").match(/[\p{L}\p{N}]/u);
  return match ? match[0].toUpperCase() : "";
}
