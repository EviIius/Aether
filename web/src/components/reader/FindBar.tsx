import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import { flushSync } from "react-dom";
import { ChevronDown, ChevronUp, Search, X } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { boxes, find, paint, unpaint, type Finder, type Found } from "./find";

/** So long after the last letter it looks: a long file takes a moment. */
const PAUSE = 80;
/** What was looked for last, for the next time. */
let last = "";

const FIELDS = "input, textarea, select, [contenteditable=true]";

export type Finding = {
  /** The row to find with, while it's open: it takes the place of the tools. */
  bar: ReactNode;
  open: () => void;
  /** Looks again, after the file has changed or is drawn anew. */
  again: () => void;
  /** What was found, from a file that takes its time to look. */
  tell: (found: Found) => void;
};

/** Finds words in an open file: ⌘F or the glass under it opens a row at its top, Enter goes on
 * to the next place, Shift and Enter back, Escape ends it. */
export function useFind(file: Finder): Finding {
  const [open, setOpen] = useState(false);
  const [words, setWords] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const pause = useRef(0);
  const now = useRef({ file, open, words, found });
  useLayoutEffect(() => {
    now.current = { file, open, words, found };
  });

  const look = useCallback((wanted: string, again = false) => {
    clearTimeout(pause.current);
    const { file } = now.current;
    if (!wanted.trim()) {
      file.leave(false);
      setFound(null);
      return;
    }
    const result = file.look(wanted, again);
    if (!result) return;
    setFound(result);
    if (result.all && !again) file.show(result.at, 0);
  }, []);
  const again = useCallback(() => {
    if (!now.current.open) return;
    clearTimeout(pause.current);
    pause.current = window.setTimeout(
      () => look(now.current.words, true),
      PAUSE,
    );
  }, [look]);

  const start = useCallback(() => {
    // What's selected in the file is what's looked for.
    const own = getSelection();
    const inside = own?.anchorNode?.parentElement?.closest(".reader");
    const said = inside ? own!.toString().trim() : "";
    const some = said && said.length < 80 && !/\n/.test(said) ? said : "";
    const wanted = some || (now.current.open ? now.current.words : last);
    // At once, within the tap: only then a phone shows its keyboard.
    flushSync(() => {
      setOpen(true);
      setWords(wanted);
    });
    field.current?.focus({ preventScroll: true });
    field.current?.select();
    if (wanted) look(wanted);
  }, [look]);

  const close = useCallback(() => {
    clearTimeout(pause.current);
    setOpen(false);
    setFound(null);
    now.current.file.leave(true);
  }, []);
  // The file is closed, or drawn anew after a save.
  useEffect(
    () => () => {
      clearTimeout(pause.current);
      if (now.current.open) unpaint();
    },
    [],
  );

  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
      const key = event.key.toLowerCase();
      const at = event.target instanceof Element ? event.target : null;
      const elsewhere = !at?.closest(".reader") && !!at?.closest(FIELDS);
      if (elsewhere) return;
      if (key === "g" && now.current.open) {
        event.preventDefault();
        step(event.shiftKey ? -1 : 1);
        return;
      }
      // Pressed again, it's the browser that looks.
      if (key !== "f" || event.shiftKey || at === field.current) return;
      event.preventDefault();
      start();
    };
    addEventListener("keydown", keys);
    return () => removeEventListener("keydown", keys);
  });

  const step = (by: -1 | 1) => {
    const { found, file } = now.current;
    if (!found?.all) return;
    const at = (found.at + by + found.all) % found.all;
    setFound({ ...found, at });
    file.show(at, by);
  };

  const bar = open ? (
    <div className="find-bar" role="search" aria-label="Find in this file">
      <Search aria-hidden />
      <input
        ref={field}
        value={words}
        aria-label="Find"
        placeholder="Find"
        inputMode="search"
        enterKeyHint="search"
        autoCapitalize="off"
        autoComplete="off"
        autoCorrect="off"
        spellCheck={false}
        onChange={(event) => {
          const wanted = event.target.value;
          setWords(wanted);
          last = wanted;
          clearTimeout(pause.current);
          pause.current = window.setTimeout(() => look(wanted), PAUSE);
        }}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.nativeEvent.isComposing) {
            event.preventDefault();
            step(event.shiftKey ? -1 : 1);
          } else if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            close();
          }
        }}
      />
      <span className="find-count" aria-live="polite">
        {found &&
          (found.all
            ? `${(found.at + 1).toLocaleString()} of ${found.all.toLocaleString()}`
            : "Not found")}
      </span>
      <IconButton
        label="Previous"
        disabled={!found?.all}
        onMouseDown={stay}
        onClick={() => step(-1)}
      >
        <ChevronUp />
      </IconButton>
      <IconButton
        label="Next"
        disabled={!found?.all}
        onMouseDown={stay}
        onClick={() => step(1)}
      >
        <ChevronDown />
      </IconButton>
      <IconButton label="Close find" onMouseDown={stay} onClick={close}>
        <X />
      </IconButton>
    </div>
  ) : null;

  return { bar, open: start, again, tell: setFound };
}

/** The keyboard stays up while one goes from place to place. */
const stay = (event: React.MouseEvent) => event.preventDefault();

/** Brings a place into view: where it is if it can be seen, else a third of the way down. A phone's
 * keyboard covers the lower half. */
export function bring(frame: HTMLElement, box: DOMRect, still: boolean) {
  const { left, top } = frame.getBoundingClientRect();
  const { clientWidth, clientHeight, scrollLeft, scrollTop } = frame;
  const [x, y] = [box.left - left, box.top - top];
  const low =
    clientHeight * (matchMedia("(pointer: coarse)").matches ? 0.5 : 1);
  const down = y < 56 || y + box.height > low - 56 ? y - clientHeight * 0.3 : 0;
  const along =
    x < 12 || x + box.width > clientWidth - 12 ? x - clientWidth * 0.3 : 0;
  if (!down && !along) return;
  frame.scrollTo({
    top: scrollTop + down,
    left: scrollLeft + along,
    behavior: !still && Math.abs(down) < 3 * clientHeight ? "smooth" : "auto",
  });
}

/** Finds words in what's drawn on pages or slides. */
export function usePageFinder(
  frame: RefObject<HTMLElement | null>,
  page: RefObject<HTMLElement | null>,
  among: Parameters<typeof find>[2],
): Finder {
  const still = useReducedMotion();
  const all = useRef<StaticRange[]>([]);
  const here = useRef(-1);
  const options = useRef(among);
  useLayoutEffect(() => {
    options.current = among;
  });
  return useMemo(() => {
    const topOf = (at: number) => boxes(all.current[at]!)[0]?.top ?? -Infinity;
    /** The one that's shown goes on being shown if it's still there, else the first in view. */
    const first = (before: StaticRange | undefined) => {
      if (before?.startContainer.isConnected) {
        const at = all.current.findIndex(
          (one) =>
            one.startContainer === before.startContainer &&
            one.startOffset === before.startOffset,
        );
        if (at >= 0) return at;
      }
      const line = frame.current!.getBoundingClientRect().top;
      let [low, high] = [0, all.current.length];
      while (low < high) {
        const middle = (low + high) >> 1;
        if (topOf(middle) < line) low = middle + 1;
        else high = middle;
      }
      return low % Math.max(1, all.current.length);
    };
    return {
      look: (words) => {
        if (!frame.current || !page.current) return { at: 0, all: 0 };
        const before = all.current[here.current];
        all.current = find(page.current, words, options.current);
        here.current = all.current.length ? first(before) : -1;
        paint(all.current, here.current);
        return { at: here.current, all: all.current.length };
      },
      show: (at, by) => {
        here.current = at;
        paint(all.current, at);
        const element = frame.current;
        const own = all.current[at];
        if (!element || !own) return;
        const [box] = boxes(own);
        if (!box) return;
        bring(element, box, still || !by);
        if (!still) pop(element, own);
      },
      leave: (done) => {
        const own = done && all.current[here.current];
        all.current = [];
        here.current = -1;
        unpaint();
        if (own) select(own);
      },
    };
  }, [frame, page, still]);
}

/** Once it's closed, one goes on typing where the words were found. A phone's keyboard stays away. */
function select(own: StaticRange) {
  if (matchMedia("(pointer: coarse)").matches || !boxes(own).length) return;
  own.startContainer.parentElement
    ?.closest<HTMLElement>('[contenteditable="true"]')
    ?.focus({ preventScroll: true });
  getSelection()?.setBaseAndExtent(
    own.startContainer,
    own.startOffset,
    own.endContainer,
    own.endOffset,
  );
}

/** A ring closes on the place that's shown now. */
function pop(frame: HTMLElement, own: StaticRange) {
  for (const old of frame.querySelectorAll(":scope > .find-pop")) old.remove();
  const { left, top } = frame.getBoundingClientRect();
  for (const box of boxes(own).slice(0, 3)) {
    const ring = document.createElement("i");
    ring.className = "find-pop";
    ring.setAttribute("aria-hidden", "true");
    Object.assign(ring.style, {
      left: `${box.left - left + frame.scrollLeft - 3}px`,
      top: `${box.top - top + frame.scrollTop - 2}px`,
      width: `${box.width + 6}px`,
      height: `${box.height + 4}px`,
    });
    ring.addEventListener("animationend", () => ring.remove());
    frame.append(ring);
  }
}
