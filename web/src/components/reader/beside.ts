import type { WordPage, WordThing } from "@/lib/files";
import { PT } from "./tabs";
import { drawn, type Kit } from "./word";

/** What floats in a document: where it lies on its page, and what it leaves to the words. */

/** Less than this beside something is too little for words: an inch, as in Word. */
const NARROW = 96;

const px = (value: number) => `${+value.toFixed(2)}px`;

/** A stretch the words can't use: the whole width, or a part of it at one side. */
export type Block = {
  side: "all" | "left" | "right";
  top: number;
  end: number;
  wide: number;
  /** From one page's text to the next's. */
  gap?: boolean;
};

/** The page something is on, in pixels: how far its text is from the top of the paper and from
 * its foot, and how high the paper is. */
export type On = {
  page: WordPage;
  number: number;
  height: number;
  top: number;
  bottom: number;
  /** How far the paper's left edge is from where the words begin that x is counted from. */
  shift: number;
};

/** Where something lies, from the top left of the page's text. `paragraph` is how far down the
 * one begins that it belongs to, `cell` the cell or the column that's in. */
export function place(
  { w, h, at }: WordThing,
  { page, number, height, top, bottom, shift }: On,
  paragraph: number,
  cell?: { left: number; width: number },
) {
  const { side_x, side_y, from_x, from_y, x = 0, y = 0 } = at!;
  const width = page.width * PT;
  const [left, right] = [page.left * PT, page.right * PT];
  const odd = number % 2 === 1;
  let across: [number, number] = [left - shift, width - left - right];
  if (from_x === "page") across = [-shift, width];
  else if (from_x === "leftMargin" || (from_x === "insideMargin" && odd))
    across = [-shift, left];
  else if (from_x === "rightMargin" || from_x === "outsideMargin")
    across = [width - right - shift, right];
  else if (cell && from_x !== "margin") across = [cell.left, cell.width];
  let down: [number, number] = [paragraph, 0];
  if (from_y === "page") down = [-top, height];
  else if (from_y === "margin") down = [0, height - top - bottom];
  else if (from_y === "topMargin") down = [-top, top];
  else if (from_y === "bottomMargin") down = [height - top - bottom, bottom];
  const put = (
    [from, room]: [number, number],
    size: number,
    side: string | undefined,
    away: number,
  ) => {
    const end = side === "right" || side === "bottom";
    if (end || (side === "outside" && odd) || (side === "inside" && !odd))
      return from + room - size;
    if (side === "center") return from + (room - size) / 2;
    return from + (side ? 0 : away * PT);
  };
  return {
    x: put(across, w * PT, side_x, x),
    y: put(down, h * PT, side_y, y),
  };
}

/** What the words can't use beside something, on a page or in a column whose text is so wide.
 * They stand on one side of it: the one that says so, or that has more room. */
export function around(
  { w, h, at }: WordThing,
  { x, y }: { x: number; y: number },
  room: number,
): Block | null {
  if (!at || at.wrap === "none") return null;
  const [left = 0, over = 0, right = 0, under = 0] = at.pad ?? [];
  const start = x - left * PT;
  const end = x + (w + right) * PT;
  const top = y - over * PT;
  const bottom = y + (h + under) * PT;
  if (at.wrap !== "above" && (end <= 0 || start >= room)) return null;
  const before = start >= NARROW && at.beside !== "right";
  const after = room - end >= NARROW && at.beside !== "left";
  if (at.wrap === "above" || (!before && !after))
    return { side: "all", top, end: bottom, wide: room };
  if (after && (!before || room - end >= start))
    return { side: "left", top, end: bottom, wide: Math.max(1, end) };
  return { side: "right", top, end: bottom, wide: Math.max(1, room - start) };
}

/** Whether something stands where it does whatever its paragraph's place. */
export const fixed = ({ at }: WordThing) =>
  !!at && !/^(paragraph|line)$/.test(at.from_y);

/** What holds the floats of a box, before its words. */
export function gapsIn(box: HTMLElement): HTMLElement {
  const known = box.firstElementChild as HTMLElement | null;
  if (known?.classList.contains("word-gaps")) return known;
  const host = document.createElement("div");
  host.className = "word-gaps";
  host.contentEditable = "false";
  host.setAttribute("aria-hidden", "true");
  box.prepend(host);
  return host;
}

/** Keeps words off some stretches with floats at the start of their box: narrow ones that go
 * down to where a stretch begins, and the stretch itself. The host may go beyond the margins. */
export function fence(
  host: HTMLElement,
  blocks: Block[],
  beyond = { left: 0, right: 0 },
) {
  const floats: string[] = [];
  // The two edges go down each by itself, but no float may begin above one before it.
  const edge = { left: 0, right: 0 };
  let last = 0;
  const down = (side: "left" | "right", to: number) => {
    const from = Math.max(edge[side], last);
    if (to - from > 0.01)
      floats.push(
        `float:${side};clear:${side};width:0;height:${px(to - from)}`,
      );
    edge[side] = Math.max(to, from);
  };
  for (const { side, top, end, wide: part } of blocks) {
    const from = Math.max(
      top,
      last,
      side === "all" ? Math.max(edge.left, edge.right) : edge[side],
    );
    const height = end - from;
    if (height <= 0) continue;
    const near = side === "right" ? "right" : "left";
    down(near, from);
    floats.push(
      side === "all"
        ? `float:left;clear:both;width:100%;height:${px(height)}`
        : `float:${side};clear:${side};width:${px(part + beyond[side])};height:${px(height)}`,
    );
    edge[near] = end;
    if (side === "all") edge.left = edge.right = end;
    last = from;
  }
  while (host.childNodes.length > floats.length) host.lastChild!.remove();
  floats.forEach((css, at) => {
    const float =
      (host.children[at] as HTMLElement | undefined) ??
      host.appendChild(document.createElement("div"));
    if (float.style.cssText !== css) float.style.cssText = css;
  });
}

/** In a cell, a column or a header words go around something as they do on the web. */
export function besideWords(mark: HTMLElement, thing: WordThing, kit: Kit) {
  if (mark.childNodes.length) return;
  const { w, h, at } = thing;
  const [left = 0, top = 0, right = 0, bottom = 0] = at?.pad ?? [];
  const end = at?.side_x === "right" || at?.side_x === "outside";
  const p = mark.parentElement!;
  const alone =
    at?.wrap === "above" || mark.parentElement!.clientWidth - w * PT < NARROW;
  const shape = drawn(thing, kit);
  mark.append(shape);
  const high = shape.querySelector("[data-fits]") ? "auto" : `${h}pt`;
  Object.assign(mark.style, {
    display: "block",
    float: alone ? "none" : end ? "right" : "left",
    width: `${w}pt`,
    height: high,
    margin: `${top}pt ${right}pt ${bottom}pt ${left}pt`,
  });
  // One that lies under the words it belongs to comes after them.
  const under = at?.from_y === "paragraph" && (at.y ?? 0) * PT;
  if (alone && under && under > p.offsetHeight / 2) p.append(mark);
}

/** Takes back what stands among the words. */
export function unstand(mark: Element) {
  mark.replaceChildren();
  mark.removeAttribute("style");
}

/** On a phone something that floats stands over the words it belongs to, no wider than those. */
export function stand(mark: Element, thing: WordThing, kit: Kit, room: number) {
  const box = mark as HTMLElement;
  // What lies across a page behind its words is only in the way here.
  const { w, h, at } = thing;
  if ((at?.behind && w * PT > room * 0.6) || !box.closest(".word-page")) return;
  if (!box.childNodes.length) box.append(drawn(thing, kit));
  const zoom = Math.min(1, room / (w * PT));
  const small = w * PT * zoom < room * 0.45 && at?.wrap === "square";
  const end = at?.side_x === "right" || (at?.x ?? 0) * PT > room / 2;
  Object.assign(box.style, {
    display: "block",
    float: small ? (end ? "right" : "left") : "none",
    width: px(w * PT),
    height: box.querySelector("[data-fits]") ? "auto" : px(h * PT),
    zoom: String(zoom),
    margin: small ? (end ? "4px 0 8px 14px" : "4px 14px 8px 0") : "8px auto",
  });
}
