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
  stroke,
} from "./format";
import { endPage, putLine } from "./breaks";
import { cellsIn, change, newTable } from "./grid";
import { rangeIn } from "./lines";
import { setLink, unlink } from "./links";
import { blocksIn, wholeOf, type Looks } from "./looks";
import { isLocked, mark, markOf } from "./paragraphs";
import type { Pages } from "./pages";
import type { Size } from "./photos";
import { changePicture, fitted, pictureIn, putPicture } from "./pictures";
import {
  besides,
  cut,
  goTo,
  isFree,
  isTable,
  paragraphAt,
  pickedIn,
} from "./shape";
import type { Acts, Now } from "./WordTools";

/** What the tools over a document know of what's selected in it, and how they get at it: also when
 * a menu or a phone's panel has the focus, and the caret is still meant to be in the text. */

type Spot = [Node, number, Node, number];
/** What a phone's panel has: how it all looks, or what there is to put in. */
export type Panel = "format" | "insert";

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

  const look = useCallback(() => {
    const made = pages.current;
    const text = here();
    if (!text) return;
    // A picture that's selected by itself has a ring: the browser shows only words that are.
    const one = pickedIn(text);
    if (picked.current !== one) delete picked.current?.dataset.picked;
    if (one) one.dataset.picked = "";
    picked.current = one;
    const shown = shownIn(text, made!.looks);
    const picture = one && pictureIn(text, made!.looks);
    const next = shown && { ...shown, cells: cellsIn(text), picture };
    setNow((old) =>
      JSON.stringify(old) === JSON.stringify(next) ? old : next,
    );
  }, [here, pages]);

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
      // With nothing selected it's for what's typed next, which the browser sees to.
      mark: (name) =>
        act(name, (text, looks) =>
          rangeIn(text)!.collapsed ? mark(name) : stroke(text, looks, name),
        ),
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
      cells: (what) => act("table", (text, looks) => change(text, looks, what)),
      table: (size) =>
        act("table", (text, looks) => {
          const p = placeFor(text);
          if (p) newTable(p, size, pages.current!.roomAt(p), looks);
        }),
      page: () => act("page", endPage),
      rule: () => act("rule", putLine),
      link: (address, words) =>
        act("link", (text, looks) => setLink(text, looks, address, words)),
      unlink: () => act("link", unlink),
      picture: (name, size) =>
        act("picture", (text, looks) => {
          const p = paragraphAt(text);
          if (!p) return;
          const room = pages.current!.roomFor(p);
          putPicture(text, looks, name, fitted(size, room));
        }),
      pictured: (more) =>
        act("picture", (text, looks) => changePicture(text, looks, more)),
      takeOut: () => act("picture", cut),
    };
  }, [back, pages, whole]);

  /** How much room there is for the picture that's selected. */
  const room = useCallback((): Size => {
    const p = picked.current?.closest("p");
    const made = pages.current;
    return p && made ? made.roomFor(wholeOf(p)[0]!) : [468, 624];
  }, [pages]);

  /** What a key does, if it's one of theirs: those of Word and of Google Docs. */
  const keyed = (event: KeyboardEvent): (() => void) | null => {
    const what = markOf(event);
    if (what) return () => acts.mark(what);
    if (!(event.metaKey || event.ctrlKey)) return null;
    if (event.key === "Enter" && !event.altKey && !event.shiftKey)
      return acts.page;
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

  /** Opens one of the phone's panels in place of the keyboard, or has that back. The caret stays in
   * the text either way, and can be put somewhere else. */
  const toggle = (which: Panel | null = null) => {
    const made = pages.current;
    if (!made) return;
    const next = which === panel ? null : which;
    // A keyboard comes and goes with the focus: not from one panel to the other.
    if (!next !== !panel) {
      for (const text of made.texts) text.inputMode = next ? "none" : "";
      const text = back() ?? begin(made, frame.current!);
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

  return { now, acts, look, back, keyed, room, panel: shown, toggle };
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
