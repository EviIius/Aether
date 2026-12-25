import type { Dress, Look, ParagraphOp, WordRun } from "@/lib/files";
import { fontStack } from "./fonts";

/** Editing paragraphs in place (Word pages and slide text boxes): the reader draws the
 * paragraphs as plain DOM inside one contenteditable, the browser does the typing, Enter,
 * Backspace, selection and undo, and on save the paragraphs are read back and compared with
 * what was opened, giving set, insert and delete operations by paragraph id. */

/** A run's look as CSS (bold, italic and the lines are elements of their own). */
function styleOf(look: Look, scale = 1) {
  const css: string[] = [];
  if (look.color) css.push(`color:${look.color}`);
  if (look.size) css.push(`font-size:${(look.size * scale).toFixed(2)}pt`);
  if (look.font) css.push(`font-family:${fontStack(look.font)}`);
  if (look.hl) css.push(`background:${look.hl}`);
  // Not bold among bold ones, as in a table's heading.
  if (look.b === false) css.push("font-weight:400");
  if (look.i === false) css.push("font-style:normal");
  if (look.caps === "all") css.push("text-transform:uppercase");
  if (look.caps === "small") css.push("font-variant-caps:small-caps");
  if (look.caps === "")
    css.push("text-transform:none;font-variant-caps:normal");
  if (look.spacing !== undefined) css.push(`letter-spacing:${look.spacing}pt`);
  if (look.raised) css.push(`vertical-align:${look.raised}pt`);
  if (look.framed)
    css.push(
      `box-shadow:0 0 0 ${Math.max(look.framed.w, 0.5)}pt ${look.framed.color}`,
    );
  return css.join(";");
}

/** The line under a run, when it's not a plain one. */
const lined = ({ under, under_color }: Look) =>
  [
    under === "hidden"
      ? "text-decoration-line:none"
      : under === "thick"
        ? "text-decoration-thickness:0.14em"
        : under && `text-decoration-style:${under}`,
    under_color && `text-decoration-color:${under_color}`,
  ]
    .filter(Boolean)
    .join(";");

/** What a document's runs have and a slide's don't. */
export type Inks = {
  /** Draws what isn't text, or says that there's nothing of the kind here. */
  other: (run: WordRun) => Node | null;
  /** Adds to a run's letters what its paragraph wants of them. */
  dress: (span: HTMLElement, run: WordRun) => void;
};

/** What stands for something in a paragraph's text that's kept as it is among the words. */
export const KEPT = "\ufffc";

/** What's in a link, in that. */
function linked(node: Node, run: WordRun): Node {
  if (!run.link && !run.rid && !run.anchor) return node;
  const link = document.createElement("a");
  if (run.link && /^(https?:|mailto:|#)/.test(run.link))
    link.setAttribute("href", run.link);
  if (run.rid) link.dataset.rid = run.rid;
  if (run.anchor) link.dataset.anchor = run.anchor;
  link.append(node);
  return link;
}

/** Runs as DOM: <b>, <i>, <u> and <s> for the marks Aether writes back, a styled span for
 * the rest, <a data-rid> for links and <img> for pictures. */
export function drawRuns(
  runs: WordRun[],
  picture: (part: string) => string,
  scale = 1,
  inks?: Inks,
): DocumentFragment {
  const out = document.createDocumentFragment();
  for (const run of runs) {
    const other = inks?.other(run);
    if (other) {
      out.append(run.kept ? linked(other, run) : other);
      continue;
    }
    if ("image" in run && run.image !== undefined) {
      if (run.image) {
        const img = document.createElement("img");
        img.src = picture(run.image);
        img.alt = run.alt ?? "";
        img.draggable = false;
        img.style.width = `${run.width ?? 0}pt`;
        img.style.maxWidth = "100%";
        // Its place is kept while it loads, so nothing under it moves.
        if (run.width && run.height)
          img.style.aspectRatio = `${run.width} / ${run.height}`;
        out.append(img);
      } else {
        const span = document.createElement("span");
        span.className = "word-missing";
        span.textContent = "[picture]";
        out.append(span);
      }
      continue;
    }
    const text = run.text ?? "";
    if (!text) continue;
    let node: Node = run.wide ? drawWide(text, run.wide) : drawText(text);
    const span = document.createElement("span");
    const css = styleOf(run, scale);
    if (css) span.setAttribute("style", css);
    inks?.dress(span, run);
    if (run.va) {
      const sup = document.createElement(run.va === "sup" ? "sup" : "sub");
      sup.append(node);
      node = sup;
    }
    span.append(node);
    node = span;
    for (const [flag, tag] of [
      ["s", "s"],
      ["u", "u"],
      ["i", "i"],
      ["b", "b"],
    ] as const) {
      if (run[flag]) {
        const wrap = document.createElement(tag);
        if (flag === "u" && (run.under || run.under_color))
          wrap.setAttribute("style", lined(run));
        wrap.append(node);
        node = wrap;
      }
    }
    out.append(linked(node, run));
  }
  return out;
}

/** Letters drawn wider or narrower than they are: as large as they're wide, and made as low as
 * they should be. A word like that is one piece; the room between them only grows. */
function drawWide(text: string, wide: number): DocumentFragment {
  const out = document.createDocumentFragment();
  for (const piece of text.split(/(\s+)/)) {
    if (!piece) continue;
    const span = document.createElement("span");
    if (/\s/.test(piece)) {
      span.style.letterSpacing = `${(0.25 * (wide - 1)).toFixed(3)}em`;
      span.append(drawText(piece));
    } else {
      span.className = "word-wide";
      span.style.setProperty("--wide", String(wide));
      span.textContent = piece;
    }
    out.append(span);
  }
  return out;
}

/** A page gives a paragraph without words no height, nor the empty line after a last line
 * break: both need one more break, which `readRuns` leaves out again. So does something that's
 * kept, for a caret to stand behind it. */
export function lastLine(paragraph: HTMLElement, runs: WordRun[]) {
  const last = runs.filter((run) => run.text || run.image).pop();
  // Where Word last began a page, or a comment hangs, there's nothing on the line.
  const bare = !runs.some(
    ({ text, image, thing, rule, math, field, note }) =>
      text || image !== undefined || thing || rule || math || field || note,
  );
  if (bare || last?.kept || last?.text?.endsWith("\n"))
    paragraph.append(document.createElement("br"));
}

/** What isn't a letter in a text: breaks of a line, a page or a column, and tabs, which are
 * put in an element each so that they can be made as wide as they should be. */
const SIGNS = /([\n\f\v\t])/;

export function drawText(text: string): DocumentFragment {
  const out = document.createDocumentFragment();
  for (const piece of text.split(SIGNS)) {
    if (piece === "\n") out.append(document.createElement("br"));
    else if (piece === "\f" || piece === "\v") {
      const turn = document.createElement("span");
      turn.dataset.break = piece === "\f" ? "page" : "column";
      turn.append(document.createElement("br"));
      out.append(turn);
    } else if (piece === "\t") {
      const tab = document.createElement("span");
      tab.className = "word-tab";
      tab.textContent = piece;
      out.append(tab);
    } else if (piece) out.append(document.createTextNode(piece));
  }
  return out;
}

const BREAKS = { page: "\f", column: "\v" } as Record<string, string>;

/** What stands in a paragraph without being its words: a picture, or a drawing that floats and is
 * put here on a phone and in a cell. It may have words of its own. */
const ASIDE = "img, .word-anchor, .word-thing, .word-math";

type Marks = { b: boolean; i: boolean; u: boolean; s: boolean };

function marksOf(node: Node, stop: HTMLElement): Marks {
  const parent = node.parentElement;
  const marks: Marks = { b: false, i: false, u: false, s: false };
  if (parent) {
    const style = getComputedStyle(parent);
    const weight =
      Number(style.fontWeight) || (style.fontWeight === "bold" ? 700 : 400);
    marks.b = weight >= 600;
    marks.i = style.fontStyle === "italic" || style.fontStyle === "oblique";
  }
  for (
    let at = parent;
    at && at !== stop.parentElement;
    at = at.parentElement
  ) {
    const tag = at.tagName;
    const line = at.style.textDecorationLine || at.style.textDecoration || "";
    if (tag === "U" || line.includes("underline")) marks.u = true;
    if (
      tag === "S" ||
      tag === "STRIKE" ||
      tag === "DEL" ||
      line.includes("line-through")
    )
      marks.s = true;
    if (at === stop) break;
  }
  return marks;
}

/** How long a text is in letters, as the server counts them. */
export const lengthOf = (text: string) =>
  /[\ud800-\udbff]/.test(text) ? [...text].length : text.length;

/** What's kept as it is among the words. */
export const isKept = (node: Node): node is HTMLElement =>
  node instanceof HTMLElement && node.dataset.kept !== undefined;

/** The words of a paragraph, piece by piece, and the breaks among them and what's kept there. */
export function* piecesOf(
  root: Node,
): Generator<{ node: Text | HTMLElement; text: string }> {
  for (const node of Array.from(root.childNodes)) {
    if (node instanceof Text) yield { node, text: node.data };
    else if (isKept(node)) yield { node, text: KEPT };
    else if (node instanceof HTMLBRElement) {
      const kind = node.parentElement?.dataset.break ?? "";
      yield { node, text: BREAKS[kind] ?? "\n" };
    } else if (node instanceof Element && !node.matches(ASIDE))
      yield* piecesOf(node);
  }
}

/** A paragraph as it now stands: its element, those it goes on in, if any, and what it's in (the
 * page, a table cell, a text box). */
export type Standing = {
  element: HTMLElement;
  rest?: HTMLElement[];
  container: Element;
};

/** What a run says that looks just as its paragraph does. */
export const PLAIN = "-";

/** Whether letters look as those of their paragraph, but for their marks. */
function isPlain(around: Element, paragraph: Element) {
  if (around === paragraph) return true;
  const [own, whole] = [getComputedStyle(around), getComputedStyle(paragraph)];
  return (
    own.color === whole.color &&
    own.fontSize === whole.fontSize &&
    own.fontFamily === whole.fontFamily
  );
}

/** A paragraph's runs as it now stands, with the marks Aether writes back, and which letter of
 * the opened document each looks like. A paragraph's own bold (a heading) counts as its look, not
 * a mark: the server writes only what differs from the paragraph's style. */
export function readRuns(
  paragraph: HTMLElement,
  rest: HTMLElement[] = [],
): WordRun[] {
  const runs: WordRun[] = [];
  for (const piece of [paragraph, ...rest])
    for (const { node, text } of piecesOf(piece)) {
      if (!text) continue;
      const run: WordRun = { text };
      if (isKept(node)) run.kept = node.dataset.kept;
      const marks = marksOf(node, piece);
      for (const key of ["b", "i", "u", "s"] as const)
        if (marks[key] && !run.kept) run[key] = true;
      const around = node.parentElement!;
      const link = around.closest("a");
      if (link && piece.contains(link)) {
        if (link.dataset.rid) run.rid = link.dataset.rid;
        if (link.dataset.anchor) run.anchor = link.dataset.anchor;
      }
      if (run.kept) {
        runs.push(run);
        continue;
      }
      const named = around.closest<HTMLElement>("[data-run]");
      if (named && piece.contains(named)) {
        run.as = named.dataset.run;
        if (named.dataset.set) run.set = JSON.parse(named.dataset.set);
      } else if (piece.closest(".word-page") && isPlain(around, piece))
        run.as = PLAIN;
      const last = runs.at(-1);
      if (last && last.as === run.as && same(last, run)) last.text += text;
      else runs.push(run);
    }
  // The browser keeps a line break at the end of a paragraph so it has height: not text. One
  // without words may still say what those will look like.
  const last = runs.at(-1);
  if (last?.text?.endsWith("\n")) {
    last.text = last.text.slice(0, -1);
    const says = last.set || (last.as && last.as !== PLAIN);
    if (!last.text && (runs.length > 1 || !says)) runs.pop();
  }
  return runs;
}

function same(a: WordRun, b: WordRun) {
  return (
    !!a.b === !!b.b &&
    !!a.i === !!b.i &&
    !!a.u === !!b.u &&
    !!a.s === !!b.s &&
    (a.rid ?? "") === (b.rid ?? "") &&
    (a.anchor ?? "") === (b.anchor ?? "") &&
    a.kept === b.kept &&
    JSON.stringify(a.set) === JSON.stringify(b.set)
  );
}

/** Runs as opened, reduced to what readRuns gives back, to tell what changed. Those of a
 * paragraph with an `id` have the names they were drawn with. */
export function normalize(
  runs: WordRun[],
  base: Look = {},
  id?: string,
): WordRun[] {
  const out: WordRun[] = [];
  let at = 0;
  for (const run of runs) {
    if (run.image !== undefined || !run.text) continue;
    const item: WordRun = { text: run.text };
    if (run.rid) item.rid = run.rid;
    if (run.anchor) item.anchor = run.anchor;
    if (run.kept) item.kept = run.kept;
    else {
      if (run.b ?? base.b) item.b = true;
      if (run.i ?? base.i) item.i = true;
      if (run.u) item.u = true;
      if (run.s) item.s = true;
      if (id) item.as = `${id}:${at}`;
    }
    at += lengthOf(run.text);
    out.push(item);
  }
  return out;
}

/** Whether two paragraphs say the same and look the same, however their runs are cut. A run that
 * doesn't say what it looks like is taken to look as it did. */
function equal(a: WordRun[], b: WordRun[]) {
  const [left, right] = [[...a], [...b]];
  let [one, other] = [left.shift(), right.shift()];
  while (one && other) {
    if (!same(one, other)) return false;
    if (one.as && other.as && one.as !== other.as) return false;
    const [mine, theirs] = [one.text ?? "", other.text ?? ""];
    const length = Math.min(mine.length, theirs.length);
    if (mine.slice(0, length) !== theirs.slice(0, length)) return false;
    one =
      mine.length > length
        ? { ...one, text: mine.slice(length) }
        : left.shift();
    other =
      theirs.length > length
        ? { ...other, text: theirs.slice(length) }
        : right.shift();
  }
  return !one && !other;
}

/** How many tables something stands in, up to a box it's somewhere in. */
function tablesOut(box: Element, inner: Element) {
  let count = 0;
  for (let at: Element | null = inner; at && at !== box; at = at.parentElement)
    if (at.classList.contains("word-table")) count++;
  return count;
}

type Known = { id: string; container: Element };

/** Which of some places follow each other: as many of them as do, in the order they're in. */
export function inOrder(places: number[]): boolean[] {
  // Where the lowest one stands that ends a row of so many, and the one before each.
  const ends: number[] = [];
  const before: number[] = [];
  places.forEach((place, at) => {
    let long = ends.length;
    while (long > 0 && places[ends[long - 1]!]! >= place) long--;
    before[at] = ends[long - 1] ?? -1;
    ends[long] = at;
  });
  const found = places.map(() => false);
  for (let at = ends.at(-1) ?? -1; at >= 0; at = before[at]!) found[at] = true;
  return found;
}

/** The paragraphs that were there and still stand where they did, from first to last. What the
 * browser split off carries its neighbour's id: the first of those is the one that was there. One
 * that has been dragged to somewhere else is another one there. */
function there(blocks: Standing[], original: Map<string, WordRun[]>) {
  const places = new Map([...original.keys()].map((id, at) => [id, at]));
  const first = new Map<string, HTMLElement>();
  for (const { element } of blocks) {
    const { id } = element.dataset;
    if (id && places.has(id) && !first.has(id)) first.set(id, element);
  }
  const known = inOrder([...first.keys()].map((id) => places.get(id)!));
  return new Set([...first.values()].filter((_, at) => known[at]));
}

/** One that holds more than Aether can write: it's kept as it is. */
export const isLocked = (one: Element) =>
  (one as HTMLElement).dataset.locked !== undefined;

/** What has been said of a paragraph's look since the document was opened. */
export const saidOf = ({ dataset }: HTMLElement): Dress | undefined =>
  dataset.look ? JSON.parse(dataset.look) : undefined;

/** The paragraphs whose floating things hang from this one now, that did from others. */
function heldBy(paragraph: HTMLElement, id?: string) {
  const all = paragraph.querySelectorAll<HTMLElement>(".word-anchor[data-of]");
  const from = new Set([...all].map((mark) => mark.dataset.of!));
  from.delete(id ?? "");
  return from.size ? [...from] : undefined;
}

/** The changes, paragraph by paragraph. `blocks` are the paragraphs in the order they now stand;
 * `original` the runs each paragraph id opened with. */
export function diffParagraphs(
  blocks: Standing[],
  original: Map<string, WordRun[]>,
  locked: Set<string>,
): ParagraphOp[] {
  const ops: ParagraphOp[] = [];
  const kept = there(blocks, original);
  const seen = new Set<string>();
  let made = 0;
  type Fresh = {
    runs: WordRun[];
    container: Element;
    like?: string;
    look?: Dress;
    holds?: string[];
  };
  const insert = (
    { runs, like, look, holds }: Fresh,
    where: { after?: string; before?: string },
    outside = 0,
  ) => {
    const id = `n${++made}`;
    ops.push({
      op: "insert",
      ...where,
      ...(outside && { outside }),
      ...(like && { like }),
      ...(look && { look }),
      ...(holds && { holds }),
      id,
      runs,
    });
    return id;
  };
  /** The one before. */
  let last = null as Known | null;
  /** New ones with none before them in what they're in. */
  let early: Fresh[] = [];
  const standing = new Set(blocks.map(({ element }) => element.dataset.id));
  const settle = (next?: Known) => {
    for (const fresh of early) {
      const { container } = fresh;
      const { first } = (container as HTMLElement).dataset;
      if (first && original.has(first) && !standing.has(first))
        // All of a cell's own have gone: it's there where they were.
        insert(fresh, { before: first });
      else if (next && container.contains(next.container))
        insert(
          fresh,
          { before: next.id },
          tablesOut(container, next.container),
        );
      else if (last) {
        // Nothing of what they're in is left: they follow what there was before it.
        const page = last.container.closest(".word-page") ?? last.container;
        const out = tablesOut(page, last.container);
        last = { id: insert(fresh, { after: last.id }, out), container: page };
      } else if (next) insert(fresh, { before: next.id });
      else last = { id: insert(fresh, {}), container };
    }
    early = [];
  };
  for (const { element, rest, container } of blocks) {
    const { id } = element.dataset;
    if (id && kept.has(element)) {
      seen.add(id);
      const look = saidOf(element);
      if (look) ops.push({ op: "look", id, look });
      if (!locked.has(id)) {
        const runs = readRuns(element, rest);
        const holds = heldBy(element, id);
        if (holds || !equal(runs, original.get(id) ?? []))
          ops.push({ op: "set", id, runs, ...(holds && { holds }) });
      }
      settle({ id, container });
      last = { id, container };
      continue;
    }
    // What was split off looks like what it was split from, or as it says itself.
    const fresh: Fresh = {
      runs: readRuns(element, rest),
      container,
      like: element.dataset.like ?? id,
      look: saidOf(element),
      holds: heldBy(element),
    };
    if (last && container.contains(last.container)) {
      // After a table, not in the cell it ends with.
      const out = tablesOut(container, last.container);
      last = { id: insert(fresh, { after: last.id }, out), container };
    } else early.push(fresh);
  }
  settle();
  for (const id of original.keys())
    if (!seen.has(id)) ops.push({ op: "delete", id });
  return ops;
}

/** Paste as plain text, so nothing foreign comes into the page. */
export function plainPaste(event: React.ClipboardEvent) {
  event.preventDefault();
  const text = event.clipboardData.getData("text/plain");
  if (text) document.execCommand("insertText", false, text);
}

/** What ⌘B, ⌘I and ⌘U do to the letters that are selected. */
export function markOf(event: React.KeyboardEvent) {
  if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey)
    return null;
  const { key } = event;
  const marks = { b: "bold", i: "italic", u: "underline" } as const;
  return marks[key.toLowerCase() as keyof typeof marks] ?? null;
}

/** The marks Aether writes back, from the toolbar or the keyboard. */
export function mark(
  command: "bold" | "italic" | "underline" | "strikeThrough",
) {
  document.execCommand("styleWithCSS", false, "false");
  document.execCommand(command);
}
