import { type Box } from "./boxes";
import { rectsOf } from "./lines";
import { boxOf, PT } from "./slide";
import { isTable, thingOf, WORDS } from "./things";

/** What somebody points at on a slide: words, or a thing itself. */

/** So near to the edge of a box it's the box that's meant, not a place in its text. */
const EDGE = 7;
/** So far from a letter it's still meant. */
const LETTER = 3;

/** What's `weak` is a box without a ground of its own, away from its words. */
export type Found = { thing: HTMLElement; words: boolean; weak?: boolean };

/** What's under a point. A box without any ground of its own is only there where it has words, if
 * there's something under it. With a `mouse` the edges of a text box are to move it by. */
export function under(
  surface: HTMLElement,
  x: number,
  y: number,
  { scale, mouse }: { scale: number; mouse: boolean },
): Found | null {
  let weak: HTMLElement | null = null;
  const seen = new Set<HTMLElement>();
  for (const element of document.elementsFromPoint(x, y)) {
    const thing = surface.contains(element) ? thingOf(element) : null;
    if (!thing || seen.has(thing)) continue;
    // Between the shapes of a group there's nothing of it.
    if (element === thing && thing.matches(".slide-group:not([data-stiff])"))
      continue;
    seen.add(thing);
    const text = element.closest<HTMLElement>(WORDS);
    if (!text?.isContentEditable) return { thing, words: false };
    if (mouse && isEdge(thing, x, y, scale)) return { thing, words: false };
    const typed = text.contains(document.activeElement);
    const asks = text.matches(".slide-cell, [data-empty]");
    if (typed || asks || isOver(text, x, y)) return { thing, words: true };
    if (isSolid(text)) return { thing, words: false };
    weak ??= thing;
  }
  return weak && { thing: weak, words: true, weak: true };
}

/** Whether a shape has something behind its words. */
const isSolid = (text: HTMLElement) =>
  !!text.parentElement?.querySelector(
    ":scope > .slide-ground:not([data-line])",
  );

function isOver(text: HTMLElement, x: number, y: number) {
  for (const p of text.querySelectorAll("p"))
    for (const { left, right, top, bottom } of rectsOf(p))
      if (
        x > left - LETTER &&
        x < right + LETTER &&
        y > top - LETTER &&
        y < bottom + LETTER
      )
        return true;
  return false;
}

/** Whether a point is beside the edge of a box, or beside that of a table, however it's turned. */
function isEdge(thing: HTMLElement, x: number, y: number, scale: number) {
  if (thing.matches(".slide-group")) return false;
  const box = boxOf(thing);
  const [across, down] = within(thing, box, x, y, scale);
  const each = scale * PT;
  const { width, height } = isTable(thing)
    ? thing.querySelector("table")!.getBoundingClientRect()
    : { width: box.w * each, height: box.h * each };
  const near = Math.min(EDGE, width / 6, height / 6);
  return Math.min(across, down, width - across, height - down) < near;
}

/** How far a point is into a box from its left and its top, in pixels, as somebody has it who's
 * turned with it. */
function within(
  thing: HTMLElement,
  { x, y, w, h, turn }: Box,
  clientX: number,
  clientY: number,
  scale: number,
) {
  const { left, top } = thing.parentElement!.getBoundingClientRect();
  const each = scale * PT;
  const [dx, dy] = [
    clientX - left - (x + w / 2) * each,
    clientY - top - (y + h / 2) * each,
  ];
  const angle = (-turn * Math.PI) / 180;
  const [cos, sin] = [Math.cos(angle), Math.sin(angle)];
  return [
    dx * cos - dy * sin + (w / 2) * each,
    dx * sin + dy * cos + (h / 2) * each,
  ] as const;
}

/** The place among some words that's under a point. */
export function spotUnder(x: number, y: number): [Node, number] | null {
  const at = document.caretPositionFromPoint?.(x, y);
  if (at) return [at.offsetNode, at.offset];
  const range = document.caretRangeFromPoint?.(x, y);
  return range && [range.startContainer, range.startOffset];
}

/** Puts the caret at a point, in a text that's there. */
export function caretAt(text: HTMLElement, x: number, y: number) {
  const spot = spotUnder(x, y);
  text.focus({ preventScroll: true });
  const selection = getSelection()!;
  if (spot && text.contains(spot[0])) selection.collapse(...spot);
  else {
    selection.selectAllChildren(text);
    selection.collapseToEnd();
  }
}
