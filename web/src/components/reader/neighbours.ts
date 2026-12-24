import type { WordLine, WordShape } from "@/lib/files";

/** What the paragraphs and tables of a document are to each other where they stand: how much room
 * is between them, and which are in one box. That changes as they're split, joined and moved. */

/** A table, or one that's put somewhere else on the page (`apart`). */
type Table = { type: "table"; apart: boolean };
type Paragraph = WordShape & { type?: "p" };
type Neighbour = Paragraph | Table;

export type Among = {
  /** The room over it. */
  above: number;
  /** What of that it asks for itself, and what it wants under it. */
  before: number;
  after: number;
  lines: NonNullable<WordShape["lines"]>;
  /** In one box with the one above. */
  joined: boolean;
};

const paragraph = (one?: Neighbour) =>
  one && one.type !== "table" ? one : undefined;

/** `adds`: both the room under the one and that over the next count, not only the larger, as in
 * documents of an older kind. `cell`: the last one has nothing to be kept away from. */
export function among(
  all: Neighbour[],
  { adds, cell }: { adds?: boolean; cell?: boolean } = {},
): Among[] {
  let left = 0;
  return all.map((one, at) => {
    if (one.type === "table") {
      const above = one.apart ? 0 : left;
      if (!one.apart) left = 0;
      return { above, before: 0, after: 0, lines: {}, joined: false };
    }
    const last = paragraph(all[at - 1]);
    const next = paragraph(all[at + 1]);
    const before = room(one, "before", last, !at);
    const after = room(one, "after", next, !!cell && at === all.length - 1);
    const above = adds ? left + before : Math.max(left, before);
    if (!one.frame) left = after;
    const joined = boxed(last, one);
    return { above, before, after, joined, lines: linesOf(one, joined, next) };
  });
}

const BITS = { before: 1, after: 2 };

/** The room a paragraph wants on one side of it. */
function room(
  one: WordShape,
  side: "before" | "after",
  other: WordShape | undefined,
  edge: boolean,
) {
  // Two of a kind may want none between them.
  if (one.contextual && other && other.style === one.style) return 0;
  if (!((one.auto ?? 0) & BITS[side])) return one[side];
  // As on a web page: none within a list, and the larger of two is enough.
  const theirs = side === "before" && (other?.auto ?? 0) & BITS.after;
  return (one.list && other?.list) || edge || theirs ? 0 : one[side];
}

/** Whether two have the same border, all around both. */
function boxed(one: WordShape | undefined, other: WordShape) {
  if (!one?.lines || !other.lines) return false;
  if (one.left !== other.left || (one.right ?? 0) !== (other.right ?? 0))
    return false;
  const sides = Object.keys({ ...one.lines, ...other.lines });
  return sides.every((side) =>
    same(
      one.lines![side as keyof typeof one.lines],
      other.lines![side as keyof typeof other.lines],
    ),
  );
}

const same = (one?: WordLine, other?: WordLine) =>
  !!one &&
  !!other &&
  one.w === other.w &&
  one.color === other.color &&
  one.style === other.style &&
  one.space === other.space;

/** The lines around one: between two that are in a box together there's only what's said to be. */
function linesOf(one: WordShape, joined: boolean, next?: WordShape) {
  const lines = { ...one.lines };
  if (joined) {
    delete lines.top;
    if (lines.between) lines.top = lines.between;
  }
  if (next && boxed(one, next)) delete lines.bottom;
  return lines;
}
