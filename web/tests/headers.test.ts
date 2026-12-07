// The response headers and the Trusted Types policy (audit 2026-12-07, M1-2).
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  TRUSTED_TYPES_POLICY,
  TRUSTED_TYPES_SCRIPT,
  contentSecurityPolicy,
  securityHeaders,
} from "../src/lib/security-headers.ts";

const directives = (csp: string) =>
  new Map(csp.split("; ").map((d) => [d.split(" ")[0], d.split(" ").slice(1)] as [string, string[]]));

test("production policy: own origin only, no eval, no inline handler, no frame", () => {
  const d = directives(contentSecurityPolicy());
  assert.deepEqual(d.get("default-src"), ["'self'"]);
  assert.deepEqual(d.get("script-src"), ["'self'", "'unsafe-inline'"]);
  assert.deepEqual(d.get("script-src-attr"), ["'none'"]);
  assert.deepEqual(d.get("connect-src"), ["'self'"]);
  assert.deepEqual(d.get("form-action"), ["'self'"]);
  for (const name of ["frame-src", "object-src", "base-uri", "frame-ancestors"]) assert.deepEqual(d.get(name), ["'none'"], name);
  assert.deepEqual(d.get("require-trusted-types-for"), ["'script'"]);
  assert.deepEqual(d.get("trusted-types"), [TRUSTED_TYPES_POLICY]);
  const all = contentSecurityPolicy();
  assert.ok(!all.includes("unsafe-eval"));
  assert.ok(!/https?:|\*/.test(all), "no other origin and no wildcard");
  assert.ok(!all.includes("\n"));
});

test("dev policy differs only in what `next dev` needs", () => {
  const prod = directives(contentSecurityPolicy(false));
  const dev = directives(contentSecurityPolicy(true));
  assert.deepEqual(dev.get("script-src"), ["'self'", "'unsafe-inline'", "'unsafe-eval'"]);
  assert.deepEqual(dev.get("connect-src"), ["'self'", "ws:"]);
  assert.ok(!dev.has("require-trusted-types-for") && !dev.has("trusted-types"));
  for (const [name, values] of dev) {
    if (name !== "script-src" && name !== "connect-src") assert.deepEqual(values, prod.get(name), name);
  }
});

test("every header the site promises is set", () => {
  const h = new Map(securityHeaders().map(({ key, value }) => [key, value]));
  assert.equal(h.get("Content-Security-Policy"), contentSecurityPolicy());
  assert.match(h.get("Strict-Transport-Security") ?? "", /^max-age=(\d+); includeSubDomains$/);
  assert.ok(Number(/max-age=(\d+)/.exec(h.get("Strict-Transport-Security") ?? "")?.[1]) >= 31536000);
  assert.equal(h.get("X-Content-Type-Options"), "nosniff");
  assert.equal(h.get("Referrer-Policy"), "strict-origin-when-cross-origin");
  assert.equal(h.get("X-Frame-Options"), "DENY");
  assert.equal(h.get("Cross-Origin-Opener-Policy"), "same-origin");
  assert.ok(h.has("Permissions-Policy"));
});

// Runs the inline script against a stand-in for the browser's objects.
function runPolicyScript(trustedTypes: unknown) {
  const window = { trustedTypes };
  const location = { href: "https://www.subnt.dev/fleet", origin: "https://www.subnt.dev" };
  new Function("window", "location", "URL", TRUSTED_TYPES_SCRIPT)(window, location, URL);
}

test("the policy script passes own-origin script URLs and nothing else", () => {
  const made: { name: string; rules: Record<string, (v: string) => string> }[] = [];
  runPolicyScript({ createPolicy: (name: string, rules: Record<string, (v: string) => string>) => made.push({ name, rules }) });
  assert.equal(made.length, 1);
  const { name, rules } = made[0]!;
  assert.equal(name, TRUSTED_TYPES_POLICY);
  // No rule for HTML or script text: the browser refuses every such string.
  assert.deepEqual(Object.keys(rules), ["createScriptURL"]);
  const url = rules.createScriptURL!;
  assert.equal(url("/_next/static/chunks/a.js"), "/_next/static/chunks/a.js");
  assert.equal(url("https://www.subnt.dev/_next/static/chunks/a.js"), "https://www.subnt.dev/_next/static/chunks/a.js");
  for (const bad of ["https://example.invalid/x.js", "//example.invalid/x.js", "data:text/javascript,1", "http://www.subnt.dev/x.js"]) {
    assert.throws(() => url(bad), TypeError, bad);
  }
});

test("the policy script is harmless where Trusted Types is missing or taken", () => {
  runPolicyScript(undefined);
  runPolicyScript({});
  runPolicyScript({ createPolicy: () => { throw new TypeError("policy exists"); } });
});
