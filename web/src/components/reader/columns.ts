import { spotsOf } from "./cells";
import { linesOf, widthsOf } from "./tables";

/** The columns of a table made wider and narrower with the mouse, by the line between two of them. */

const ASIDE = ".word-anchor, .word-thing, .word-layer";
/** So near to a line is on it, in pixels. */
export const REACH = 5;
/** A column isn't made narrower than this, in points: a letter still fits in it. */
const LEAST = 18;

/** The line at the right of some columns of a table: `at` is how many, and the rest is where it
 * goes on the screen, through the rows that follow each other there. */
export type Edge = {
  table: HTMLElement;
  at: number;
  x: number;
  top: number;
  bottom: number;
};

const cellOf = (one: Element | null) =>
  one?.closest<HTMLElement>(".word-page .word-cell");

/** The one that's near a place on the screen: in a cell, or just right of the table's last. */
export function edgeAt(target: Element, x: number, y: number): Edge | null {
  const cell =
    cellOf(target) ?? cellOf(document.elementFromPoint(x - REACH, y));
  const table = cell?.closest<HTMLElement>(".word-table");
  if (!table || table.dataset.fixed !== undefined || table.closest(ASIDE))
    return null;
  const { left, right } = cell!.getBoundingClientRect();
  const after = Math.abs(right - x) <= REACH;
  if (!after && Math.abs(x - left) > REACH) return null;
  const spot = spotsOf(linesOf(table)).find(({ box }) => box === cell);
  const at = spot && (after ? spot.column + spot.span : spot.column);
  // What's left of the first one is the table's own place.
  if (!at || getComputedStyle(table).direction === "rtl") return null;
  const { top, bottom } = pieceOf(cell!.closest<HTMLElement>(".word-rows")!);
  return { table, at, x: after ? right : left, top, bottom };
}

/** From where to where the rows of a table go on without the end of a page. */
function pieceOf(rows: HTMLElement) {
  let { top, bottom } = rows.getBoundingClientRect();
  for (const way of ["previous", "next"] as const) {
    let one = rows[`${way}ElementSibling`];
    while (one?.classList.contains("word-rows")) {
      const rect = one.getBoundingClientRect();
      const gap = way === "next" ? rect.top - bottom : top - rect.bottom;
      if (gap > 2) break;
      if (way === "next") bottom = rect.bottom;
      else top = rect.top;
      one = one[`${way}ElementSibling`];
    }
  }
  return { top, bottom };
}

/** How wide the columns of a table are, in points: those that are as wide as their words want, too.
 * `each` is how many pixels a point is. */
export function widthsIn(table: HTMLElement, each: number): number[] {
  const said = widthsOf(table);
  if (said.some(Boolean)) return said;
  const spots = spotsOf(linesOf(table));
  const many = Math.max(...spots.map(({ column, span }) => column + span));
  const found = Array.from({ length: many }, () => 0);
  for (const { box, column, span } of spots)
    for (let one = column; one < column + span; one++)
      if (span === 1 || !found[one])
        found[one] = box.getBoundingClientRect().width / each / span;
  return found;
}

/** The columns once the line after so many of them has been pulled so far. What one gains the next
 * one loses; after the last there's only so much `room` for all of them. */
export function pulled(
  widths: number[],
  at: number,
  by: number,
  room: number,
): number[] {
  const own = at - 1;
  const was = widths[own]!;
  const next = widths[at];
  const others = widths.reduce((sum, one) => sum + one, 0) - was;
  const most = next === undefined ? room - others : was + next - LEAST;
  // One that's narrower already, or a table that's wider, stays so.
  const wide = Math.min(
    Math.max(was + by, Math.min(was, LEAST)),
    Math.max(was, most),
  );
  return widths.map((one, n) =>
    n === own ? wide : n === at ? was + next! - wide : one,
  );
}
