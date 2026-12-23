import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import { passages, rangeOf, type Placed } from "@/lib/speech/passages";
import { speech, useSpeech } from "@/lib/speech/player";
import { glideTo } from "@/lib/scroll-glide";

type Box = { x: number; y: number; w: number; h: number };

/** The lines a passage takes, one box each, measured from the top left of its answer. */
function boxesOf(one: Placed, root: HTMLElement): Box[] {
  const base = root.getBoundingClientRect();
  if (one.box) {
    const rect = one.box.getBoundingClientRect();
    // A wide table is only as wide as what shows of it.
    const room = (
      one.box.closest('[data-streamdown="table-wrapper"]') ?? one.box
    ).getBoundingClientRect();
    const left = Math.max(rect.left, room.left) - 7;
    return [
      {
        x: left - base.left,
        y: rect.top - base.top,
        w: Math.min(rect.right, room.right) + 7 - left,
        h: rect.height,
      },
    ];
  }
  const range = rangeOf(one);
  if (!range) return [];
  const lines: { left: number; right: number; top: number; bottom: number }[] =
    [];
  for (const rect of range.getClientRects()) {
    if (rect.width < 1 || rect.height < 4) continue;
    const middle = (rect.top + rect.bottom) / 2;
    const line = lines.find((l) => middle > l.top && middle < l.bottom);
    if (line) {
      line.left = Math.min(line.left, rect.left);
      line.right = Math.max(line.right, rect.right);
      line.top = Math.min(line.top, rect.top);
      line.bottom = Math.max(line.bottom, rect.bottom);
    } else lines.push({ ...rect.toJSON() });
  }
  return lines.map((line) => ({
    x: line.left - base.left - 4,
    y: line.top - base.top - 1,
    w: line.right - line.left + 8,
    h: line.bottom - line.top + 2,
  }));
}

/** What scrolls an element. */
function viewOf(element: HTMLElement): HTMLElement | null {
  for (let one = element.parentElement; one; one = one.parentElement)
    if (/auto|scroll/.test(getComputedStyle(one).overflowY)) return one;
  return null;
}

/** The passage that's being read, marked behind its words. The mark glides on with the
 * voice, and the page keeps up with it until he scrolls by hand. `parts` finds the texts
 * under `root` that are read. */
export function SpokenMarks({
  id,
  root,
  parts = ".prose-answer",
}: {
  id: string;
  root: RefObject<HTMLElement | null>;
  parts?: string;
}) {
  const at = useSpeech((state) =>
    state.reading?.id === id && state.status !== "off" ? state.at : -1,
  );
  const count = useSpeech((state) => state.count);
  const follows = useSpeech((state) => state.follows);
  const [boxes, setBoxes] = useState<Box[]>([]);
  const [box, setBox] = useState<Element | null>(null);
  const known = useRef<Placed[]>([]);
  const find = useCallback(() => {
    const element = root.current;
    if (!element || at < 0) return undefined;
    const one = known.current[at];
    if (one?.from.node.isConnected && one.to.node.isConnected) return one;
    known.current = passages(element.querySelectorAll(parts));
    return known.current[at];
  }, [at, parts, root]);
  const measure = useCallback(() => {
    const element = root.current;
    const one = find();
    if (!element || !one) return;
    setBoxes(boxesOf(one, element));
    setBox(one.box ?? null);
  }, [find, root]);
  useLayoutEffect(measure, [measure, count]);
  useEffect(() => {
    const element = root.current;
    if (!element) return;
    const sizes = new ResizeObserver(measure);
    sizes.observe(element);
    return () => sizes.disconnect();
  }, [measure, root]);
  // The page follows the voice.
  useEffect(() => {
    const element = root.current;
    const view = element && viewOf(element);
    const one = find();
    if (!view || !one || !follows) return;
    const place = () => {
      const rect = (one.box ?? rangeOf(one))?.getBoundingClientRect();
      const frame = view.getBoundingClientRect();
      const top = rect ? rect.top - frame.top : 0;
      return { top, bottom: top + (rect?.height ?? 0), high: frame.height };
    };
    const now = place();
    if (now.top > now.high * 0.08 && now.bottom < now.high * 0.72) return;
    return glideTo(
      view,
      () => {
        const { top, high } = place();
        const most = view.scrollHeight - view.clientHeight;
        return Math.max(0, Math.min(most, view.scrollTop + top - high * 0.24));
      },
      () => {},
    );
  }, [find, follows, root]);
  // His own hand on it: from there on it stays where he puts it.
  useEffect(() => {
    const element = root.current;
    const view = element && viewOf(element);
    if (!view) return;
    const own = () => speech.follow(false);
    view.addEventListener("wheel", own, { passive: true });
    view.addEventListener("touchmove", own, { passive: true });
    return () => {
      view.removeEventListener("wheel", own);
      view.removeEventListener("touchmove", own);
    };
  }, [root]);
  const element = root.current;
  if (at < 0 || !element) return null;
  return createPortal(
    <span className="spoken-marks" data-box={box ? "" : undefined} aria-hidden>
      {boxes.map((one, index) => (
        <i
          key={index}
          style={{
            transform: `translate(${one.x}px, ${one.y}px)`,
            width: one.w,
            height: one.h,
          }}
        />
      ))}
    </span>,
    element,
  );
}
