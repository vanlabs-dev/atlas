import { fetchLogo, logoHeaders, NO_LOGO_CACHE, parseLogoParams } from "@/data/logos-core";
import { storeConfig } from "@/data/source-core";

// One subnet's logo, from the store, on this site's own origin (change:
// subnet-logos). The address holds the start of the image's hash, so a
// served logo never changes and is cached for a year; a new image has a
// new address.

const none = (status: number) => new Response(null, { status, headers: { "Cache-Control": NO_LOGO_CACHE } });

export async function GET(_request: Request, { params }: { params: Promise<{ netuid: string; hash: string }> }) {
  const { netuid, hash } = await params;
  const wanted = parseLogoParams(netuid, hash);
  const config = storeConfig(process.env);
  if (!wanted || !config) return none(404);
  let logo;
  try {
    logo = await fetchLogo(wanted.netuid, wanted.hash, config);
  } catch {
    return new Response(null, { status: 502, headers: { "Cache-Control": "no-store" } });
  }
  if (!logo) return none(404);
  return new Response(logo.bytes, { headers: logoHeaders(logo.type) });
}
