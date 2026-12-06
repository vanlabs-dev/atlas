import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";
import { nameParts, setParts } from "../src/lib/dom.ts";

const SRC = join(import.meta.dirname, "..", "src");

interface FakeChild {
  tag: string;
  textContent: string | null;
}

/** A stand-in element that records what it was given and parses nothing. */
function fakeNode() {
  const made: FakeChild[] = [];
  const state = { children: [] as (string | FakeChild)[] };
  const node = {
    ownerDocument: {
      createElement(tag: string): FakeChild {
        const child: FakeChild = { tag, textContent: "" };
        made.push(child);
        return child;
      },
    },
    replaceChildren(...children: (string | FakeChild)[]) {
      state.children = children;
    },
  };
  return { node, made, state };
}

test("a name that looks like markup stays text", () => {
  const hostile = '<img src=x onerror="alert(1)">';
  const { node, made, state } = fakeNode();
  setParts(node, [...nameParts(7, hostile), ", 12 commits in 30 days"]);
  assert.deepEqual(made.map((c) => c.tag), ["b"]);
  assert.deepEqual(state.children, [{ tag: "b", textContent: "7" }, hostile, ", 12 commits in 30 days"]);
});

test("a subnet with no name shows its number", () => {
  assert.deepEqual(nameParts(42, null), [{ tag: "b", text: "42" }, "SN42"]);
});

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return sources(path);
    return /\.(ts|tsx)$/.test(entry.name) ? [path] : [];
  });
}

test("no source file writes markup into the page", () => {
  const sink = /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|createContextualFragment|srcdoc)\b/;
  const files = sources(SRC);
  assert.ok(files.length > 20, "the scan found the source tree");
  for (const path of files) {
    const text = readFileSync(path, "utf8");
    const name = relative(SRC, path);
    assert.doesNotMatch(text, sink, name);
    // The one fixed script in the root layout holds no board data.
    if (name !== join("app", "layout.tsx")) assert.doesNotMatch(text, /dangerouslySetInnerHTML/, name);
  }
});
