import type { NextConfig } from "next";
import { LOGO_CSP, LOGO_SOURCE, PAGE_SOURCE, securityHeaders } from "./src/lib/security-headers.ts";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Every route, page or file; a subnet logo has a policy of its own
  // (src/lib/security-headers.ts).
  headers: async () => [
    { source: PAGE_SOURCE, headers: securityHeaders(process.env.NODE_ENV === "development") },
    { source: LOGO_SOURCE, headers: securityHeaders(false, LOGO_CSP) },
  ],
  images: {
    // Subnet logos, served by this site's own route (src/app/logos). No
    // other image goes through the optimizer, and none from another host.
    localPatterns: [{ pathname: "/logos/**", search: "" }],
    remotePatterns: [],
    // A logo's address changes with the image, so a resized copy is kept
    // for a month.
    minimumCacheTTL: 2_678_400,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
