import type { WordRun } from "@/lib/files";
import { rangeIn } from "./lines";
import type { Looks } from "./looks";
import { KEPT, lengthOf } from "./paragraphs";
import type { Size } from "./photos";
import {
  cut,
  goTo,
  holding,
  isFree,
  paragraphAt,
  pickedIn,
  placeOf,
  reword,
} from "./shape";

/** Pictures among the words of a document: how one is put in, made larger or smaller, and
 * described. */

/** How much of the text's width one can take. */
export const SHARES = { small: 1 / 3, medium: 2 / 3, full: 1 } as const;
export type Share = keyof typeof SHARES;

const round = (value: number) => Math.round(value * 10) / 10;

/** A picture's size where there's only so much room: as large as it is by itself, or so wide. */
export function fitted([w, h]: Size, [wide, high]: Size, asked = w): Size {
  const width = Math.max(1, Math.min(asked, wide, (high * w) / h));
  return [round(width), round((width * h) / w)];
}

/** How wide it is to be for that much of the room. */
export const shareOf = (share: Share, [wide]: Size) => wide * SHARES[share];

/** Puts one in where the caret is, in place of what's selected. */
export function putPicture(
  text: HTMLElement,
  looks: Looks,
  name: string,
  box: Size,
) {
  cut(text, looks, true);
  const range = rangeIn(text);
  const place = range && placeOf(range.startContainer, range.startOffset);
  if (!place || !isFree(place.p)) return;
  const { p, at } = place;
  const [width, height] = box;
  const held: WordRun = { image: name, width, height, sizes: true };
  looks.kit.kept.set(name, { text: KEPT, kept: name, held: [held] });
  // Of lines whose height is said one would only see a strip of it.
  if (looks.of(p).exact) looks.say(p, { line: 1 });
  reword(place, at, looks, () => [{ ...looks.kit.kept.get(name), box }]);
  goTo({ p, at: at + lengthOf(KEPT) });
}

/** A picture that can be changed: how large it is, in points, and what it shows. */
export type Picture = { name: string; box: Size; alt: string };

/** The one that's selected by itself. */
export function pictureIn(text: HTMLElement, looks: Looks): Picture | null {
  const { kept: name = "", box, alt } = pickedIn(text)?.dataset ?? {};
  const [held, more] = looks.kit.kept.get(name)?.held ?? [];
  if (!held?.sizes || more) return null;
  const { thing, width = thing?.w ?? 0, height = thing?.h ?? 0 } = held;
  return {
    name,
    box: box ? (box.split(" ").map(Number) as Size) : [width, height],
    alt: alt ?? held.alt ?? "",
  };
}

/** Makes the picture that's selected larger or smaller, or says what it shows. */
export function changePicture(
  text: HTMLElement,
  looks: Looks,
  more: { box?: Size; alt?: string },
) {
  const [own, p] = [pictureIn(text, looks), paragraphAt(text)];
  if (!own || !p) return;
  const words = looks
    .words(p)
    .map((run) => (run.kept === own.name ? { ...run, ...more } : run));
  holding(text, () => looks.draw(p, words));
}

/** Takes one out again that the server couldn't take in, wherever it is. */
export function dropPicture(text: HTMLElement, looks: Looks, name: string) {
  const sign = `[data-kept="${CSS.escape(name)}"]`;
  const p = text.querySelector(sign)?.closest("p");
  const at = p && placeOf(p, 0);
  if (!at) return false;
  const words = looks.words(at.p).filter((run) => run.kept !== name);
  holding(text, () => looks.draw(at.p, words));
  return true;
}
