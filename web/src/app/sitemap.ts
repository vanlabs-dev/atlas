import type { MetadataRoute } from "next";
import { PAGE_PATHS, pageUrl } from "../lib/site.ts";

// The address of every page and nothing else: the boards change with the data, not with a
// deploy, so the site has no honest "last modified" to give.
export default function sitemap(): MetadataRoute.Sitemap {
  return PAGE_PATHS.map((path) => ({ url: pageUrl(path) }));
}
