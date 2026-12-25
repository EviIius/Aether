import type { Dress, Inked, Look, WordRun } from "@/lib/files";
import { isKept, piecesOf, PLAIN } from "./paragraphs";
import type { Block } from "./word";

/** How the words of a text look while they're typed into. A document has its own way of saying
 * that (looks.ts), and so has a deck (slide-looks.ts). What the tools do, and Enter, Backspace and
 * Tab, is the same for both and asks no more of either than what's here. */

/** What stands in front of the items of a list. */
export type Kind = "bullet" | "number";
/** One item's list, and the style it has. */
export type Sample = { list: string; style?: string };
export type Shape = Block & { end?: Look };

export interface Dressing {
  /** What a paragraph looks like as it now stands. */
  of(p: HTMLElement): Shape;
  /** Its words with all of their look: what's as bold as their paragraph says nothing of that. */
  words(p: HTMLElement): WordRun[];
  /** Draws it anew, with these words. */
  draw(p: HTMLElement, runs: WordRun[]): void;
  /** Says something more of its look, and draws it so. */
  say(p: HTMLElement, more: Dress, words?: WordRun[]): void;
  /** A new one beside another: like one there was, or with a look that's said. */
  make(
    beside: HTMLElement,
    where: "before" | "after",
    runs: WordRun[],
    what: { like?: string; look?: Dress },
  ): HTMLElement;
  /** The style of what's written after it, if that's another than its own. */
  next(p: HTMLElement): string | undefined;
  /** How far in it begins when it says nothing of that. */
  indents(p: HTMLElement): { left: number; first: number };

  /** What it has in front of it, if it's in a list; a list to begin one with, and putting it in
   * there; and what's said of one that ends a list. */
  kindOf(shape: Pick<Shape, "list" | "level">): Kind | "";
  begin(kind: Kind): Sample;
  list(p: HTMLElement, sample: Sample): void;
  unlisted(p: HTMLElement): Dress;
  /** Whether Tab has it go in by a level; and having it go in or out, if it can. */
  leveled(p: HTMLElement): boolean;
  deeper(p: HTMLElement, step: 1 | -1): boolean;

  styleOf(p: HTMLElement): string | undefined;
  restyle(p: HTMLElement, style: string): void;
  heading(level: number): string | undefined;
  /** Letters as they look in a link that's made of them. */
  linked(run: WordRun): WordRun;

  /** How letters look where something was typed last, in each paragraph. */
  readonly near: WeakMap<HTMLElement, WordRun>;
  /** A look that was set with nothing selected: what's typed there next will have it. */
  typing?: { p: HTMLElement; at: number; run: WordRun };
  /** Letters that a browser has put somewhere without saying what they look like; having them look
   * like those beside them; and whether the lines are as the letters in them ask for. */
  strays(p: HTMLElement): Node[];
  adopt(p: HTMLElement, strays: Node[]): void;
  fits(p: HTMLElement): boolean;
}

/** Which letter of the opened file some look like, and what's been set of them since. */
export type Named = Pick<WordRun, "as" | "set">;
export const nameOf = ({ dataset }: HTMLElement): Named => ({
  as: dataset.run,
  ...(dataset.set && { set: JSON.parse(dataset.set) }),
});

const INKS = ["size", "font", "color", "hl"] as const;

/** Letters with something set of them, in place of what they said of it. */
export function dyed(run: WordRun, change: Inked): WordRun {
  const now: WordRun = { ...run };
  const set: Inked = {};
  // Always in the same order: what's the same is told alike.
  for (const key of INKS) {
    const value = change[key] === undefined ? run.set?.[key] : change[key];
    if (value === undefined) continue;
    Object.assign(set, { [key]: value });
    if (value === null) delete now[key];
    else Object.assign(now, { [key]: value });
  }
  return { ...now, set };
}

/** Whether a browser gave letters a look of its own, in a box within one that says another. Beside
 * a tab they'd have to stay on one line. */
function isForeign(around: HTMLElement, named: Element) {
  for (let at = around; at !== named; at = at.parentElement!) {
    const { color, fontSize, fontFamily, whiteSpace } = at.style;
    if (color || fontSize || fontFamily || whiteSpace) return true;
  }
  return false;
}

/** Puts right what a browser makes of the letters that are typed. */
export abstract class Typed {
  readonly near = new WeakMap<HTMLElement, WordRun>();
  typing?: { p: HTMLElement; at: number; run: WordRun };

  abstract of(p: HTMLElement): Shape;
  /** The pieces a paragraph is in on the page. */
  protected abstract piecesOf(p: HTMLElement): HTMLElement[];
  /** How letters look that say so, in a paragraph. */
  protected abstract inked(p: HTMLElement, name: Named): WordRun;
  /** How large the letters of a paragraph are when they say nothing: as it says itself, and as
   * it's drawn. */
  protected abstract sizes(p: HTMLElement): { own: number; drawn: number };
  /** Whether a paragraph is drawn as it says itself, so that letters needn't. */
  protected abstract isPlain(p: HTMLElement): boolean;
  /** Whether letters in a box are drawn as that asks for. */
  protected isRight(
    _p: HTMLElement,
    _named: HTMLElement,
    _text: string,
    _around: Element,
  ) {
    return true;
  }

  strays(p: HTMLElement): Node[] {
    // Its lines may be drawn like its words, and not as it says itself; and some of what it says is
    // only seen of letters that are drawn so.
    const plain = this.isPlain(p);
    return this.piecesOf(p)
      .flatMap((piece) => [...piecesOf(piece)])
      .filter(({ node, text }) => {
        const around = node.parentElement!;
        if (text === "\n" || isKept(node)) return false;
        const named = around.closest<HTMLElement>("[data-run]");
        if (!named) return around.tagName !== "P" || !plain;
        return (
          isForeign(around, named) ||
          this.isTorn(p, named) ||
          !this.isRight(p, named, text, around)
        );
      })
      .map(({ node }) => node);
  }

  /** Whether some of a box's look has been taken off it: what was typed over a selection can be put
   * at the start of what's after that, and a browser parts that then. */
  private isTorn(p: HTMLElement, box: HTMLElement) {
    const { color, size, font } = this.inked(p, nameOf(box));
    const { style } = box;
    return (
      (!!color && !style.color) ||
      (!!size && !style.fontSize) ||
      (!!font && !style.fontFamily)
    );
  }

  /** Has such letters look like those they took the place of, or like some beside them. */
  adopt(p: HTMLElement, strays: Node[]) {
    const { look } = this.of(p);
    const { own, drawn } = this.sizes(p);
    const whole = getComputedStyle(p);
    const beside = [...p.querySelectorAll<HTMLElement>("[data-run]")]
      .filter((one) => !one.closest("a"))
      .map(nameOf);
    const near = this.near.get(p);
    const names = [...(near ? [near] : []), ...beside, { as: PLAIN }];
    for (const node of strays) {
      const around = node.parentElement!;
      const css = getComputedStyle(around);
      const size =
        (parseFloat(css.fontSize) / parseFloat(whole.fontSize)) * drawn;
      const like = names.find((name) => {
        const run = this.inked(p, name);
        return (
          Math.abs((run.size ?? own) - size) < 0.2 &&
          rgb(run.color ?? look.color ?? whole.color) === css.color
        );
      });
      const box = document.createElement("span");
      const { as = PLAIN, set } = like ?? names[0]!;
      box.dataset.run = as;
      if (set) box.dataset.set = JSON.stringify(set);
      (node as ChildNode).replaceWith(box);
      box.append(node);
    }
  }
}

/** A colour as a browser tells it. */
function rgb(colour: string) {
  const parts = /^#(..)(..)(..)$/.exec(colour)?.slice(1);
  return parts
    ? `rgb(${parts.map((part) => parseInt(part, 16)).join(", ")})`
    : colour;
}
