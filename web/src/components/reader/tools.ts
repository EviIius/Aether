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
import {
  dress,
  enlist,
  indent,
  ink,
  plain,
  restyle,
  shownIn,
  sizeAfter,
} from "./format";
import { rangeIn } from "./lines";
import { blocksIn, type Looks } from "./looks";
import { mark, markOf } from "./paragraphs";
import type { Pages } from "./pages";
import { goTo, isFree, pickedIn } from "./shape";
import { MARKS, type Acts, type Mark, type Now } from "./WordTools";

/** What the tools over a document know of what's selected in it, and how they get at it: also when
 * a menu or a phone's panel has the focus, and the caret is still meant to be in the text. */

type Spot = [Node, number, Node, number];

export function useTools({
  pages,
  frame,
  whole,
  typed,
  follow,
  phone,
  editable,
}: {
  pages: RefObject<Pages | null>;
  frame: RefObject<HTMLElement | null>;
  whole: (type: string, work: () => void) => void;
  /** The text has changed. */
  typed: () => void;
  /** Keeps the caret in view. */
  follow: (frame: HTMLElement) => void;
  phone: boolean;
  editable: boolean;
}) {
  const [now, setNow] = useState<Now | null>(null);
  const [panel, setPanel] = useState(false);
  /** What was selected last. */
  const last = useRef<Spot | null>(null);
  const picked = useRef<HTMLElement | null>(null);
  const live = useRef({ typed });
  useLayoutEffect(() => {
    live.current = { typed };
  });

  const look = useCallback(() => {
    const made = pages.current;
    const text = made?.texts.find((one) => rangeIn(one));
    if (!text) return;
    const range = rangeIn(text)!;
    last.current = [
      ...([range.startContainer, range.startOffset] as const),
      ...([range.endContainer, range.endOffset] as const),
    ];
    // A picture that's selected by itself has a ring: the browser shows only words that are.
    const one = pickedIn(text);
    if (picked.current !== one) delete picked.current?.dataset.picked;
    if (one) one.dataset.picked = "";
    picked.current = one;
    const shown = shownIn(text, made!.looks);
    const marks = (Object.keys(MARKS) as Mark[]).filter((name) =>
      document.queryCommandState(name),
    );
    const next = shown && { ...shown, marks };
    setNow((old) =>
      JSON.stringify(old) === JSON.stringify(next) ? old : next,
    );
  }, [pages]);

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
    const texts = pages.current?.texts ?? [];
    const here = texts.find((one) => rangeIn(one));
    if (here) return here;
    const [from, start, to, end] = last.current ?? [];
    const text = texts.find((one) => from && one.contains(from));
    if (!text || !to || !text.contains(to)) return null;
    getSelection()!.setBaseAndExtent(from!, start!, to, end!);
    return text;
  }, [pages]);

  const acts = useMemo((): Acts => {
    const act = (
      type: string,
      work: (text: HTMLElement, looks: Looks) => void,
    ) => {
      const text = back();
      if (!text) return;
      whole(type, () => work(text, pages.current!.looks));
      live.current.typed();
    };
    return {
      mark: (name) => act(name, () => mark(name)),
      ink: (change) => act("ink", (text, looks) => ink(text, looks, change)),
      plain: () => act("ink", plain),
      style: (id) => act("style", (text, looks) => restyle(text, looks, id)),
      list: (kind) => act("list", (text, looks) => enlist(text, looks, kind)),
      align: (align) =>
        act("align", (text, looks) => dress(text, looks, { align })),
      indent: (step) =>
        act("indent", (text, looks) => indent(text, looks, step)),
      line: (line) =>
        act("line", (text, looks) => dress(text, looks, { line })),
    };
  }, [back, pages, whole]);

  /** What a key does, if it's one of theirs: those of Word and of Google Docs. */
  const keyed = (event: KeyboardEvent): (() => void) | null => {
    const what = markOf(event);
    if (what) return () => acts.mark(what);
    if (!(event.metaKey || event.ctrlKey)) return null;
    const { looks } = pages.current ?? {};
    const digit = Number(/^Digit(\d)$/.exec(event.code)?.[1] ?? NaN);
    if (event.altKey && !event.shiftKey) {
      if (!(digit >= 0 && digit <= 6)) return null;
      const id = digit ? looks?.heading(digit) : looks?.style()?.id;
      return id === undefined ? null : () => acts.style(id);
    }
    if (event.altKey) return null;
    if (event.shiftKey) {
      if (digit === 7) return () => acts.list("number");
      if (digit === 8) return () => acts.list("bullet");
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

  /** Opens the phone's panel in place of the keyboard, or has that back. The caret stays in the
   * text either way, and can be put somewhere else. */
  const toggle = () => {
    const made = pages.current;
    if (!made) return;
    for (const text of made.texts) text.inputMode = panel ? "" : "none";
    const text = back() ?? begin(made, frame.current!);
    if (text) {
      // A keyboard comes and goes with the focus.
      text.blur();
      text.focus({ preventScroll: true });
      back();
      look();
    }
    setPanel(!panel);
  };
  // It's only there for a phone, and for this document.
  const shown = panel && phone && editable;
  useEffect(() => {
    if (shown && frame.current) return follow(frame.current);
    for (const text of pages.current?.texts ?? []) text.inputMode = "";
  }, [shown, pages, frame, follow]);

  return { now, acts, look, keyed, panel: shown, toggle };
}

/** Puts the caret in the first paragraph that's in view, when it's nowhere yet. */
function begin(made: Pages, frame: HTMLElement) {
  const { top } = frame.getBoundingClientRect();
  for (const text of made.texts)
    for (const p of blocksIn(text)) {
      if (!isFree(p) || p.getBoundingClientRect().top < top) continue;
      goTo({ p, at: 0 });
      return text;
    }
  return null;
}
