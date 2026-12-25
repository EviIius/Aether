/** Where the lines of a paragraph are, and other things to be known of text on a page. */

export type Lines = { tops: number[]; heights: number[] };

/** The place of the last one that passes, or -1. */
function lastOf<T>(list: T[], test: (one: T) => boolean) {
  let at = list.length - 1;
  while (at >= 0 && !test(list[at]!)) at--;
  return at;
}

export const lineAt = (tops: number[], y: number) =>
  Math.max(
    0,
    lastOf(tops, (top) => top <= y + 3),
  );

/** The heights of paragraphs when nothing parted them: measured in two pieces they'd be a little
 * different, and pages would never settle. */
let whole = new WeakMap<Element, { text: string; heights: number[] }>();

/** Has all lines measured again: letters are of another size now. */
export const forgetLines = () => void (whole = new WeakMap());

/** What stands on a line as one piece, whatever is in it. */
const PIECE = ".word-thing, .word-math";

/** Where the words of a paragraph are, and what stands among them. A range alone says of a picture
 * only how high the letters around it are. */
export function* rectsOf(element: HTMLElement): Generator<DOMRect> {
  const range = document.createRange();
  if (!element.querySelector(`${PIECE}, img`)) {
    range.selectNodeContents(element);
    yield* range.getClientRects();
    return;
  }
  const { FILTER_REJECT, FILTER_ACCEPT, FILTER_SKIP } = NodeFilter;
  const walk = document.createTreeWalker(
    element,
    NodeFilter.SHOW_ALL,
    (node) =>
      node.parentElement!.closest(PIECE)
        ? FILTER_REJECT
        : node instanceof Text ||
            (node instanceof Element && node.matches(`${PIECE}, img, br`))
          ? FILTER_ACCEPT
          : FILTER_SKIP,
  );
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    if (node instanceof Element) yield* node.getClientRects();
    else {
      range.selectNodeContents(node);
      yield* range.getClientRects();
    }
  }
}

/** A paragraph's lines: where each is now, and how high it is without what stands between them.
 * `y` says how far down something is that the browser has at a height. */
export function linesOf(
  element: HTMLElement,
  y: (top: number) => number,
  between: { top: number; end: number }[],
): Lines {
  const rect = element.getBoundingClientRect();
  const [top, bottom] = [y(rect.top), y(rect.bottom)];
  const css = getComputedStyle(element);
  const number = (value: string) => parseFloat(value) || 0;
  const over = number(css.paddingTop) + number(css.borderTopWidth);
  const under = number(css.paddingBottom) + number(css.borderBottomWidth);
  const rows: { top: number; bottom: number }[] = [];
  for (const box of rectsOf(element)) {
    if (box.height < 0.5) continue;
    const [high, low] = [y(box.top), y(box.bottom)];
    const same = lastOf(
      rows,
      (row) =>
        Math.min(row.bottom, low) - Math.max(row.top, high) >
        0.5 * Math.min(low - high, row.bottom - row.top),
    );
    const row = rows[same];
    if (row) {
      row.top = Math.min(row.top, high);
      row.bottom = Math.max(row.bottom, low);
    } else rows.push({ top: high, bottom: low });
  }
  if (!rows.length) return { tops: [top], heights: [bottom - top] };
  rows.sort((a, b) => a.top - b.top);
  const tops = rows.map((row) => row.top);
  const text = element.textContent ?? "";
  if (between.length) {
    const known = whole.get(element);
    if (known?.text === text && known.heights.length === rows.length)
      return { tops, heights: known.heights };
  }
  const pitch = number(css.lineHeight) || 18;
  const steps = rows.map((row, at) => {
    const next = rows[at + 1];
    const jump =
      next &&
      between.some((one) => one.top < next.top && one.end > row.bottom - 1);
    return next && !jump ? next.top - row.top : null;
  });
  const heights = rows.map((row, at) => {
    const step = steps[at];
    if (step) return step;
    // A line that something parts from the next is as high as others with letters as large.
    const high = row.bottom - row.top;
    const like = rows.findIndex(
      (one, other) =>
        steps[other] && Math.abs(one.bottom - one.top - high) < 0.5,
    );
    return Math.max(pitch, high, steps[like] ?? 0);
  });
  if (!between.length) {
    // What's left over belongs to the last one.
    const rest = heights.slice(0, -1).reduce((sum, one) => sum + one, 0);
    heights[heights.length - 1] = Math.max(
      1,
      bottom - top - over - under - rest,
    );
  }
  heights[0]! += over;
  heights[heights.length - 1]! += under;
  if (!between.length) whole.set(element, { text, heights });
  return { tops, heights };
}

/** Where a mark without letters of its own stands: at the ones after it. */
export function spot(mark: HTMLElement) {
  if (mark.dataset.turn === undefined) return mark.getBoundingClientRect();
  const p = mark.closest("p");
  const walk = document.createTreeWalker(p ?? mark, NodeFilter.SHOW_TEXT);
  walk.currentNode = mark;
  const next = walk.nextNode();
  if (!next?.textContent) return mark.getBoundingClientRect();
  const range = document.createRange();
  range.setStart(next, 0);
  range.setEnd(next, 1);
  return range.getClientRects()[0] ?? mark.getBoundingClientRect();
}

/** The rows of the outermost table something stands in. */
export function topmost(element: Element, root: HTMLElement) {
  let found = element;
  for (
    let at: Element | null = element;
    at && at !== root;
    at = at.parentElement
  )
    if (at.classList.contains("word-rows")) found = at;
  return found;
}

/** A text that's meant as a whole, while something is asked of it or done to it: that of a box on a
 * slide that's chosen itself, with nothing selected in it. */
let meant: HTMLElement | null = null;
export function meaning<T>(text: HTMLElement, work: () => T): T {
  meant = text;
  try {
    return work();
  } finally {
    meant = null;
  }
}
export const isMeant = (root: Node) => !!meant && root.contains(meant);

/** What's selected, if that's in something. Once what a caret stood beside has gone, Safari has it
 * at the top of the whole page: it's at the end of where it was then. */
export function rangeIn(root: Node): Range | null {
  if (meant && isMeant(root)) {
    const all = document.createRange();
    all.selectNodeContents(meant);
    return all;
  }
  const selection = getSelection();
  const at = selection?.focusNode;
  if (!at || !selection.rangeCount || !root.contains(at)) return null;
  const range = selection.getRangeAt(0).cloneRange();
  if (range.startContainer === document) {
    range.selectNodeContents(at);
    range.collapse(false);
  }
  return range;
}

/** Remembers what's selected by a mark at either end, to select it again once its words are
 * somewhere else. */
export function selected(root: Node) {
  const selection = getSelection()!;
  const range = rangeIn(root);
  if (!range) return null;
  const mark = (start: boolean) => {
    const at = range.cloneRange();
    at.collapse(start);
    const node = document.createElement("i");
    node.dataset.caret = "";
    at.insertNode(node);
    return node;
  };
  const end = mark(false);
  const start = range.collapsed ? end : mark(true);
  return () => {
    if (!start.parentNode || !end.parentNode) return;
    const place = (node: Node) => {
      const parent = node.parentNode!;
      return [
        parent,
        [...parent.childNodes].indexOf(node as ChildNode),
      ] as const;
    };
    const from = place(start);
    selection.setBaseAndExtent(...from, ...place(end));
    for (const node of new Set([start, end])) {
      const parent = node.parentNode;
      node.remove();
      parent?.normalize();
    }
  };
}

/** Takes from a paragraph what stands right of a place, as one that goes on from it. Nothing if
 * that would be all of it. */
export function parted(p: HTMLElement, right: number): HTMLElement | null {
  const walk = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  const beyond = (node: Node, from: number, to: number) => {
    range.setStart(node, from);
    range.setEnd(node, to);
    const rects = range.getClientRects();
    return !!rects.length && rects[rects.length - 1]!.left > right;
  };
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    const { length } = node as Text;
    if (!length || !beyond(node, 0, length)) continue;
    // The first letter that's there.
    let low = 0;
    let high = length - 1;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (beyond(node, middle, middle + 1)) high = middle;
      else low = middle + 1;
    }
    range.setStart(p, 0);
    range.setEnd(node, low);
    if (!range.toString()) return null;
    range.setStart(node, low);
    range.setEnd(p, p.childNodes.length);
    const rest = p.cloneNode(false) as HTMLElement;
    rest.append(range.extractContents());
    return rest;
  }
  return null;
}

/** Puts what goes on from something back where it was. */
export function joined(one: Element, rest: Element) {
  const last = one.lastChild;
  const first = rest.firstChild;
  one.append(...rest.childNodes);
  if (!last || !first) return;
  if (last instanceof Text && first instanceof Text) {
    last.appendData(first.data);
    first.remove();
  } else if (last instanceof Element && first instanceof Element) {
    if (!last.cloneNode(false).isEqualNode(first.cloneNode(false))) return;
    joined(last, first);
    first.remove();
  }
}
