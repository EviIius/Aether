/** Tells each citation which sentence it stands behind, so its card can show the part of
 * the source that sentence rests on, and whether it's in a table, where it has little
 * room. A rehype plugin that runs after Streamdown's sanitizing. */

type Node = {
  type: string;
  value?: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: Node[];
};

/** What reads as one run of text. A table's cell means little without its row. */
const RUNS = new Set(
  "p li tr h1 h2 h3 h4 h5 h6 blockquote dt dd caption".split(" "),
);

/** The last sentence of a text that ends with its full stop. */
export function lastSentence(text: string) {
  const open = text.trimStart().replace(/[\s.,;:!?…"'”’)*]+$/, "");
  return open.split(/(?<=[.!?…]["'”’)]*)\s+/).pop() ?? open;
}

function walk(node: Node, run: { text: string }, cell = false) {
  for (const child of node.children ?? []) {
    if (child.type === "text") run.text += child.value ?? "";
    if (child.type !== "element") continue;
    if (
      child.tagName === "a" &&
      String(child.properties?.href ?? "").startsWith("#cite-")
    )
      child.properties = {
        ...child.properties,
        dataSentence: lastSentence(run.text),
        ...(cell ? { dataCell: "" } : {}),
      };
    else {
      if (child.tagName === "td" || child.tagName === "br") run.text += " ";
      walk(
        child,
        RUNS.has(child.tagName ?? "") ? { text: "" } : run,
        cell || child.tagName === "td" || child.tagName === "th",
      );
    }
  }
}

export function rehypeCitedSentences() {
  return (tree: Node) => walk(tree, { text: "" });
}
