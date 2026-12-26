import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import {
  ArrowDown,
  ArrowUp,
  Copy,
  GalleryVertical,
  Trash2,
  type LucideIcon,
} from "lucide-react";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuTrigger,
} from "@/components/ui/context-menu";
import { surfaceOf, titleOf } from "./figures";
import { Thumb } from "./Thumb";
import { useSorting } from "./useSorting";
import type { What } from "./useSlides";

/** The slides in small: beside the deck where there's room for them (`strip`), else in what the
 * pill opens. A click goes to one, and pulled it goes elsewhere. The rest is in a menu that comes
 * with the right button, or on a phone when one is held. */

export type Listed = {
  /** What the slides are called, in their order, and the one that's worked on. */
  names: string[];
  here: string;
  figure: (at: number) => HTMLElement | undefined;
  /** How wide they are for their height. */
  shape: number;
  still: boolean;
  onGo: (at: number) => void;
  /** Without these they're only looked at. */
  onMove?: (from: number, to: number) => void;
  onDo?: (at: number, what: What | "new") => void;
};

const MENU: [What | "new", string, LucideIcon][] = [
  ["new", "New slide", GalleryVertical],
  ["copy", "Duplicate", Copy],
  ["up", "Move up", ArrowUp],
  ["down", "Move down", ArrowDown],
  ["delete", "Delete slide", Trash2],
];

export function SlideList({
  strip = false,
  names,
  here,
  figure,
  shape,
  still,
  onGo,
  onMove,
  onDo,
}: Listed & { strip?: boolean }) {
  const list = useRef<HTMLOListElement>(null);
  const { begin, seam, pulling } = useSorting(list, {
    ...{ names, still, onMove },
    // The menu comes as if it had been asked for with the right button.
    onHeld: (item, clientX, clientY) =>
      item.dispatchEvent(
        new MouseEvent("contextmenu", {
          ...{ bubbles: true, cancelable: true, clientX, clientY },
        }),
      ),
  });
  const current = Math.max(0, names.indexOf(here));
  const last = names.length - 1;
  const itemOf = (at: number) => list.current?.children[at];
  const buttonOf = (at: number) => itemOf(at)?.querySelector("button");
  /** Which one something happens to, if any. */
  const placeOf = (target: EventTarget) => {
    const item = (target as Element).closest("li");
    return item ? [...list.current!.children].indexOf(item) : -1;
  };
  /** The one its menu is about. */
  const [about, setAbout] = useState(0);

  /** The one the keys were on when something was last done here. */
  const used = useRef<Element | null>(null);

  // What's typed on a slide isn't of concern to all the small ones.
  const live = useRef({ figure, onGo });
  useLayoutEffect(() => {
    live.current = { figure, onGo };
  });
  const seen = useCallback((at: number) => live.current.figure(at), []);
  const go = useCallback((at: number) => live.current.onGo(at), []);

  // In the strip the keys stay with the slide that's worked on, also when the one they were on is
  // gone.
  useLayoutEffect(() => {
    if (!strip) return;
    const { activeElement: at, body } = document;
    const here = list.current!.contains(at);
    const gone = at === body && used.current?.isConnected === false;
    if (here || gone) buttonOf(current)?.focus({ preventScroll: true });
    if (gone || (!here && at !== body)) used.current = null;
  });
  // That one is seen. The list opens with it a little under its top.
  const opened = useRef(false);
  useEffect(() => {
    const item = itemOf(current);
    const scroller = list.current?.closest<HTMLElement>("[data-scrolls]");
    if (!item || !scroller) return;
    const own = item.getBoundingClientRect();
    const view = scroller.getBoundingClientRect();
    const past =
      Math.min(0, own.top - view.top - 12) +
      Math.max(0, own.bottom - view.bottom + 12);
    const near = opened.current && Math.abs(past) < view.height;
    if (past)
      scroller.scrollBy({
        top: opened.current ? past : own.top - view.top - 60,
        behavior: near && !still ? "smooth" : "auto",
      });
    opened.current = true;
  }, [current, last, still]);

  /** The keys of PowerPoint's own strip. */
  const keys = (event: React.KeyboardEvent) => {
    if (!strip || event.altKey) return;
    const { key, shiftKey } = event;
    const held = event.metaKey || event.ctrlKey;
    const step = { ArrowUp: -1, ArrowDown: 1 }[key];
    const end = { Home: 0, End: last }[key];
    let act: (() => void) | undefined;
    if (held && step && onMove) {
      const to = shiftKey ? (step < 0 ? 0 : last) : current + step;
      if (to < 0 || to > last || to === current) return event.preventDefault();
      act = () => onMove(current, to);
    } else if (held && key.toLowerCase() === "d" && onDo)
      act = () => onDo(current, "copy");
    else if (held) return;
    else if (step)
      act = () => onGo(Math.max(0, Math.min(last, current + step)));
    else if (end !== undefined) act = () => onGo(end);
    else if (key === "Enter" && onDo) act = () => onDo(current, "new");
    else if ((key === "Delete" || key === "Backspace") && onDo)
      act = () => onDo(current, "delete");
    if (!act) return;
    event.preventDefault();
    event.stopPropagation();
    used.current = document.activeElement;
    act();
  };

  const slides = (
    <ol
      ref={list}
      onPointerDown={(event) => {
        // A finger that stays on one is waited for here.
        if (event.pointerType !== "mouse") event.preventDefault();
        begin(event);
      }}
      onContextMenu={(event) => {
        const at = placeOf(event.target);
        if (at < 0 || pulling()) event.preventDefault();
        else setAbout(at);
      }}
      onKeyDown={keys}
    >
      {names.map((name, at) => (
        <Small
          key={name}
          {...{ at, shape, strip }}
          here={name === here}
          figure={seen}
          onGo={go}
        />
      ))}
    </ol>
  );
  const off = (what: What | "new") =>
    (what === "up" && about === 0) ||
    (what === "down" && about >= last) ||
    (what === "delete" && last < 1);
  return (
    <>
      {!strip && onMove && last > 0 && (
        <p className="slide-list-hint">Hold a slide to move it</p>
      )}
      <div className="slide-list" data-strip={strip || undefined}>
        {onDo ? (
          <ContextMenu>
            <ContextMenuTrigger asChild>{slides}</ContextMenuTrigger>
            <ContextMenuContent
              aria-label={`Slide ${about + 1}`}
              className="slide-about"
              onCloseAutoFocus={(event) => {
                event.preventDefault();
                buttonOf(current)?.focus({ preventScroll: true });
              }}
            >
              {MENU.map(([what, label, Icon]) => (
                <ContextMenuItem
                  key={what}
                  disabled={off(what)}
                  onSelect={() => onDo(about, what)}
                >
                  <Icon aria-hidden />
                  {label}
                </ContextMenuItem>
              ))}
            </ContextMenuContent>
          </ContextMenu>
        ) : (
          slides
        )}
        {seam && (
          <span
            aria-hidden
            className="slide-seam"
            style={{
              transform: `translate(${seam.x}px, ${seam.y}px)`,
              ...{ width: seam.w, height: seam.h },
            }}
          />
        )}
      </div>
    </>
  );
}

const Small = memo(function Small({
  at,
  here,
  strip,
  shape,
  figure,
  onGo,
}: Pick<Listed, "shape" | "figure" | "onGo"> & {
  at: number;
  here: boolean;
  strip: boolean;
}) {
  const [words, setWords] = useState("");
  const hidden = figure(at)?.dataset.hidden !== undefined;
  return (
    <li>
      <button
        type="button"
        className="reader-slide"
        aria-current={here ? "location" : undefined}
        aria-label={
          `Slide ${at + 1}` +
          (words && `: ${words}`) +
          (hidden ? " (hidden)" : "")
        }
        // Tab comes to the one that's worked on, and the arrows go on from there.
        tabIndex={strip && !here ? -1 : undefined}
        data-hidden={hidden || undefined}
        onClick={(event) => {
          // Safari doesn't by itself.
          event.currentTarget.focus({ preventScroll: true });
          onGo(at);
        }}
      >
        <Thumb
          live
          picture={() => {
            const own = figure(at);
            return own ? surfaceOf(own) : null;
          }}
          onDrawn={() => {
            const own = figure(at);
            setWords(own ? titleOf(own) : "");
          }}
          shape={shape}
        />
        <span className="reader-slide-name">
          <small>{at + 1}</small>
          {!strip && <span>{words}</span>}
        </span>
      </button>
    </li>
  );
});
