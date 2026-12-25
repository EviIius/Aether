import type { Dress } from "@/lib/files";
import { rangeIn } from "./lines";
import { cellAround, type Looks } from "./looks";
import { PLAIN, saidOf } from "./paragraphs";
import {
  besideIn,
  cut,
  emptied,
  enter,
  goTo,
  isFree,
  lengthIn,
  paragraphAt,
  parted,
  placeOf,
  precede,
  type Place,
} from "./shape";

/** What parts the text of a document: the end of a page, and a line across it. */

/** Where something is put, in place of what's selected. */
function placeIn(text: HTMLElement, looks: Looks): Place | null {
  cut(text, looks, true);
  const range = rangeIn(text);
  const place = range && placeOf(range.startContainer, range.startOffset);
  return place && isFree(place.p) ? place : null;
}

/** Like the ordinary text of the document. */
const plain = (looks: Looks): Dress => {
  const style = looks.style()?.id;
  return style ? { style } : {};
};

/** Ends the page at the caret: what's after it goes on on the next one. The words before it have
 * the break at their end, as in Word. A table has none. */
export function endPage(text: HTMLElement, looks: Looks) {
  const here = paragraphAt(text);
  const place = here && !cellAround(here) && placeIn(text, looks);
  if (!place) return;
  const { p, at } = place;
  const words = looks.words(p);
  const own = { as: PLAIN, ...besideIn(words, at), text: "\f" };
  if (at) {
    enter(text, looks);
    return looks.draw(p, [...parted(words, at)[0], own]);
  }
  // Nothing is before it: it's in a paragraph by itself, and that's no item of a list or heading.
  const { list, heading } = looks.of(p);
  const { id, like = id } = p.dataset;
  const alike = !list && !heading && { like, look: saidOf(p) };
  precede(p, looks, [own], alike || { look: plain(looks) });
  goTo({ p, at: 0 });
}

/** Puts a line across the page at the caret, and goes on under it. */
export function putLine(text: HTMLElement, looks: Looks) {
  const place = placeIn(text, looks);
  if (!place) return;
  if (place.at) enter(text, looks);
  const range = rangeIn(text)!;
  const { p } = placeOf(range.startContainer, range.startOffset)!;
  precede(p, looks, [], { look: { ...plain(looks), rule: true } });
  goTo({ p, at: 0 });
}

const SIGNS = /^(-{3,}|_{3,}|\*{3,}|={3,}|\u2014-|\u2014{2,})$/;

/** What Enter makes of three hyphens or the like that stand alone in a paragraph: a line. They may
 * have become dashes as they were typed. */
export function ruled(text: HTMLElement, looks: Looks): (() => void) | null {
  const range = rangeIn(text);
  const place = range?.collapsed
    ? placeOf(range.startContainer, range.startOffset)
    : null;
  if (!place || !isFree(place.p) || place.at !== lengthIn(place.p)) return null;
  const { p } = place;
  const { list, heading } = looks.of(p);
  const words = looks.words(p);
  if (list || heading || !SIGNS.test(words.map((run) => run.text).join("")))
    return null;
  return () => {
    const own = emptied(besideIn(words, 0));
    looks.say(p, { ...plain(looks), rule: true }, own);
  };
}
