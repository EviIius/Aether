import {
  useEffect,
  useRef,
  useState,
  type PointerEvent as Pressed,
  type RefObject,
} from "react";
import { pulled, type Edge } from "./columns";
import { PT } from "./tabs";

/** The line between two columns of a table: it's there when the mouse is on it, and the columns are
 * made wider or narrower by pulling it. The words in them only move once it's let go. */
export function ColumnLine({
  frame,
  scale,
  edgeAt,
  widthsIn,
  room,
  onPull,
}: {
  frame: RefObject<HTMLElement | null>;
  /** How large the page is shown. */
  scale: number;
  /** The line that's near a place on the screen. Always the same function. */
  edgeAt: (target: Element, x: number, y: number) => Edge | null;
  /** How wide the columns of a table are, in points: `each` is how many pixels one is. */
  widthsIn: (table: HTMLElement, each: number) => number[];
  /** How wide a table can be, in points. */
  room?: (table: HTMLElement) => number;
  onPull: (table: HTMLElement, widths: number[]) => void;
}) {
  const [line, setLine] = useState<
    (Edge & { left: number; from: number }) | null
  >(null);
  /** The columns as they'd be. */
  const [draft, setDraft] = useState<{ was: number[]; is: number[] } | null>(
    null,
  );
  const busy = useRef(false);

  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    let coming = 0;
    const off = new AbortController();
    const { signal } = off;
    const hide = () => {
      cancelAnimationFrame(coming);
      if (!busy.current) setLine(null);
    };
    const moved = (event: PointerEvent) => {
      const target = event.target as Element;
      if (busy.current || target.closest(".column-line")) return;
      // Something may be being selected.
      if (event.pointerType !== "mouse" || event.buttons) return hide();
      cancelAnimationFrame(coming);
      coming = requestAnimationFrame(() => {
        const edge = edgeAt(target, event.clientX, event.clientY);
        if (!edge) return setLine(null);
        const { left, top } = element.getBoundingClientRect();
        setLine({
          ...edge,
          left: edge.x - left + element.scrollLeft,
          from: edge.top - top + element.scrollTop,
        });
      });
    };
    element.addEventListener("pointermove", moved, { signal });
    element.addEventListener("pointerleave", hide, { signal });
    element.addEventListener("keydown", hide, { signal });
    return () => {
      hide();
      off.abort();
    };
  }, [frame, scale, edgeAt]);

  if (!line) return null;
  const each = scale * PT; // Pixels of the screen for a point of the page.
  const own = line.at - 1;

  const pull = (event: Pressed<HTMLElement>) => {
    if (event.button) return;
    event.preventDefault();
    const target = event.currentTarget;
    target.setPointerCapture(event.pointerId);
    const { clientX } = event;
    const was = widthsIn(line.table, each);
    const most = room?.(line.table) ?? 0;
    let is = was;
    busy.current = true;
    setDraft({ was, is });
    const off = new AbortController();
    const { signal } = off;
    const end = (done: boolean) => {
      off.abort();
      busy.current = false;
      setDraft(null);
      setLine(null);
      if (done && Math.abs(is[own]! - was[own]!) > 0.2) onPull(line.table, is);
    };
    target.addEventListener(
      "pointermove",
      ({ clientX: to }: PointerEvent) => {
        is = pulled(was, line.at, (to - clientX) / each, most);
        setDraft({ was, is });
      },
      { signal },
    );
    target.addEventListener("pointerup", () => end(true), { signal });
    target.addEventListener("pointercancel", () => end(false), { signal });
    addEventListener(
      "keydown",
      (event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        end(false);
      },
      { signal, capture: true },
    );
  };
  const by = draft ? (draft.is[own]! - draft.was[own]!) * each : 0;
  return (
    <div
      className="column-line"
      aria-hidden
      data-pulled={draft ? "" : undefined}
      style={{
        left: line.left + by,
        top: line.from,
        height: line.bottom - line.top,
      }}
      onPointerDown={pull}
      onPointerLeave={() => !busy.current && setLine(null)}
      // The caret stays where it is.
      onMouseDown={(event) => event.preventDefault()}
    >
      {draft && <output>{(draft.is[own]! / 72).toFixed(1)} in</output>}
    </div>
  );
}
