// Label nodes built from text only. Board fields such as a subnet's name are
// text the site did not write, so they go in as text nodes and are never
// parsed as markup.

export type LabelPart = string | { tag: "b" | "span"; text: string };

/** A subnet's number and name, as every label on the field shows them. */
export const nameParts = (n: number, name: string | null): LabelPart[] => [{ tag: "b", text: String(n) }, name ?? `SN${n}`];

/** What setParts needs from an element; a test can stand in for it without a DOM. */
interface PartHost<Child> {
  ownerDocument: { createElement(tag: string): Child };
  replaceChildren(...nodes: (string | Child)[]): void;
}

/** Replace a node's content with the parts: strings as text, the rest as elements holding text. */
export function setParts<Child extends { textContent: string | null }>(node: PartHost<Child>, parts: LabelPart[]): void {
  const doc = node.ownerDocument;
  node.replaceChildren(
    ...parts.map((part) => {
      if (typeof part === "string") return part;
      const child = doc.createElement(part.tag);
      child.textContent = part.text;
      return child;
    }),
  );
}
