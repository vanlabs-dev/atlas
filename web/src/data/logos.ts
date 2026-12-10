import { cacheLife } from "next/cache";
import { fetchLogoList, type LogoMap } from "./logos-core";
import { revalidateSeconds, storeConfig } from "./source-core";

// Which subnets have a logo (change: subnet-logos), read from the store
// in a cached server function and refreshed with the boards. A logo is
// decoration: with no store, or on any failed read, the answer is "none"
// and every subnet shows its letter tile. A failed read never fails a
// page or holds back a board.
export async function getLogos(): Promise<LogoMap> {
  "use cache";
  cacheLife({ stale: 300, revalidate: revalidateSeconds(process.env), expire: 365 * 86_400 });
  const config = storeConfig(process.env);
  if (!config) return {};
  try {
    return await fetchLogoList(config);
  } catch (error) {
    console.warn(`subnt.dev: no subnet logos (${(error as Error).message})`);
    return {};
  }
}
