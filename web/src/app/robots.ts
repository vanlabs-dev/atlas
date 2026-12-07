import type { MetadataRoute } from "next";
import { SITE_URL } from "../lib/site.ts";

// Every page is public. The file names the sitemap so a crawler finds each board.
export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/" },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
