import { fence, gapsIn, type Block } from "./beside";
import { selected } from "./lines";

/** The text of a document in pieces, each from what begins on a page to what begins on the next.
 * A piece is a box of its own, as high as it is down to the one after it: what parts its words (the
 * end of a page, something that floats) is in the way of these alone, and what's typed in it moves
 * nothing in the others. In one piece Safari looks at every float of the document for each line,
 * which takes seconds in a long one. */

type Run = {
  box: HTMLElement;
  /** How high it is; the last has no end. */
  high: number | null;
  /** The stretches its words can't use, from its top, and the floats made of them. */
  blocks: Block[];
  floats: string;
};

const run = (box: HTMLElement): Run => ({
  box,
  high: null,
  blocks: [],
  floats: "",
});

const px = (value: number) => `${+value.toFixed(2)}px`;
const near = (a: number | null, b: number | null) =>
  a === b || (a !== null && b !== null && Math.abs(a - b) < 0.75);

const isRun = (node: Node) =>
  node instanceof HTMLElement && node.classList.contains("word-run");
const isGaps = (node: Element | null) =>
  !!node?.classList.contains("word-gaps");

function boxed(): HTMLElement {
  const box = document.createElement("div");
  box.className = "word-run";
  return box;
}

export class Runs {
  private list: Run[] = [];
  private lead = 0;

  constructor(readonly text: HTMLElement) {}

  /** The first ones, all in one piece. */
  add(elements: HTMLElement[]) {
    if (!this.list.length) {
      this.list.push(run(boxed()));
      this.text.append(this.list[0]!.box);
    }
    this.list.at(-1)!.box.append(...elements);
  }

  /** The paragraphs, tables and columns, as they follow each other. */
  elements(): HTMLElement[] {
    return this.list.flatMap(({ box }) =>
      ([...box.children] as HTMLElement[]).filter((one) => !isGaps(one)),
    );
  }

  /** Whether something is one of those, and not in one. */
  holds = (element: Element) =>
    !!element.parentElement && isRun(element.parentElement);

  after(element: Element): HTMLElement | null {
    const next = element.nextElementSibling;
    if (next) return next as HTMLElement;
    const box = element.parentElement?.nextElementSibling;
    const first = box?.firstElementChild ?? null;
    return (isGaps(first) ? first!.nextElementSibling : first) as HTMLElement;
  }

  before(element: Element): HTMLElement | null {
    const last = element.previousElementSibling;
    if (last && !isGaps(last)) return last as HTMLElement;
    const box = element.parentElement?.previousElementSibling;
    const own = box?.lastElementChild ?? null;
    return isGaps(own) ? null : (own as HTMLElement | null);
  }

  /** Which piece something is in. */
  of(element: Element) {
    const box = element.closest(".word-run");
    return this.list.findIndex((run) => run.box === box);
  }

  /** The stretches without any words, where they are now. */
  bare(y: (top: number) => number) {
    return this.list.flatMap(({ box }) => {
      const gaps = box.firstElementChild;
      const floats = isGaps(gaps) ? [...gaps!.children] : [];
      return (floats as HTMLElement[])
        .filter((one) => one.style.width === "100%")
        .map((one) => one.getBoundingClientRect())
        .map(({ top, bottom }) => ({ top: y(top), end: y(bottom) }));
    });
  }

  /** Typing may take pieces away, or leave something in none of them. */
  gather() {
    const known = new Map(this.list.map((run) => [run.box, run]));
    let last: HTMLElement | null = null;
    for (const node of [...this.text.children] as HTMLElement[]) {
      if (isRun(node)) {
        if ([...node.children].some((one) => !isGaps(one))) last = node;
        else node.remove();
        continue;
      }
      if (!last) {
        last = boxed();
        node.before(last);
      }
      last.append(node);
    }
    // What parted words that went to another piece parts nothing there.
    for (const gaps of this.text.querySelectorAll(".word-gaps"))
      if (!gaps.matches(":is(.word-run, .word-columns) > :first-child"))
        gaps.remove();
    this.list = ([...this.text.children] as HTMLElement[]).map(
      (box) => known.get(box) ?? run(box),
    );
  }

  /** Has a piece begin with each of some elements, and moves as few as that takes. */
  arrange(starts: Set<HTMLElement>) {
    const old = new Map(this.list.map((run) => [run.box, run]));
    const list: Run[] = [];
    let last: Element | null = null;
    const held: { caret?: (() => void) | null } = {};
    const moving = () => {
      if (held.caret === undefined) held.caret = selected(this.text);
    };
    for (const element of this.elements()) {
      if (!list.length || starts.has(element)) {
        const box = element.parentElement!;
        const one = old.get(box) ?? run(boxed());
        old.delete(box);
        const before: Element | null = list.at(-1)?.box ?? null;
        const there = before
          ? before.nextElementSibling
          : this.text.firstElementChild;
        if (there !== one.box) {
          moving();
          if (before) before.after(one.box);
          else this.text.prepend(one.box);
        }
        list.push(one);
        const first = one.box.firstElementChild;
        last = isGaps(first) ? first : null;
      }
      const { box } = list.at(-1)!;
      if (
        element.parentElement !== box ||
        element.previousElementSibling !== last
      ) {
        moving();
        if (last) last.after(element);
        else box.prepend(element);
      }
      last = element;
    }
    for (const { box } of old.values()) box.remove();
    this.list = list;
    held.caret?.();
  }

  /** Puts each piece where it begins, and keeps its words off some stretches. Says whether that
   * was anything new. */
  lay(
    tops: number[],
    blocks: Block[],
    beyond: { left: number; right: number },
  ) {
    let fresh = false;
    if (!near(this.lead, tops[0]!)) fresh = true;
    this.lead = tops[0]!;
    this.list.forEach((run, at) => {
      const [top, next] = [tops[at]!, tops[at + 1]];
      const { style } = run.box;
      const above = at ? "" : px(top);
      if (style.marginTop !== above) style.marginTop = above;
      const high = next === undefined ? null : Math.max(0, next - top);
      const height = high === null ? "" : px(high);
      if (style.height !== height) style.height = height;
      if (!near(high, run.high)) fresh = true;
      run.high = high;
      const own = blocks
        .filter((one) => one.end > top + 0.5 && one.top < (next ?? 1e9) - 0.5)
        .map((one) => ({ ...one, top: one.top - top, end: one.end - top }));
      // They may have gone with the words around them, and others come back with an undo.
      const first = run.box.firstElementChild;
      const gaps = isGaps(first) ? first : null;
      if (same(own, run.blocks) && (gaps?.innerHTML ?? "") === run.floats)
        return;
      fresh = true;
      run.blocks = own;
      if (own.length) fence(gapsIn(run.box), own, beyond);
      else gaps?.remove();
      run.floats = own.length ? gapsIn(run.box).innerHTML : "";
    });
    return fresh;
  }

  /** Without pages nothing parts them. */
  flat() {
    this.lead = 0;
    for (const run of this.list) {
      if (isGaps(run.box.firstElementChild))
        run.box.firstElementChild!.remove();
      run.box.removeAttribute("style");
      Object.assign(run, { high: null, blocks: [], floats: "" });
    }
  }
}

const same = (some: Block[], others: Block[]) =>
  some.length === others.length &&
  some.every((one, at) => {
    const other = others[at]!;
    return (
      one.side === other.side &&
      near(one.top, other.top) &&
      near(one.end, other.end) &&
      near(one.wide, other.wide)
    );
  });
