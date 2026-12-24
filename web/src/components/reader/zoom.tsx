import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { Minus, Plus } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";

/* How large a sheet or a page is looked at. */

const STEPS = [0.35, 0.5, 0.67, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 2, 2.5, 3];

const clamp = (value: number, low: number, high: number) =>
  Math.min(high, Math.max(low, value));

type Box = RefObject<HTMLElement | null>;

/** Two fingers on a phone, or a trackpad's pinch (which comes as a wheel with Ctrl). What's under
 * them stays there. `start` is where what's zoomed begins, from the top left of all there is to
 * scroll: always the same place, or an element. */
export function usePinch(
  frame: Box,
  zoom: number,
  setZoom: (zoom: number) => void,
  start: readonly [number, number] | Box,
) {
  const now = useRef(zoom);
  /** What stays under the fingers: a place at full size, and where it's seen. */
  const hold = useRef<{ x: number; y: number; at: [number, number] } | null>(
    null,
  );
  useLayoutEffect(() => {
    now.current = zoom;
    const element = frame.current;
    const spot = hold.current;
    if (!element || !spot) return;
    const [left, top] = begins(start, element);
    element.scrollLeft = spot.x * zoom - (spot.at[0] - left);
    element.scrollTop = spot.y * zoom - (spot.at[1] - top);
  }, [frame, start, zoom]);
  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    let waiting = 0;
    const to = (next: number, x: number, y: number) => {
      const rect = element.getBoundingClientRect();
      const at: [number, number] = [x - rect.left, y - rect.top];
      const old = now.current;
      const zoomed = Math.round(clamp(next, 0.35, 3) * 100) / 100;
      if (zoomed === old || waiting) return;
      if (!hold.current) {
        const [left, top] = begins(start, element);
        hold.current = {
          x: (element.scrollLeft + at[0] - left) / old,
          y: (element.scrollTop + at[1] - top) / old,
          at,
        };
      }
      hold.current.at = at;
      waiting = requestAnimationFrame(() => {
        waiting = 0;
        setZoom(zoomed);
      });
    };
    let still: ReturnType<typeof setTimeout>;
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      to(
        now.current * Math.exp(-event.deltaY / 180),
        event.clientX,
        event.clientY,
      );
      clearTimeout(still);
      still = setTimeout(() => (hold.current = null), 160);
    };
    let first: { apart: number; zoom: number } | null = null;
    const apart = ({ touches: [a, b] }: TouchEvent) =>
      Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
    const touch = (event: TouchEvent) => {
      if (event.touches.length !== 2) {
        first = null;
        hold.current = null;
        return;
      }
      const [a, b] = event.touches;
      first ??= { apart: apart(event), zoom: now.current };
      if (event.type === "touchstart") return;
      to(
        (first.zoom * apart(event)) / Math.max(first.apart, 1),
        (a.clientX + b.clientX) / 2,
        (a.clientY + b.clientY) / 2,
      );
    };
    element.addEventListener("wheel", wheel, { passive: false });
    // The browser pans and leaves the pinch to this (touch-action in the styles).
    const touches = ["touchstart", "touchmove", "touchend", "touchcancel"];
    for (const name of touches)
      element.addEventListener(name, touch as EventListener, { passive: true });
    return () => {
      cancelAnimationFrame(waiting);
      clearTimeout(still);
      element.removeEventListener("wheel", wheel);
      for (const name of touches)
        element.removeEventListener(name, touch as EventListener);
    };
  }, [frame, start, setZoom]);
}

function begins(
  start: readonly [number, number] | Box,
  frame: HTMLElement,
): readonly [number, number] {
  if (!("current" in start)) return start;
  if (!start.current) return [0, 0];
  const [own, all] = [start.current, frame].map((one) =>
    one.getBoundingClientRect(),
  );
  return [
    own!.left - all!.left + frame.scrollLeft,
    own!.top - all!.top + frame.scrollTop,
  ];
}

/** Smaller and larger, and how large it is: a tap on that goes back to the usual size. */
export function Zoom({
  zoom,
  setZoom,
  usual = 1,
  back = "Back to full size",
  onBack = () => setZoom(usual),
}: {
  zoom: number;
  setZoom: (zoom: number) => void;
  usual?: number;
  /** What the tap does, and that itself when it isn't only the usual size. */
  back?: string;
  onBack?: () => void;
}) {
  const smaller = STEPS.filter((one) => one < zoom - 0.01).at(-1);
  const larger = STEPS.find((one) => one > zoom + 0.01);
  const shown = `${Math.round(zoom * 100)}%`;
  return (
    <div
      className="reader-zoom"
      data-changed={Math.abs(zoom - usual) > 0.005 || undefined}
    >
      <IconButton
        label="Smaller"
        disabled={!smaller}
        onClick={() => smaller && setZoom(smaller)}
      >
        <Minus />
      </IconButton>
      <button
        type="button"
        aria-label={`${shown.replace("%", " %")}. ${back}`}
        onClick={onBack}
      >
        {shown}
      </button>
      <IconButton
        label="Larger"
        disabled={!larger}
        onClick={() => larger && setZoom(larger)}
      >
        <Plus />
      </IconButton>
    </div>
  );
}
