import type { KeyboardEvent } from "react";
import { endPage, putLine } from "./breaks";
import type { Cells } from "./cells";
import { restyle } from "./format";
import { cellsIn, change, newTable } from "./grid";
import type { Looks } from "./looks";
import { isLocked } from "./paragraphs";
import type { Pages } from "./pages";
import type { Size } from "./photos";
import { changePicture, fitted, pictureIn, putPicture } from "./pictures";
import { besides, cut, isTable, paragraphAt } from "./shape";
import type { Act, Extras } from "./useTools";

/** What the tools can do to a document besides what they do to any text: its styles, tables and
 * pictures, and where its pages end. */

export type WordActs = {
  style: (id: string) => void;
  /** To the rows and columns that are selected in a table. */
  cells: (what: Cells) => void;
  /** A new table, so many rows high and so many columns wide. */
  table: (size: [number, number]) => void;
  /** The end of a page, and a line across it. */
  page: () => void;
  rule: () => void;
  /** A picture that has been taken in, and how large it is by itself; and to the one that's
   * selected. */
  picture: (name: string, size: Size) => void;
  pictured: (more: { box?: Size; alt?: string }) => void;
  /** Takes out what's selected. */
  takeOut: () => void;
};

const acts: Extras<Pages, WordActs>["acts"] = (act: Act<Looks>, pages) => ({
  style: (id) => act("style", (text, looks) => restyle(text, looks, id)),
  cells: (what) => act("table", (text, looks) => change(text, looks, what)),
  table: (size) =>
    act("table", (text, looks) => {
      const p = placeFor(text);
      if (p) newTable(p, size, pages.current!.roomAt(p), looks);
    }),
  page: () => act("page", endPage),
  rule: () => act("rule", putLine),
  picture: (name, size) =>
    act("picture", (text, looks) => {
      const p = paragraphAt(text);
      if (!p) return;
      putPicture(text, looks, name, fitted(size, pages.current!.roomFor(p)));
    }),
  pictured: (more) =>
    act("picture", (text, looks) => changePicture(text, looks, more)),
  takeOut: () => act("picture", cut),
});

export const WORD: Extras<Pages, WordActs> = {
  acts,
  seen: (text, looks, picked) => ({
    cells: cellsIn(text),
    picture: picked && pictureIn(text, looks),
  }),
};

/** What a key does that only a document knows: the end of a page, and its headings. */
export function wordKey(
  event: KeyboardEvent,
  acts: WordActs,
  looks?: Looks,
): (() => void) | null {
  if (!(event.metaKey || event.ctrlKey) || event.shiftKey) return null;
  if (event.key === "Enter" && !event.altKey) return acts.page;
  const digit = Number(/^Digit([0-6])$/.exec(event.code)?.[1] ?? NaN);
  if (!event.altKey || Number.isNaN(digit)) return null;
  const id = digit ? looks?.heading(digit) : looks?.style()?.id;
  return id === undefined ? null : () => acts.style(id);
}

/** The paragraph that something new is put after. Not one that a field goes on in, as a table of
 * contents does: the one after that. */
function placeFor(text: HTMLElement) {
  const p = paragraphAt(text);
  if (!p || !isLocked(p)) return p;
  const all = besides(p);
  const next = all.slice(all.indexOf(p)).find((one) => !isLocked(one));
  return next && !isTable(next) ? next : p;
}
