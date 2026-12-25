import type { TableOp, ParagraphOp, WordRun } from "@/lib/files";
import { equal, readRuns, saidOf } from "./paragraphs";

/** What has changed in a text since it was opened, to be written into the file: its paragraphs and
 * tables as they now stand are read back and compared with those that were there. */

/** A paragraph or a table as it now stands: its element, those a paragraph goes on in, if any, and
 * what it's in (the page, a table cell, a text box). */
export type Standing = {
  element: HTMLElement;
  rest?: HTMLElement[];
  container: HTMLElement;
};

/** Whether something wasn't there when the document was opened: a table, or a cell of one. */
export const isNew = (name = "") => name.startsWith("+");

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
 * that has been dragged to somewhere else is another one there. A cell takes its own along,
 * wherever it stands when rows have come or gone: `homes` says which one each of them was in. */
function there(
  blocks: Standing[],
  original: Map<string, WordRun[]>,
  homes?: Map<string, string>,
) {
  const places = new Map([...original.keys()].map((id, at) => [id, at]));
  const seen = new Set<string>();
  const boxes = new Map<string | undefined, [number, HTMLElement][]>();
  for (const { element, container } of blocks) {
    const { id = "" } = element.dataset;
    const at = places.get(id);
    if (at === undefined || seen.has(id)) continue;
    seen.add(id);
    const cell = homes && container.dataset.cell;
    if (homes?.get(id) !== cell) continue;
    boxes.set(cell, [...(boxes.get(cell) ?? []), [at, element]]);
  }
  const found = new Set<HTMLElement>();
  for (const all of boxes.values()) {
    const known = inOrder(all.map(([at]) => at));
    all.forEach(([, element], at) => known[at] && found.add(element));
  }
  return found;
}

/** How many tables something stands in, up to a box it's somewhere in. */
function tablesOut(box: Element, inner: Element) {
  let count = 0;
  for (let at: Element | null = inner; at && at !== box; at = at.parentElement)
    if (at.classList.contains("word-table")) count++;
  return count;
}

/** The paragraphs whose floating things hang from this one now, that did from others. */
function heldBy(paragraph: HTMLElement, id?: string) {
  const all = paragraph.querySelectorAll<HTMLElement>(".word-anchor[data-of]");
  const from = new Set([...all].map((mark) => mark.dataset.of!));
  from.delete(id ?? "");
  return from.size ? [...from] : undefined;
}

/** The section of a document that something is in, if that has several. */
const sectionOf = (one: Element) =>
  one.closest<HTMLElement>("[data-section]")?.dataset.section;

type Known = { id: string; container: Element; section?: string };

/** The changes, in the order things stand in. `original` has the runs each paragraph opened with,
 * by its id, and `homes` the cells of those that are in one; `laid` says how a table is to stand,
 * if that's another way than it did. */
export function diffParagraphs(
  blocks: Standing[],
  original: Map<string, WordRun[]>,
  locked: Set<string>,
  laid?: (table: HTMLElement) => Omit<TableOp, "op"> | null,
  homes?: Map<string, string>,
): ParagraphOp[] {
  const ops: ParagraphOp[] = [];
  const kept = there(blocks, original, homes);
  const seen = new Set<string>();
  const standing = new Set(blocks.map(({ element }) => element.dataset.id));
  let made = 0;
  /** The one before. */
  let last = null as Known | null;

  /** What the document calls one that's still where it was. */
  const nameOf = ({ element }: Standing) => {
    const { table } = element.dataset;
    if (table) return isNew(table) ? undefined : table;
    return kept.has(element) ? element.dataset.id : undefined;
  };
  /** Where something new goes. It's the one before what comes next. */
  const place = (id: string, { element, container }: Standing, at: number) => {
    const { cell, first } = container.dataset;
    const before = last;
    const section = sectionOf(element);
    last = { id, container, section };
    const beside = (where: "after" | "before", one: Known, box: Element) => {
      // Beside a table, not in one of its cells.
      const outside = tablesOut(box, one.container);
      return { [where]: one.id, ...(outside && { outside }) };
    };
    const next = blocks.slice(at + 1).find(nameOf);
    const known = next && { id: nameOf(next)!, container: next.container };
    const follows = known && container.contains(known.container);
    if (before && container.contains(before.container)) {
      // What begins a section isn't of the one before.
      const begins = before.section !== section;
      if (begins && follows && sectionOf(next!.element) === section)
        return beside("before", known, container);
      return beside("after", before, container);
    }
    // The first in a cell that's new, too.
    if (isNew(cell)) return { into: cell };
    // All of a cell's own have gone: it's there where they were.
    if (first && original.has(first) && !standing.has(first))
      return { before: first };
    if (follows) return beside("before", known, container);
    if (before) {
      // Nothing of what they're in is left: they follow what there was before it.
      const page = before.container.closest(".word-page") ?? before.container;
      last = { id, container: page, section };
      return beside("after", before, page);
    }
    return known ? { before: known.id } : {};
  };

  blocks.forEach((block, at) => {
    const { element, rest, container } = block;
    const { id, table, like } = element.dataset;
    if (table) {
      const grid = laid?.(element);
      if (!grid) return;
      const where = isNew(table) && place(table, block, at);
      ops.push({ op: "grid", ...where, ...grid });
      return;
    }
    const look = saidOf(element);
    if (id && kept.has(element)) {
      seen.add(id);
      if (look) ops.push({ op: "look", id, look });
      if (!locked.has(id)) {
        const runs = readRuns(element, rest);
        const holds = heldBy(element, id);
        if (holds || !equal(runs, original.get(id) ?? []))
          ops.push({ op: "set", id, runs, ...(holds && { holds }) });
      }
      last = { id, container, section: sectionOf(element) };
      return;
    }
    // What was split off looks like what it was split from, or as it says itself.
    const own = like ?? id;
    const holds = heldBy(element);
    // One in a copy on a slide that can't be typed into is as it was there.
    const as = own && locked.has(own) && container.dataset.cell?.includes(":");
    const name = `n${++made}`;
    ops.push({
      op: "insert",
      ...place(name, block, at),
      ...(own && { like: own }),
      ...(look && { look }),
      ...(holds && { holds }),
      id: name,
      ...(!as && { runs: readRuns(element, rest) }),
    });
  });
  for (const id of original.keys())
    if (!seen.has(id)) ops.push({ op: "delete", id });
  return ops;
}
