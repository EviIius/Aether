import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  type RefObject,
} from "react";
import { flushSync } from "react-dom";
import { Minus, Plus } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { useReducedMotion } from "@/hooks/useReducedMotion";

/* How large a sheet, a page or a picture is looked at. */

const STEPS = [
  0.1, 0.15, 0.25, 0.35, 0.5, 0.67, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 2, 2.5, 3, 4,
];
/** How long the buttons take from one size to the next. */
const GLIDE = 220;

export const near = (one: number, other: number) =>
  Math.abs(one - other) < 0.006;
const clamp = (value: number, low: number, high: number) =>
  Math.min(high, Math.max(low, value));

type Box = RefObject<HTMLElement | null>;
/** A place in the view, from its top left. */
export type Spot = readonly [x: number, y: number];

type Limits = {
  least?: number;
  most?: number;
  /** Let go of when it's smaller than this, it comes back to it. */
  rest?: number;
  /** Everything's laid anew at each size: the buttons go there at once. */
  leap?: boolean;
};

export type Size = {
  /** Goes to a size: in a moment, with what's looked at staying where it is. */
  to: (zoom: number, at?: Spot) => void;
  /** To the next of the usual sizes, smaller or larger. */
  step: (by: -1 | 1) => void;
  least: number;
  most: number;
};

/** The next of the usual sizes. */
function next(zoom: number, by: -1 | 1, { least, most }: Size | Limits) {
  const steps = STEPS.filter((one) => one >= least! && one <= most!);
  return by < 0
    ? steps.filter((one) => one < zoom - 0.01).at(-1)
    : steps.find((one) => one > zoom + 0.01);
}

/** Sizes something in a frame that scrolls, by two fingers on a phone, by a trackpad's pinch
 * (which comes as a wheel with Ctrl) and by buttons. What's under the fingers stays there.
 *
 * `start` is where what's sized begins, from the top left of all there is to scroll: always the
 * same place, or an element. Without it, whoever sets the size keeps the place too. */
export function useSize(
  frame: Box,
  zoom: number,
  setZoom: (zoom: number, at: Spot) => void,
  start: readonly [number, number] | Box | null,
  { least = 0.35, most = 3, rest = 0, leap = false }: Limits = {},
): Size {
  const still = useReducedMotion();
  const now = useRef(zoom);
  /** Where it's going, while it is. */
  const goal = useRef<number | null>(null);
  const going = useRef(0);
  /** What stays: a place at full size, and where it's seen. */
  const hold = useRef<{ x: number; y: number; at: Spot } | null>(null);
  const set = useRef(setZoom);
  useLayoutEffect(() => {
    set.current = setZoom;
  });

  useLayoutEffect(() => {
    now.current = zoom;
    const element = frame.current;
    const spot = hold.current;
    if (!element || !spot || !start) return;
    const [left, top] = begins(start, element);
    element.scrollLeft = spot.x * zoom - (spot.at[0] - left);
    element.scrollTop = spot.y * zoom - (spot.at[1] - top);
  }, [frame, start, zoom]);

  const keep = useCallback(
    (at: Spot) => {
      const element = frame.current;
      if (!element) return;
      const [left, top] = start ? begins(start, element) : [0, 0];
      hold.current = {
        x: (element.scrollLeft + at[0] - left) / now.current,
        y: (element.scrollTop + at[1] - top) / now.current,
        at,
      };
    },
    [frame, start],
  );

  const to = useCallback(
    (wanted: number, at?: Spot) => {
      const element = frame.current;
      cancelAnimationFrame(going.current);
      goal.current = null;
      hold.current = null;
      if (!element) return;
      // The middle stays, or where there's nothing before it, the edge.
      const { clientWidth, clientHeight, scrollLeft, scrollTop } = element;
      const corner = !!start && !("current" in start);
      const spot = at ?? [
        corner ? Math.min(scrollLeft, clientWidth / 2) : clientWidth / 2,
        Math.min(scrollTop, clientHeight / 2),
      ];
      keep(spot);
      const from = now.current;
      const began = performance.now();
      goal.current = wanted;
      const go = (time: number) => {
        const part = clamp((time - began) / GLIDE, 0, 1);
        const on = from * (wanted / from) ** (1 - (1 - part) ** 3);
        flushSync(() => set.current(part < 1 ? on : wanted, spot));
        if (part < 1) {
          going.current = requestAnimationFrame(go);
          return;
        }
        goal.current = null;
        hold.current = null;
      };
      if (still || leap || near(wanted, from)) go(began + GLIDE);
      else going.current = requestAnimationFrame(go);
    },
    [frame, keep, leap, start, still],
  );
  useEffect(() => () => cancelAnimationFrame(going.current), []);

  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    let waiting = 0;
    /** Past its limits it goes on, but less and less. */
    const given = (value: number) =>
      value < rest
        ? rest * (value / rest) ** 0.4
        : value > most
          ? most * (value / most) ** 0.2
          : Math.max(value, least);
    /** What the fingers ask for, until it's drawn: a page that's slow draws only some of it, but
     * always the last. */
    let asked: { value: number; at: Spot } | null = null;
    const draw = () => {
      cancelAnimationFrame(waiting);
      waiting = 0;
      if (!asked) return;
      const { value, at } = asked;
      asked = null;
      const zoomed = Math.round(given(value) * 100) / 100;
      if (zoomed === now.current) return;
      if (hold.current) hold.current.at = at;
      else keep(at);
      flushSync(() => set.current(zoomed, at));
    };
    const pinch = (value: number, x: number, y: number) => {
      const rect = element.getBoundingClientRect();
      asked = { value, at: [x - rect.left, y - rect.top] };
      waiting ||= requestAnimationFrame(draw);
    };
    const stop = () => {
      cancelAnimationFrame(going.current);
      goal.current = null;
      hold.current = null;
      asked = null;
    };
    let pause: ReturnType<typeof setTimeout>;
    let rolling = false;
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      if (!rolling) stop();
      rolling = true;
      pinch(
        clamp(
          (asked?.value ?? now.current) * Math.exp(-event.deltaY / 180),
          least,
          most,
        ),
        event.clientX,
        event.clientY,
      );
      clearTimeout(pause);
      pause = setTimeout(() => {
        rolling = false;
        hold.current = null;
      }, 160);
    };
    let first: { apart: number; zoom: number } | null = null;
    const apart = ({ touches: [a, b] }: TouchEvent) =>
      Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
    const touch = (event: TouchEvent) => {
      if (event.touches.length !== 2) {
        if (!first) return;
        first = null;
        draw();
        const at = hold.current?.at;
        hold.current = null;
        const back = clamp(now.current, Math.max(rest, least), most);
        if (!near(back, now.current)) to(back, at);
        return;
      }
      const [a, b] = event.touches;
      if (!first) stop();
      first ??= { apart: apart(event), zoom: now.current };
      if (event.type === "touchstart") return;
      pinch(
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
      clearTimeout(pause);
      element.removeEventListener("wheel", wheel);
      for (const name of touches)
        element.removeEventListener(name, touch as EventListener);
    };
  }, [frame, keep, to, least, most, rest]);

  return useMemo(
    () => ({
      to,
      step: (by) => {
        const wanted = next(goal.current ?? now.current, by, { least, most });
        if (wanted) to(wanted);
      },
      least,
      most,
    }),
    [to, least, most],
  );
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
  size,
  usual = 1,
  back = "Back to full size",
  onBack = () => size.to(usual),
}: {
  zoom: number;
  size: Size;
  usual?: number;
  /** What the tap does, and that itself when it isn't only the usual size. */
  back?: string;
  onBack?: () => void;
}) {
  const shown = Math.round(zoom * 100);
  return (
    <div
      className="reader-zoom"
      data-changed={Math.abs(zoom - usual) > 0.005 || undefined}
    >
      <IconButton
        label="Smaller"
        disabled={!next(zoom, -1, size)}
        onClick={() => size.step(-1)}
      >
        <Minus />
      </IconButton>
      <button type="button" aria-label={`${shown} %. ${back}`} onClick={onBack}>
        {shown}%
      </button>
      <IconButton
        label="Larger"
        disabled={!next(zoom, 1, size)}
        onClick={() => size.step(1)}
      >
        <Plus />
      </IconButton>
    </div>
  );
}
