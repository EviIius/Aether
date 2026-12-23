/** An answer in passages: what a voice reads in one go, a sentence or a few short ones, with
 * the quiet after it. Read from the page itself, so what's read is what's shown, and each
 * passage knows where it stands. */

export type Passage = {
  text: string;
  /** Milliseconds of quiet after it. */
  rest: number;
  /** The part of a brief it's from. */
  key?: string;
};
/** A passage and the part of the page it reads. */
export type Placed = Passage & { from: Edge; to: Edge; box?: Element };
/** A place between two characters of the page. */
export type Edge = { node: Node; at: number };

const LONG = 220; // Characters that short sentences are joined up to,
const SHORT = 90; // and those of the first passages.
const MOST = 1_200; // What a voice is given at most.
const REST = {
  sentence: 110,
  line: 260,
  paragraph: 380,
  heading: 420,
  part: 650,
};
const ROWS = 40; // Of a table; the rest is on the screen.

/** Words that end with a full stop inside a sentence. */
const INSIDE =
  /(?:^|[\s(])(?:[A-Z]|Mr|Mrs|Ms|Dr|Prof|St|No|vs|e\.g|i\.e|approx|incl|Inc|Ltd|Co|Fig|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.\s*$/;

const segmenter =
  typeof Intl !== "undefined" && "Segmenter" in Intl
    ? new Intl.Segmenter("en", { granularity: "sentence" })
    : undefined;

/** Where a text's sentences start and end. */
export function sentences(text: string): [number, number][] {
  const found: [number, number][] = [];
  const parts = segmenter
    ? [...segmenter.segment(text)].map((one) => one.segment)
    : text.split(/(?<=[.!?…]["'”’)\]]*\s+)/);
  let start = 0;
  let open = "";
  for (const part of parts) {
    open += part;
    // "Dr." or "J." isn't the end of anything, and neither is a list's "1.".
    if (INSIDE.test(open) || /^\s*\d{1,3}\.\s*$/.test(open)) continue;
    found.push([start, start + open.length]);
    start += open.length;
    open = "";
  }
  if (open) found.push([start, start + open.length]);
  return found;
}

/** Sentences joined into what's read in one go, `before` being the characters that are read
 * before them. The best voices need half as long to make a passage as to say it. So the first
 * sentence of all stands alone when it can, for the voice to start soon, and a passage is no
 * longer than all that's said while it's made. */
export function grouped(text: string, before = LONG): [number, number][] {
  const found: [number, number][] = [];
  for (const [from, to] of sentences(text)) {
    const last = found.at(-1);
    const said = before + (last?.[0] ?? 0);
    const joins =
      last &&
      (said
        ? to - last[0] <= Math.min(LONG, Math.max(SHORT, said))
        : last[1] - last[0] <= 24 && to <= LONG);
    if (joins) last[1] = to;
    else found.push([from, to]);
  }
  // A sentence that never ends is cut between two words.
  return found.flatMap(([from, to]) => {
    const pieces: [number, number][] = [];
    while (to - from > MOST) {
      const cut = text.lastIndexOf(" ", from + MOST);
      const at = cut > from ? cut + 1 : from + MOST;
      pieces.push([from, at]);
      from = at;
    }
    return [...pieces, [from, to] as [number, number]];
  });
}

export const tidy = (text: string) => text.replace(/\s+/g, " ").trim();

/** Not words of the answer: buttons, icons, sources, what only screen readers get. */
const SKIP = [
  "button",
  "svg",
  "style",
  "script",
  "annotation",
  "[aria-hidden=true]",
  "[data-speech=off]",
  ".sr-only",
  ".citation-pill",
].join(", ");
const BLOCK =
  /^(P|H[1-6]|UL|OL|LI|BLOCKQUOTE|TABLE|PRE|FIGURE|HR|DL|DT|DD|DIV|SECTION|ARTICLE)$/;
const SIGNS: Record<string, string> = {
  "=": "equals",
  "+": "plus",
  "−": "minus",
  "-": "minus",
  "×": "times",
  "·": "times",
  "/": "over",
};

/** A formula in words: good enough to follow it, while it's on the screen. */
function formula(node: Element): string {
  const parts = [...node.children];
  const [one, two] = parts.map(formula);
  switch (node.localName) {
    case "annotation":
      return "";
    case "msup":
      return two === "2"
        ? `${one} squared`
        : two === "3"
          ? `${one} cubed`
          : `${one} to the power of ${two}`;
    case "mfrac":
      return `${one} over ${two}`;
    case "msqrt":
      return `the square root of ${parts.map(formula).join(" ")}`;
    default:
      if (parts.length) return tidy(parts.map(formula).join(" "));
      return SIGNS[node.textContent ?? ""] ?? node.textContent ?? "";
  }
}

/** A run of text with, for every stretch of it, the node it comes from. */
class Line {
  text = "";
  private from: { at: number; length: number; node: Node; whole: boolean }[] =
    [];
  add(text: string, node: Node, whole = false) {
    if (!text) return;
    this.from.push({ at: this.text.length, length: text.length, node, whole });
    this.text += text;
  }
  /** The place in the page of a character of the text; `after` it for an end. */
  edge(at: number, after: boolean): Edge | null {
    const part = after
      ? [...this.from].reverse().find((one) => one.at < at)
      : this.from.find((one) => one.at + one.length > at);
    if (!part) return null;
    if (part.whole) {
      const parent = part.node.parentNode!;
      const index = [...parent.childNodes].indexOf(part.node as ChildNode);
      return { node: parent, at: index + (after ? 1 : 0) };
    }
    return { node: part.node, at: at - part.at };
  }
}

/** The words of an element that belong to it, without the blocks inside it. */
function inline(element: Element, line: Line, inside: Element[]) {
  for (const child of element.childNodes) {
    if (child instanceof Text) {
      line.add(child.data, child);
      continue;
    }
    if (!(child instanceof Element) || child.matches(SKIP)) continue;
    if (child.localName === "br") line.add(" ", child, true);
    else if (child.matches(".katex, math"))
      line.add(
        ` ${formula(child.querySelector("math") ?? child)} `,
        child,
        true,
      );
    else if (BLOCK.test(child.tagName)) inside.push(child);
    else inline(child, line, inside);
  }
}

/** Every passage under an element, in the order it's read. */
export function passages(roots: Iterable<Element>): Placed[] {
  const found: Placed[] = [];
  const said = () => found.reduce((sum, { text }) => sum + text.length, 0);
  const say = (line: Line, rest: number, lead = "") => {
    if (!/[\p{L}\p{N}]/u.test(line.text)) return;
    const parts = grouped(line.text, said());
    parts.forEach(([start, end], index) => {
      // Its edges are around words, not around the spaces between sentences.
      const raw = line.text.slice(start, end);
      const from = line.edge(start + raw.search(/\S|$/), false);
      const to = line.edge(start + raw.trimEnd().length, true);
      const text = tidy((index ? "" : lead) + raw);
      if (from && to && /[\p{L}\p{N}]/u.test(text))
        found.push({
          text,
          rest: index < parts.length - 1 ? REST.sentence : rest,
          from,
          to,
        });
    });
  };
  const whole = (text: string, box: Element, rest: number) => {
    const at = [...box.parentNode!.childNodes].indexOf(box);
    const edge = { node: box.parentNode!, at };
    found.push({ text, rest, from: edge, to: { ...edge, at: at + 1 }, box });
  };
  const table = (element: HTMLTableElement) => {
    const rows = [...element.rows];
    const heads = rows[0]?.querySelector("th")
      ? [...rows.shift()!.cells].map((cell) => tidy(words(cell)))
      : [];
    for (const row of rows.slice(0, ROWS)) {
      const cells = [...row.cells].map((cell) => tidy(words(cell)));
      const [first, ...others] = cells;
      // "Meeting date: Sunday" as it is; a wider row names its columns.
      const rest =
        cells.length === 2
          ? others.filter(Boolean)
          : others.flatMap((cell, index) =>
              !cell
                ? []
                : heads[index + 1]
                  ? [`${heads[index + 1]}: ${cell}`]
                  : [cell],
            );
      const told =
        cells.length === 2 && first && rest.length
          ? `${first}: ${rest[0]}`
          : [first, ...rest].filter(Boolean).join(". ");
      if (/[\p{L}\p{N}]/u.test(told)) whole(told, row, REST.line);
    }
    if (rows.length > ROWS)
      whole(
        `The other ${rows.length - ROWS} rows are on your screen.`,
        rows[ROWS]!,
        REST.paragraph,
      );
  };
  const words = (element: Element) => {
    const line = new Line();
    const inside: Element[] = [];
    inline(element, line, inside);
    return [line.text, ...inside.map((one): string => words(one))].join(" ");
  };
  const walk = (element: Element, lead = "") => {
    if (element.matches(SKIP)) return;
    const name = element.tagName;
    if (name === "TABLE") return table(element as HTMLTableElement);
    if (name === "FIGURE") {
      const caption = tidy(
        element.querySelector("figcaption")?.textContent ?? "",
      );
      return whole(caption || "A figure.", element, REST.paragraph);
    }
    if (name === "PRE" || element.matches('[data-streamdown="code-block"]'))
      return whole(
        "There's code here, on your screen.",
        element,
        REST.paragraph,
      );
    if (name === "HR") {
      if (found.length) found.at(-1)!.rest = REST.part;
      return;
    }
    const heading = /^H[1-6]$/.test(name);
    // A new part begins after a longer breath.
    if (heading && found.length) found.at(-1)!.rest = REST.part;
    const line = new Line();
    const inside: Element[] = [];
    inline(element, line, inside);
    say(
      line,
      heading ? REST.heading : name === "LI" ? REST.line : REST.paragraph,
      lead,
    );
    let count = name === "OL" ? (element as HTMLOListElement).start : 0;
    // A paragraph that starts a numbered item carries the number.
    let open = /[\p{L}\p{N}]/u.test(line.text) ? "" : lead;
    for (const child of inside) {
      if (child.tagName === "LI") {
        const box = child.querySelector<HTMLInputElement>(
          ":scope > input[type=checkbox], :scope > p > input[type=checkbox]",
        );
        walk(
          child,
          name === "OL" ? `${count++}. ` : box?.checked ? "Done: " : "",
        );
      } else {
        walk(child, open);
        open = "";
      }
    }
  };
  for (const root of roots) walk(root);
  return found;
}

/** The part of the page a passage reads, or null when the page has changed under it. */
export function rangeOf(one: Placed): Range | null {
  try {
    const range = document.createRange();
    range.setStart(one.from.node, one.from.at);
    range.setEnd(one.to.node, one.to.at);
    return range.collapsed ? null : range;
  } catch {
    return null;
  }
}
