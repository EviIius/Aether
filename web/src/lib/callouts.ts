/** Callouts: `> [!NOTE] Title` quotes become boxed asides, as they do in Word files
 * (GitHub's alert syntax, with an optional title after the marker). A rehype plugin that
 * runs after Streamdown's sanitizing, so the class it adds survives. */

type Node = {
  type: string;
  value?: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: Node[];
};

const MARKER = /^\s*\[!(note|tip|important|warning|caution|info|danger)\]\s*/i;
const KINDS: Record<string, string> = { info: "note", danger: "caution" };
export const CALLOUT_TITLES: Record<string, string> = {
  note: "Note",
  tip: "Tip",
  important: "Important",
  warning: "Warning",
  caution: "Caution",
};

const element = (
  tagName: string,
  children: Node[],
  className: string,
): Node => ({
  type: "element",
  tagName,
  properties: { className: [className] },
  children,
});

/** Turns one blockquote into a callout when its first words are a marker. */
export function callout(quote: Node): boolean {
  const first = quote.children?.find((child) => child.type === "element");
  if (!first || first.tagName !== "p" || !first.children?.length) return false;
  const lead = first.children[0]!;
  if (lead.type !== "text" || !MARKER.test(lead.value ?? "")) return false;
  const match = MARKER.exec(lead.value!)!;
  const raw = match[1]!.toLowerCase();
  const kind = KINDS[raw] ?? raw;
  lead.value = lead.value!.slice(match[0].length);
  // The title is the rest of the marker's line; the paragraph's other lines stay as text.
  const title: Node[] = [];
  const rest: Node[] = [];
  let open = true;
  for (const child of first.children) {
    if (!open) {
      rest.push(child);
      continue;
    }
    if (child.type === "text" && child.value?.includes("\n")) {
      const at = child.value.indexOf("\n");
      if (child.value.slice(0, at))
        title.push({ type: "text", value: child.value.slice(0, at) });
      const after = child.value.slice(at + 1);
      if (after) rest.push({ type: "text", value: after });
      open = false;
      continue;
    }
    if (child.type === "element" && child.tagName === "br") {
      open = false;
      continue;
    }
    title.push(child);
  }
  const words = title
    .map((node) => node.value ?? "")
    .join("")
    .trim();
  const heading =
    words || title.some((node) => node.type === "element")
      ? title
      : [{ type: "text", value: CALLOUT_TITLES[kind]! }];
  first.children = rest;
  quote.children = [
    element("p", heading, "callout-title"),
    ...(quote.children ?? []).filter(
      (child) =>
        child !== first || rest.some((node) => (node.value ?? "x").trim()),
    ),
  ];
  quote.properties = {
    ...quote.properties,
    className: ["callout"],
    dataCallout: kind,
  };
  return true;
}

function walk(node: Node) {
  for (const child of node.children ?? []) {
    if (child.type === "element" && child.tagName === "blockquote")
      callout(child);
    walk(child);
  }
}

export function rehypeCallouts() {
  return (tree: Node) => walk(tree);
}
