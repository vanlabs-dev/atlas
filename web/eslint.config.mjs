import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

// Board data is text the site did not write. Nothing may parse it as markup.
const MARKUP_SINKS = [
  {
    selector: "AssignmentExpression[left.type='MemberExpression'][left.property.name=/^(innerHTML|outerHTML|srcdoc)$/]",
    message: "Build nodes from text with setParts (src/lib/dom.ts); do not assign markup.",
  },
  {
    selector: "CallExpression[callee.property.name=/^(insertAdjacentHTML|createContextualFragment)$/]",
    message: "Build nodes from text with setParts (src/lib/dom.ts); do not parse markup.",
  },
  {
    selector: "CallExpression[callee.object.name='document'][callee.property.name=/^(write|writeln)$/]",
    message: "Do not write markup into the document.",
  },
];
const RAW_HTML_PROP = {
  selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
  message: "Render text as children; only the fixed script in src/app/layout.tsx may set raw HTML.",
};

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  { rules: { "no-restricted-syntax": ["error", ...MARKUP_SINKS, RAW_HTML_PROP] } },
  // The root layout holds one fixed inline script with no board data in it.
  { files: ["src/app/layout.tsx"], rules: { "no-restricted-syntax": ["error", ...MARKUP_SINKS] } },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
