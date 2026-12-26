import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type RefObject,
} from "react";
import type { Dressing } from "./dressing";
import {
  dress,
  enlist,
  indent,
  ink,
  plain,
  shared,
  shownIn,
  sizeAfter,
  stroke,
} from "./format";
import { meaning, rangeIn } from "./lines";
import { setLink, unlink } from "./links";
import { blocksIn } from "./looks";
import { mark, markOf } from "./paragraphs";
import { goTo, isFree, pickedIn } from "./shape";
import type { Acts, Now } from "./Tools";

/** What the tools over a text know of what's selected in it, and how they get at it: also when a
 * menu or a phone's panel has the focus, and the caret is still meant to be in the text. A
 * document has more of them than a deck (word-acts.ts). */

type Spot = [Node, number, Node, number];
/** What a phone's panel has: how it all looks, or what there is to put in. */
export type Panel = "format" | "insert";

/** What can be typed into (the pages of a document, or the boxes on slides), and how it looks. */
export type Typing<L extends Dressing = Dressing> = {
  texts: HTMLElement[];
  looks: L;
};
/** Does something to the text the caret is in, as one step. */
export type Act<L extends Dressing> = (
  type: string,
  work: (text: HTMLElement, looks: L) => void,
) => void;
/** What only one kind of file has: more to do, and to know of what's selected. */
export type Extras<T extends Typing, More> = {
  acts: (act: Act<T["looks"]>, pages: RefObject<T | null>) => More;
  seen: (
    text: HTMLElement,
    looks: T["looks"],
    picked: HTMLElement | null,
  ) => Partial<Now>;
};

export function useTools<T extends Typing, More = unknown>({
  pages,
  frame,
  whole,
  typed,
  follow,
  phone,
  editable,
  meant,
  extras,
}: {
  pages: RefObject<T | null>;
  frame: RefObject<HTMLElement | null>;
  whole: (type: string, work: () => void) => void;
  /** The text has changed, or all of some have. */
  typed: (texts?: HTMLElement[]) => void;
  /** Keeps the caret in view. */
  follow: (frame: HTMLElement) => void;
  phone: boolean;
  editable: boolean;
  /** The texts of something that's chosen as a whole: what the tools do is done to all of them.
   * Always the same function. */
  meant?: () => HTMLElement[] | undefined;
  /** Always the same. */
  extras?: Extras<T, More>;
}) {
  const [now, setNow] = useState<Now | null>(null);
  const [panel, setPanel] = useState<Panel | null>(null);
  /** What was selected last. */
  const last = useRef<Spot | null>(null);
  const picked = useRef<HTMLElement | null>(null);
  const live = useRef({ typed });
  useLayoutEffect(() => {
    live.current = { typed };
  });

  /** The text the caret is in, which is kept in mind. */
  const here = useCallback(() => {
    const text = pages.current?.texts.find((one) => rangeIn(one));
    if (!text) return null;
    const range = rangeIn(text)!;
    last.current = [
      ...([range.startContainer, range.startOffset] as const),
      ...([range.endContainer, range.endOffset] as const),
    ];
    return text;
  }, [pages]);

  const show = useCallback(
    (next: Now | null) =>
      setNow((old) =>
        JSON.stringify(old) === JSON.stringify(next) ? old : next,
      ),
    [],
  );
  const look = useCallback(() => {
    const made = pages.current;
    const texts = meant?.();
    if (texts && made) {
      const all = texts.map((one) =>
        meaning(one, () => shownIn(one, made.looks)),
      );
      return show(all.length ? shared(all.filter((one) => !!one)) : null);
    }
    const text = here();
    if (!text) return;
    // A picture that's selected by itself has a ring: the browser shows only words that are.
    const one = pickedIn(text);
    if (picked.current !== one) delete picked.current?.dataset.picked;
    if (one) one.dataset.picked = "";
    picked.current = one;
    const { looks } = made!;
    const shown = shownIn(text, looks);
    show(shown && { ...shown, ...extras?.seen(text, looks, one) });
  }, [extras, here, meant, pages, show]);

  // Wherever the caret goes, the tools show how it looks there.
  useEffect(() => {
    if (!editable) return;
    let coming = 0;
    const moved = () => {
      cancelAnimationFrame(coming);
      coming = requestAnimationFrame(look);
    };
    document.addEventListener("selectionchange", moved);
    return () => {
      cancelAnimationFrame(coming);
      document.removeEventListener("selectionchange", moved);
    };
  }, [editable, look]);

  /** The text the caret is in, or was in before a menu was opened. */
  const back = useCallback((): HTMLElement | null => {
    const now = here();
    if (now) return now;
    const texts = pages.current?.texts ?? [];
    const [from, start, to, end] = last.current ?? [];
    const text = texts.find((one) => from && one.contains(from));
    if (!text || !to || !text.contains(to)) return null;
    if (!text.contains(document.activeElement))
      text.focus({ preventScroll: true });
    getSelection()!.setBaseAndExtent(from!, start!, to, end!);
    return text;
  }, [here, pages]);

  const acts = useMemo((): Acts & More => {
    const act: Act<T["looks"]> = (type, work) => {
      const texts = meant?.();
      if (texts) {
        const { looks } = pages.current!;
        whole(type, () => {
          for (const one of texts) meaning(one, () => work(one, looks));
        });
        return live.current.typed(texts);
      }
      const text = back();
      if (!text) return;
      whole(type, () => work(text, pages.current!.looks));
      live.current.typed();
    };
    const usual: Acts = {
      // With nothing selected it's for what's typed next, which the browser sees to.
      mark: (name) =>
        act(name, (text, looks) =>
          rangeIn(text)!.collapsed ? mark(name) : stroke(text, looks, name),
        ),
      ink: (change) => act("ink", (text, looks) => ink(text, looks, change)),
      plain: () => act("ink", plain),
      list: (kind) => act("list", (text, looks) => enlist(text, looks, kind)),
      align: (align) =>
        act("align", (text, looks) => dress(text, looks, { align })),
      indent: (step) =>
        act("indent", (text, looks) => indent(text, looks, step)),
      line: (line) =>
        act("line", (text, looks) => dress(text, looks, { line })),
      link: (address, words) =>
        act("link", (text, looks) => setLink(text, looks, address, words)),
      unlink: () => act("link", unlink),
    };
    return { ...usual, ...extras?.acts(act, pages) } as Acts & More;
  }, [back, extras, meant, pages, whole]);

  /** What a key does, if it's one of theirs: those of Word and of Google Docs. */
  const keyed = (event: KeyboardEvent): (() => void) | null => {
    const what = markOf(event);
    if (what) return () => acts.mark(what);
    if (!(event.metaKey || event.ctrlKey) || event.altKey) return null;
    if (event.shiftKey) {
      if (event.code === "Digit7") return () => acts.list("number");
      if (event.code === "Digit8") return () => acts.list("bullet");
      const side = { l: "left", e: "center", r: "right", j: "justify" }[
        event.key.toLowerCase()
      ];
      if (side) return () => acts.align(side);
      const step = { Period: 1, Comma: -1 }[event.code] as 1 | -1 | undefined;
      const size = now?.size;
      if (!step || !size) return null;
      return () => acts.ink({ size: sizeAfter(size, step) });
    }
    if (event.key === "]") return () => acts.indent(1);
    if (event.key === "[") return () => acts.indent(-1);
    return event.key === "\\" ? acts.plain : null;
  };

  /** Opens one of the phone's panels in place of the keyboard, or has that back. The caret stays in
   * the text either way, and can be put somewhere else. */
  const toggle = (which: Panel | null = null) => {
    const made = pages.current;
    if (!made) return;
    const next = which === panel ? null : which;
    // A keyboard comes and goes with the focus: not from one panel to the other. Something that's
    // chosen as a whole stays so.
    if (!next !== !panel && !meant?.()) {
      for (const text of made.texts) text.inputMode = next ? "none" : "";
      // On a slide, something can be put in without there being a caret, nor is there one after.
      const asks = !!next && (!meant || next !== "insert");
      const text = back() ?? (asks ? begin(made, frame.current!) : null);
      if (text) {
        look();
        text.blur();
        text.focus({ preventScroll: true });
        back();
        look();
      }
    }
    setPanel(next);
  };
  // It's only there for a phone, and for this document.
  const shown = phone && editable ? panel : null;
  useEffect(() => {
    if (shown && frame.current) return follow(frame.current);
    for (const text of pages.current?.texts ?? []) text.inputMode = "";
  }, [shown, pages, frame, follow]);

  return { now, acts, look, back, keyed, picked, panel: shown, toggle };
}

/** Puts the caret in the first paragraph that's in view, when it's nowhere yet. */
function begin(made: Typing, frame: HTMLElement) {
  const { top } = frame.getBoundingClientRect();
  for (const text of made.texts)
    for (const p of blocksIn(text)) {
      if (!isFree(p) || p.getBoundingClientRect().top < top) continue;
      goTo({ p, at: 0 });
      return text;
    }
  return null;
}
