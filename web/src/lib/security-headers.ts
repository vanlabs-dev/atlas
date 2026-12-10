// Response headers for every route (next.config.ts): one set for the pages
// and files, one for the subnet logos. And the inline script
// that sets the page's Trusted Types policy (app/layout.tsx). No imports:
// the Next config loader and the tests both read this file directly.
//
// The policy cannot name script hashes or a nonce. Every page is prerendered
// and carries its data in inline scripts that change with the data, and a
// nonce needs a fresh render for each request (Next.js CSP guide, "Static vs
// Dynamic Rendering"). So inline script elements stay allowed, and the policy
// closes what it can around them:
//
//   - no script from another origin, no eval;
//   - no inline event handler (script-src-attr);
//   - no request to another origin (connect, image, font, form), so page
//     data cannot be sent out;
//   - no frame in either direction, no plugin, no base URL change;
//   - Trusted Types: the browser refuses a string written to a markup sink
//     (an element's markup, a frame's inline document, a script's text), and
//     a script URL from another origin. This is what stops markup that
//     reaches the page from turning into code. Without it, a `javascript:`
//     link or frame and an inline-document frame in such markup still run
//     (checked in Chromium, 2026-12-07).
//
// The first defence stays in the code: nothing writes markup (ESLint rule in
// eslint.config.mjs, tests/markup.test.ts). `npm run check:browser` proves
// the policy in a real browser; run it after a Next.js or React upgrade.

export interface Header {
  key: string;
  value: string;
}

// The one policy the page may create. It passes a script URL of this origin
// (the bundler loads its chunks that way) and nothing else: with no
// createHTML and no createScript, every string for those sinks is refused.
export const TRUSTED_TYPES_POLICY = "default";

export const TRUSTED_TYPES_SCRIPT = `(function(){var t=window.trustedTypes;if(!t||!t.createPolicy)return;try{t.createPolicy("${TRUSTED_TYPES_POLICY}",{createScriptURL:function(u){if(new URL(u,location.href).origin===location.origin)return u;throw new TypeError("script URL from another origin")}})}catch(e){}})()`;

export function contentSecurityPolicy(dev = false): string {
  const directives: [string, string[]][] = [
    ["default-src", ["'self'"]],
    // Fallback for browsers without the -elem and -attr directives. `next
    // dev` needs eval for React's error overlays; a production build has none.
    ["script-src", dev ? ["'self'", "'unsafe-inline'", "'unsafe-eval'"] : ["'self'", "'unsafe-inline'"]],
    ["script-src-elem", ["'self'", "'unsafe-inline'"]],
    ["script-src-attr", ["'none'"]],
    // The prerendered HTML carries style attributes.
    ["style-src", ["'self'", "'unsafe-inline'"]],
    ["img-src", ["'self'", "data:", "blob:"]],
    ["font-src", ["'self'"]],
    // `next dev` reloads over a websocket.
    ["connect-src", dev ? ["'self'", "ws:"] : ["'self'"]],
    ["worker-src", ["'self'", "blob:"]],
    ["frame-src", ["'none'"]],
    ["object-src", ["'none'"]],
    ["base-uri", ["'none'"]],
    ["form-action", ["'self'"]],
    ["frame-ancestors", ["'none'"]],
  ];
  // Not under `next dev`: its overlay and hot reload write markup.
  if (!dev) directives.push(["require-trusted-types-for", ["'script'"]], ["trusted-types", [TRUSTED_TYPES_POLICY]]);
  return directives.map(([name, values]) => `${name} ${values.join(" ")}`).join("; ");
}

// A subnet logo (src/app/logos) is an image an owner chose. The Pi and the
// route both refuse an SVG that holds script, and a page shows a logo only
// in an image element, where no script runs. This policy covers the case
// that is left: a visitor who opens a logo's address itself. Nothing loads
// and nothing runs there, and the sandbox gives the document no origin.
export const LOGO_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox";

// The two header rules of next.config.ts. A rule there wins over a header
// the route sets, so the logo route needs a rule of its own.
export const LOGO_SOURCE = "/logos/:path*";
export const PAGE_SOURCE = "/((?!logos/).*)";

export function securityHeaders(dev = false, csp = contentSecurityPolicy(dev)): Header[] {
  return [
    { key: "Content-Security-Policy", value: csp },
    // Two years, as Vercel's own default, plus the subdomains.
    { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
    { key: "X-Content-Type-Options", value: "nosniff" },
    { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
    // For browsers that do not read frame-ancestors.
    { key: "X-Frame-Options", value: "DENY" },
    { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
    // The site uses no device feature.
    { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" },
  ];
}
