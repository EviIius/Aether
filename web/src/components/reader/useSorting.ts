import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { placeAt, seamAt, type Slot } from "./sorting";

/** What's in a list is put in another order by pulling it: with the mouse at once, with a finger
 * once it was held for a moment, as until then that scrolls the list. A line shows where it would
 * go, and all that stands elsewhere then glides there. Held and let go again, it's asked what else
 * can be done with it. */

/** So long a finger holds one before it comes along. */
const HOLD = 320;
/** So far the mouse goes before it isn't a click any more, and a finger before it scrolls. */
const SLACK = { mouse: 4, touch: 9 };
/** So near to an end of what's seen, the list goes on. */
const EDGE = 52;
const GLIDE = { duration: 280, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" };

type Pull = {
  id: number;
  from: number;
  to: number;
  item: HTMLElement;
  /** Where the pointer was in the list, and where it is on the screen. */
  start: [number, number];
  at: [number, number];
  /** Where all of them are in the list; none until it's lifted. */
  slots: Slot[];
};

const itemsOf = (list: HTMLElement | null) =>
  [...(list?.children ?? [])].filter(
    (one): one is HTMLElement => one instanceof HTMLLIElement,
  );

/** What has to be scrolled to see the rest of the list. */
function scrollerOf(list: HTMLElement) {
  let at: HTMLElement | null = list;
  while (at && !/auto|scroll/.test(getComputedStyle(at).overflowY))
    at = at.parentElement;
  return at;
}

export function useSorting(
  list: RefObject<HTMLElement | null>,
  {
    names,
    still,
    onMove,
    onHeld,
  }: {
    /** What's in it, in its order. */
    names: string[];
    still: boolean;
    /** Puts one where another one is. Without it nothing is pulled. */
    onMove?: (from: number, to: number) => void;
    /** A finger held one at a place on the screen, and let it go. */
    onHeld?: (item: HTMLElement, x: number, y: number) => void;
  },
) {
  /** Where the line is while one is pulled. */
  const [seam, setSeam] = useState<Slot | null>(null);
  const pull = useRef<Pull | null>(null);
  const over = useRef<(() => void) | null>(null);
  /** One that was let go, and how far from its place. */
  const loose = useRef<{ item: HTMLElement; by: [number, number] } | null>(
    null,
  );

  // Safari only heeds this if it listened before the finger came down.
  useEffect(() => {
    const element = list.current;
    if (!element) return;
    const stay = (event: TouchEvent) =>
      pull.current?.slots.length && event.preventDefault();
    element.addEventListener("touchmove", stay, { passive: false });
    return () => element.removeEventListener("touchmove", stay);
  }, [list]);
  useEffect(() => () => over.current?.(), []);

  const settle = useCallback(
    (item: HTMLElement, [x, y]: readonly [number, number]) => {
      if (still || (!x && !y)) return;
      item.dataset.landing = "";
      const glides = item.animate(
        [{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }],
        GLIDE,
      );
      const done = () => delete item.dataset.landing;
      glides.finished.then(done, done);
    },
    [still],
  );

  // All of them glide from where they were.
  const places = useRef(new Map<HTMLElement, [number, number]>());
  const order = names.join();
  useLayoutEffect(() => {
    const was = places.current;
    const now = new Map(
      itemsOf(list.current).map((item) => [
        item,
        [item.offsetLeft, item.offsetTop] as [number, number],
      ]),
    );
    places.current = now;
    const { item: own, by } = loose.current ?? { by: [0, 0] };
    loose.current = null;
    if (!was.size) return;
    for (const [item, [x, y]] of now) {
      const old = was.get(item);
      if (old) {
        const [right, down] = item === own ? by : [0, 0];
        settle(item, [old[0] - x + right!, old[1] - y + down!]);
      } else if (!still)
        item.animate(
          [{ opacity: 0, transform: "scale(0.9)" }, { transform: "none" }],
          GLIDE,
        );
    }
  }, [list, order, settle, still]);
  // In a list of another width they're elsewhere, without having been moved.
  useEffect(() => {
    const element = list.current;
    if (!element) return;
    const watch = new ResizeObserver(() => {
      for (const item of itemsOf(element))
        places.current.set(item, [item.offsetLeft, item.offsetTop]);
    });
    watch.observe(element);
    return () => watch.disconnect();
  }, [list]);

  const begin = (event: React.PointerEvent) => {
    const element = list.current;
    const item = (event.target as Element).closest("li");
    const all = itemsOf(element);
    const from = item ? all.indexOf(item) : -1;
    if (!onMove || !element || !item || from < 0 || all.length < 2) return;
    if (event.button || event.ctrlKey || !event.isPrimary) return;
    over.current?.();
    const { pointerId: id, clientX, clientY } = event;
    const finger = event.pointerType !== "mouse";
    const slack = finger ? SLACK.touch : SLACK.mouse;
    const inList = ([x, y]: [number, number]): [number, number] => {
      const { left, top } = element.getBoundingClientRect();
      return [x - left, y - top];
    };
    const at: [number, number] = [clientX, clientY];
    const one: Pull = {
      ...{ id, from, to: from, item, at, start: inList(at) },
      slots: [],
    };
    pull.current = one;
    const controller = new AbortController();
    const { signal } = controller;
    let timer = 0;
    let frame = 0;
    let by: [number, number] = [0, 0];

    const follow = () => {
      const [x, y] = inList(one.at);
      const own = one.slots[from]!;
      // In a single column it only goes up and down.
      const column = one.slots.every((slot) => slot.x === own.x);
      by = [column ? 0 : x - one.start[0], y - one.start[1]];
      item.style.transform = `translate(${by[0]}px, ${by[1]}px) scale(1.04)`;
      const to = placeAt(one.slots, from, by);
      if (to === one.to) return;
      one.to = to;
      setSeam(seamAt(one.slots, from, to, by));
    };
    const lift = () => {
      // Where they lie, also while one still glides there.
      one.slots = all.map((each) => ({
        ...{ x: each.offsetLeft, y: each.offsetTop },
        ...{ w: each.offsetWidth, h: each.offsetHeight },
      }));
      item.setPointerCapture?.(id);
      item.dataset.pulled = "";
      // A drawer isn't pulled down with it.
      element.dataset.vaulNoDrag = "";
      const scroller = scrollerOf(element);
      const scroll = () => {
        frame = requestAnimationFrame(scroll);
        if (!scroller) return;
        const view = scroller.getBoundingClientRect();
        const y = one.at[1];
        const past =
          Math.min(0, y - view.top - EDGE) +
          Math.max(0, y - view.bottom + EDGE);
        if (!past) return;
        scroller.scrollTop += past / 5;
        follow();
      };
      scroll();
    };
    const end = (moved: boolean) => {
      controller.abort();
      clearTimeout(timer);
      cancelAnimationFrame(frame);
      over.current = null;
      pull.current = null;
      if (!one.slots.length) return;
      item.style.transform = "";
      delete item.dataset.pulled;
      delete element.dataset.vaulNoDrag;
      setSeam(null);
      // Letting go of it isn't a click.
      const quiet = (click: Event) => {
        click.preventDefault();
        click.stopPropagation();
      };
      element.addEventListener("click", quiet, { capture: true, once: true });
      setTimeout(() => element.removeEventListener("click", quiet, true));
      if (moved && one.to !== from) {
        loose.current = { item, by };
        return onMove(from, one.to);
      }
      settle(item, by);
      if (moved && finger && Math.hypot(...by) < slack)
        onHeld?.(item, ...one.at);
    };
    over.current = () => end(false);

    if (finger) timer = window.setTimeout(lift, HOLD);
    addEventListener(
      "pointermove",
      (move) => {
        if (move.pointerId !== id) return;
        one.at = [move.clientX, move.clientY];
        if (!one.slots.length) {
          const far = Math.hypot(
            move.clientX - clientX,
            move.clientY - clientY,
          );
          if (far < slack) return;
          if (finger) return end(false);
          lift();
        }
        follow();
      },
      { signal },
    );
    addEventListener("pointerup", (up) => up.pointerId === id && end(true), {
      signal,
    });
    addEventListener(
      "pointercancel",
      (gone) => gone.pointerId === id && end(false),
      { signal },
    );
    addEventListener(
      "keydown",
      (key) => {
        if (key.key !== "Escape" || !one.slots.length) return;
        key.preventDefault();
        key.stopPropagation();
        end(false);
      },
      { signal, capture: true },
    );
  };

  return {
    begin,
    seam,
    /** Whether one is being pulled, or held. */
    pulling: () => !!pull.current?.slots.length,
  };
}
