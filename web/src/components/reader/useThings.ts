import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent,
  type RefObject,
} from "react";
import { toast } from "sonner";
import { ApiError } from "@/lib/api";
import {
  files,
  type SlideGrid,
  type SlideShape,
  type ThingOp,
} from "@/lib/files";
import {
  between,
  edgesOf,
  endsOf,
  inLine,
  pulled,
  sized,
  turnedTo,
  type Box,
  type Edges,
  type Grip,
  type Line,
  type Step,
} from "./boxes";
import type { Box as Cell, Cells } from "./cells";
import type { Opened } from "./deck";
import { figureOf, figuresIn, nameOf, numbered, surfaceOf } from "./figures";
import type { Size } from "./photos";
import { caretAt, under } from "./pointing";
import { noClick } from "./quiet";
import { goTo } from "./shape";
import { boxOf, isAsked, learn, PT, redraw } from "./slide";
import {
  change,
  dress,
  gridFor,
  gridOf,
  HIGH,
  isFull,
  isWhole,
  newTable,
  signOf,
} from "./slide-grid";
import type { SlideLooks } from "./slide-looks";
import {
  canTurn,
  copyOf,
  fitWords,
  isFilled,
  isKeeping,
  isLine,
  isTable,
  isThing,
  layTo,
  lead,
  letGo,
  newPicture,
  newText,
  put,
  roomOn,
  seatFor,
  seenBox,
  slideOf,
  textsIn,
  thingOf,
  thingsOn,
  type At,
  type Layer,
} from "./things";

/** What stands on a slide is chosen with a click or a tap, and pulled: somewhere else, larger or
 * smaller, or round. Near to being in line with something else it is. The keys are those of
 * PowerPoint. */

/** A thing that's chosen as a whole, or that has the caret in its words. */
export type Chosen = { thing: HTMLElement; whole: boolean };
/** Where its slide is seen in the frame and how large a point of it is, in pixels, and how far there
 * is anything to be seen; and where the thing is on it, in points. */
export type Seen = At & {
  each: number;
  most: readonly [number, number];
  box: Box;
  flip: string;
};
/** What it's pulled by: itself, the handle that turns it, one of its sides or corners, or an end
 * of a line. */
export type Pull = "move" | "turn" | "start" | "end" | Grip;
export type Pulling = { by: Pull; lines: Line[]; says?: string };

/** So near to a line it's in it, in pixels. */
const NEAR = 6;
/** So far something has to be pulled before it goes, by a mouse and by a finger. */
const FAR = { mouse: 3, touch: 8 };
/** What an arrow key moves, and with the key held that makes it little. */
const NUDGE = 6;
const LITTLE = 1;
/** Some of it stays on the slide. */
const SEEN = 12;
const NEXT = 18;
/** A table that gets more columns leaves so much of a slide's width free beside it. */
const MARGIN = 0.05;
/** Room there is on either side of the slides, and under all of them, in pixels (slides.css). */
const BESIDE = 12;
const UNDER = 72;
const TURN = 15;

const inches = (points: number) => (points / 72).toFixed(1);

type Point = { clientX: number; clientY: number };
type Asked = {
  deck: RefObject<HTMLElement | null>;
  frame: RefObject<HTMLElement | null>;
  /** How large the slides are shown, and how large they are. */
  scale: number;
  size: { width: number; height: number };
  opened: Opened;
  picture: (part: string) => string;
  looks: () => SlideLooks | undefined;
  whole: (type: string, work: () => void) => void;
  holding: { begin: () => void; end: (type?: string) => void };
  /** Something stands otherwise now. */
  changed: () => void;
  /** Something is done on a slide: it's that one the tools are for. */
  shown: (slide: number) => void;
  editable: boolean;
  phone: boolean;
};

export function useThings(asked: Asked) {
  const { deck, frame, scale, editable } = asked;
  const [chosen, setChosen] = useState<Chosen | null>(null);
  const [seen, setSeen] = useState<Seen | null>(null);
  const [pulling, setPulling] = useState<Pulling | null>(null);
  /** The frame around what's chosen. */
  const ring = useRef<HTMLDivElement>(null);
  /** What else can be done to it. */
  const card = useRef<HTMLDivElement>(null);
  const now = useRef<Chosen | null>(null);
  const live = useRef(asked);
  useLayoutEffect(() => {
    live.current = asked;
  });
  const count = useRef(0);
  /** What something new is called. */
  const named = useCallback(() => `+${++count.current}`, []);

  /** Looks where what's chosen is, or that it isn't there any more. */
  const measure = useCallback(() => {
    const element = frame.current;
    const { thing } = now.current ?? {};
    const surface = thing?.isConnected ? slideOf(thing) : null;
    if (!element || !thing || !surface) {
      now.current = null;
      setChosen(null);
      return setSeen(null);
    }
    const { scale } = live.current;
    const own = surface.getBoundingClientRect();
    const all = element.getBoundingClientRect();
    const slides = deck.current!.getBoundingClientRect();
    const end = element.querySelector(".slides-more") ?? deck.current!;
    const [left, top] = [
      element.scrollLeft - all.left,
      element.scrollTop - all.top,
    ];
    const next: Seen = {
      ...{ x: own.left + left, y: own.top + top, w: own.width, h: own.height },
      each: scale * PT,
      // What's beyond that isn't to make more room to scroll in.
      most: [
        Math.max(element.clientWidth, slides.right + left + BESIDE),
        end.getBoundingClientRect().bottom + top + UNDER,
      ],
      ...{ box: seenBox(thing, scale), flip: thing.dataset.flip ?? "" },
    };
    setSeen((old) =>
      JSON.stringify(old) === JSON.stringify(next) ? old : next,
    );
  }, [deck, frame]);

  const choose = useCallback(
    (thing: HTMLElement | null, whole = true) => {
      const was = now.current;
      if (was?.thing === thing && was?.whole === whole) return;
      now.current = thing && { thing, whole };
      setChosen(now.current);
      if (was) delete was.thing.dataset.chosen;
      if (thing) thing.dataset.chosen = "";
      measure();
      if (whole) {
        // Nothing is typed any more, and nothing selected.
        const typed = document.activeElement as HTMLElement | null;
        if (deck.current?.contains(typed)) {
          getSelection()?.removeAllRanges();
          typed?.blur();
        }
      }
      const { whole: step, changed } = live.current;
      const left = was && was.thing !== thing ? was.thing : null;
      const { thing: name = "" } = left?.dataset ?? {};
      if (!left?.isConnected || !name.startsWith("+")) return;
      if (isThing(left)) return;
      // A new text box that nothing was written in.
      step("drop", () => left.remove());
      changed();
    },
    [deck, measure],
  );

  // The keys are for what's chosen.
  useLayoutEffect(() => {
    if (chosen?.whole) ring.current?.focus({ preventScroll: true });
  }, [chosen]);
  useLayoutEffect(measure, [measure, scale, asked.opened, asked.size]);
  useEffect(() => {
    const observer = new ResizeObserver(() => now.current && measure());
    for (const one of [frame.current, deck.current])
      if (one) observer.observe(one);
    return () => observer.disconnect();
  }, [deck, frame, measure]);

  /** Has the server say how something on a slide looks that stands so. */
  const lookOf = useCallback(
    async (
      slide: string,
      { thing: id = "", like }: { thing?: string; like?: string },
      stands: { box: number[]; grid?: SlideGrid },
    ): Promise<SlideShape[] | undefined> => {
      const { opened } = live.current;
      // The slides that it's on, and that what it's like is on, if they were added.
      const other = /^s(\+\d+)o/.exec(like ?? "")?.[1];
      const begun = opened.begun(new Set([slide, other ?? slide]));
      const op: ThingOp = id.startsWith("+")
        ? { op: "add_thing", id, slide, ...(like && { like }), ...stands }
        : { op: "put_thing", id, ...stands };
      const { ref, version: base } = opened;
      return (await files.things(ref, { base, ops: [...begun, op] }))[id];
    },
    [],
  );

  /** The same for one that's of another size now, if the page can't know. */
  const learned = useCallback(
    async (thing: HTMLElement) => {
      const { x, y, w, h } = boxOf(thing);
      if (!isAsked(thing, w, h)) return;
      const slide = nameOf(figureOf(thing)!);
      const box = [x, y, w, h];
      // If it can't say, it's shown as the page has it.
      const asked = lookOf(slide, thing.dataset, { box }).catch(() => {});
      const shapes = await asked;
      if (!shapes) return;
      const inner = thing.matches(".slide-group")
        ? shapes.map((one) => ({ ...one, x: one.x - x, y: one.y - y }))
        : shapes;
      learn(thing, { w, h, shapes: inner });
      const is = boxOf(thing);
      if (!thing.isConnected || is.w !== w || is.h !== h) return;
      const { flip = "" } = thing.dataset;
      redraw(thing, { w, h, flip }, live.current.picture);
      live.current.changed();
    },
    [lookOf],
  );

  /** And for tables whose rows or columns are others now, one after the other. */
  const dressing = useRef(false);
  const dressed = useCallback(async () => {
    if (dressing.current) return;
    dressing.current = true;
    const lost = new Set<HTMLElement>();
    const next = () =>
      [
        ...(deck.current?.querySelectorAll<HTMLElement>(
          ".slide-grid[data-asks]",
        ) ?? []),
      ].find((one) => !lost.has(one));
    try {
      for (let table = next(); table; table = next()) {
        const thing = thingOf(table)!;
        const sign = signOf(thing);
        const { x, y, w, h } = boxOf(thing);
        const stands = { box: [x, y, w, h], grid: gridOf(thing) };
        const slide = nameOf(figureOf(thing)!);
        const asked = lookOf(slide, thing.dataset, stands).catch(() => {});
        const [shape] = (await asked) ?? [];
        const { looks, picture, changed } = live.current;
        const known = looks();
        // It looks like what it's beside, until it's asked for again.
        if (!shape || !known) lost.add(table);
        // Changed again or taken back in the meantime, it's another one.
        else if (table.dataset.asks !== undefined && signOf(thing) === sign) {
          dress(thing, shape, known, picture);
          changed();
        }
      }
    } finally {
      dressing.current = false;
    }
  }, [deck, lookOf]);

  /** Puts something somewhere, as one step. */
  const place = useCallback(
    (type: string, change: (box: Box) => Box) => {
      const { thing } = now.current ?? {};
      if (!thing || thing.hasAttribute("data-still")) return;
      const { whole, picture, scale, size, changed } = live.current;
      whole(type, () => {
        const along = lead(thing, picture);
        if (isLine(thing)) letGo(thing, ["start", "end"]);
        put(thing, inReach(change(boxOf(thing)), size), picture);
        fitWords(thing, scale, picture);
        along();
      });
      changed();
      void learned(thing);
    },
    [learned],
  );

  /* Pulled. */

  /** Follows a finger or the mouse until it's let go. `tap` is what's done when it wasn't pulled. */
  const pull = (
    event: Point & {
      pointerId: number;
      pointerType: string;
      altKey: boolean;
    },
    by: Pull,
    tap?: () => void,
  ) => {
    const { holding, size, picture, scale } = live.current;
    let { thing } = now.current!;
    const surface = slideOf(thing)!;
    const at = ({ clientX, clientY }: Point): Step => {
      const { left, top } = surface.getBoundingClientRect();
      return [(clientX - left) / (scale * PT), (clientY - top) / (scale * PT)];
    };
    const from = at(event);
    const began = boxOf(thing);
    // A table may be higher than it says.
    const taller = seenBox(thing, scale).h - began.h;
    const flip = thing.dataset.flip ?? "";
    const others: Edges[] = [
      edgesOf({ x: 0, y: 0, w: size.width, h: size.height, turn: 0 }),
      ...thingsOn(surface)
        .filter((one) => one !== thing && !isLine(one))
        .map((one) => edgesOf(seenBox(one, scale))),
    ];
    const near = NEAR / (scale * PT);
    const still = thing.hasAttribute("data-still");
    let going = false;
    let along = () => {};

    const go = (event: PointerEvent) => {
      if (!going) {
        const { clientX, clientY, pointerType } = event;
        const far = pointerType === "mouse" ? FAR.mouse : FAR.touch;
        const [first, last] = [from, at({ clientX, clientY })];
        const gone = Math.hypot(last[0] - first[0], last[1] - first[1]);
        if (still || gone * scale * PT < far) return;
        going = true;
        if (by === "move") choose(thing);
        holding.begin();
        if (by === "move" && event.altKey) {
          // As in PowerPoint and Keynote: another one goes, and this one stays.
          const copy = copyOf(thing, named());
          surface.append(copy);
          thing = copy;
          choose(copy);
        }
        if (isLine(thing))
          letGo(
            thing,
            by === "start" || by === "end" ? [by] : ["start", "end"],
          );
        along = lead(thing, picture);
      }
      const { box, lines, says, ...more } = pulledTo(at(event), event, {
        ...{ began, taller, from, by, flip, others, near, thing },
      });
      put(thing, inReach(box, size), picture, more.flip);
      if (box.w !== began.w) fitWords(thing, scale, picture);
      along();
      measure();
      setPulling({ by, lines, says });
    };
    const off = new AbortController();
    const end = (done: boolean) => {
      off.abort();
      if (!going) return void (done && tap?.());
      noClick();
      holding.end(done ? "place" : undefined);
      setPulling(null);
      measure();
      if (!done) return;
      live.current.changed();
      void learned(thing);
    };
    const own = (work: (event: PointerEvent) => void) =>
      ((other: PointerEvent) =>
        other.pointerId === event.pointerId && work(other)) as EventListener;
    const { signal } = off;
    addEventListener("pointermove", own(go), { signal });
    addEventListener(
      "pointerup",
      own(() => end(true)),
      { signal },
    );
    addEventListener(
      "pointercancel",
      own(() => end(false)),
      { signal },
    );
    // A second finger makes the slides larger or smaller.
    addEventListener(
      "pointerdown",
      ({ pointerId }) => pointerId !== event.pointerId && end(false),
      { signal },
    );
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

  /* Pressed. */

  const pointer = useRef("mouse");
  const found = ({ clientX, clientY }: Point, surface: HTMLElement | null) =>
    surface &&
    under(surface, clientX, clientY, {
      ...{ scale: live.current.scale, mouse: pointer.current === "mouse" },
    });

  /** Goes on in the words of what's chosen: where it was pressed, or with all of them selected. */
  const enter = useCallback(
    (point?: Point) => {
      const { thing } = now.current ?? {};
      const [text] = thing ? textsIn(thing) : [];
      if (!thing || !text) return;
      if (point) {
        const over = ring.current?.closest<HTMLElement>(".thing-layer");
        over?.style.setProperty("display", "none");
        const at = document.elementFromPoint(point.clientX, point.clientY);
        const own = textsIn(thing).find((one) => one.contains(at));
        caretAt(own ?? text, point.clientX, point.clientY);
        over?.style.removeProperty("display");
      } else {
        text.focus({ preventScroll: true });
        getSelection()!.selectAllChildren(text);
      }
      choose(thing, false);
    },
    [choose],
  );

  /** A place on a slide was pressed. What isn't about its words isn't for the browser. */
  const press = (event: MouseEvent<HTMLElement>) => {
    const target = event.target as Element;
    if (!editable || event.button || target.closest(ELSE)) return;
    const surface = slideOf(target);
    if (surface) live.current.shown(slideNumber(surface));
    const one = found(event, surface);
    if (!one) return choose(null);
    if (one.words) return;
    event.preventDefault();
    choose(one.thing);
    if (pointer.current === "mouse")
      pull({ ...pointed.current!, altKey: event.altKey }, "move");
  };
  const pointed = useRef<Parameters<typeof pull>[0] | null>(null);

  /** What's chosen was pressed, where it is itself or by one of its handles. */
  const hold = (event: React.PointerEvent<HTMLElement>, by: Pull) => {
    if (event.button || !now.current) return;
    pointer.current = event.pointerType;
    const { clientX, clientY, pointerId, pointerType, altKey } = event;
    const at = { clientX, clientY, pointerId, pointerType, altKey };
    if (by !== "move") return pull(at, by);
    const { thing, whole } = now.current;
    // The handle goes when it's chosen, and what's under it isn't meant.
    const taken = () => {
      noClick();
      choose(thing);
    };
    if (!whole) return pull(at, "move", taken);
    const over = () => found(at, slideOf(thing));
    const above = ({ thing: one }: { thing: HTMLElement }) =>
      one !== thing &&
      !!(thing.compareDocumentPosition(one) & Node.DOCUMENT_POSITION_FOLLOWING);
    const other = over();
    // Something smaller that lies over it.
    if (pointerType === "mouse" && other && !other.words && above(other))
      choose(other.thing);
    pull(at, "move", () => {
      const one = over();
      if (one && one.thing !== now.current?.thing && above(one))
        choose(one.thing);
      if (one?.words || one?.thing === now.current?.thing) enter(at);
    });
  };

  /* Keys. */

  const step = (by: Step) =>
    place("nudge", (box) => ({ ...box, x: box.x + by[0], y: box.y + by[1] }));

  /** Says what a key does to what's chosen, if it's one of these. */
  const keyed = (event: KeyboardEvent): (() => void) | null => {
    const { key, altKey, shiftKey } = event;
    const held = event.metaKey || event.ctrlKey;
    const ways: Record<string, Grip> = {
      ...{ ArrowLeft: [-1, 0], ArrowRight: [1, 0] },
      ...{ ArrowUp: [0, -1], ArrowDown: [0, 1] },
    };
    const way = ways[key];
    const { thing } = now.current!;
    if (way) {
      const [x, y] = way;
      const far = held ? LITTLE : NUDGE;
      if (altKey) return x && canTurn(thing) ? () => turn(x * TURN) : null;
      if (!shiftKey) return () => step([x * far, y * far]);
      if (thing.hasAttribute("data-stiff") || isLine(thing)) return () => {};
      return () =>
        place("nudge", (box) => larger(thing, box, x * far, -y * far));
    }
    if (altKey) return null;
    if (key === "ContextMenu" || (key === "F10" && shiftKey))
      return () => card.current?.querySelector("button")?.focus();
    if (held) {
      const act = {
        ...(!shiftKey && { d: () => copy() }),
        "]": () => lay(shiftKey ? "front" : "forward"),
        "}": () => lay("front"),
        "[": () => lay(shiftKey ? "back" : "backward"),
        "{": () => lay("back"),
      }[key.toLowerCase()];
      return act ?? null;
    }
    if (key === "Delete" || key === "Backspace") return drop;
    if (key === "Enter" || key === "F2") return () => enter();
    if (key === "Escape") return () => choose(null);
    if (key === "Tab") return () => next(shiftKey ? -1 : 1);
    return null;
  };

  /* What else is done to it. */

  const turn = (by: number) =>
    place("nudge", (box) => ({ ...box, turn: (box.turn + by + 360) % 360 }));

  const next = (by: 1 | -1) => {
    const { thing } = now.current!;
    const all = thingsOn(slideOf(thing)!);
    const other = all[(all.indexOf(thing) + by + all.length) % all.length]!;
    choose(other);
    other.scrollIntoView({ block: "nearest", inline: "nearest" });
  };

  const drop = () => {
    const { thing } = now.current ?? {};
    if (!thing || thing.hasAttribute("data-still")) return;
    live.current.whole("drop", () => thing.remove());
    choose(null);
    live.current.changed();
  };

  const lay = (to: Layer) => {
    const { thing } = now.current ?? {};
    if (!thing) return;
    live.current.whole("order", () => layTo(thing, to));
    live.current.changed();
  };

  /** Puts something new over all that's on a slide, a little beside what's there already. */
  const add = (surface: HTMLElement, thing: HTMLElement) => {
    const { picture, size, changed, whole } = live.current;
    whole("add", () => {
      const all = thingsOn(surface).map(boxOf);
      let box = boxOf(thing);
      while (all.some(({ x, y }) => near(x, box.x) && near(y, box.y)))
        box = { ...box, x: box.x + NEXT, y: box.y + NEXT };
      put(thing, inReach(box, size), picture);
      surface.append(thing);
      numbered(figureOf(surface)!);
    });
    changed();
  };

  const copy = () => {
    const { thing } = now.current ?? {};
    if (!thing || thing.hasAttribute("data-once")) return;
    const other = copyOf(thing, named());
    add(slideOf(thing)!, other);
    choose(other);
  };

  const surfaceAt = (slide: number) => {
    const figure = figuresIn(deck.current)[slide];
    return figure && surfaceOf(figure);
  };

  /* Copied from one place to another. */

  /** Puts what's chosen on the clipboard, for this deck, and its words for anywhere else. Says
   * whether it's there. */
  const take = (data: DataTransfer) => {
    const { thing, whole } = now.current ?? {};
    if (!thing || !whole) return false;
    const words = textsIn(thing).map((one) => one.innerText.trim());
    data.setData("text/plain", words.join("\n"));
    if (thing.hasAttribute("data-once")) return false;
    kept = {
      mark: `${Math.random()}`,
      of: live.current.opened,
      thing: copyOf(thing, "+"),
    };
    data.setData(KEPT, kept.mark);
    return true;
  };
  /** Puts it on a slide again, or says that it isn't of this deck: then it's a picture at most. */
  const give = (data: DataTransfer, slide: number) => {
    const mine = !!kept && data.getData(KEPT) === kept.mark;
    const surface = surfaceAt(slide);
    if (!mine || !surface) return null;
    if (kept!.of !== live.current.opened)
      return kept!.thing.querySelector<HTMLImageElement>(
        ":scope > .slide-crop > img",
      );
    const thing = copyOf(kept!.thing, named());
    add(surface, thing);
    choose(thing);
    thing.scrollIntoView({ block: "nearest", inline: "nearest" });
    return true;
  };

  /** A new text box in the middle of a slide, with the caret in it. */
  const addText = (slide: number) => {
    const { size, looks } = live.current;
    const known = looks();
    const surface = surfaceAt(slide);
    if (!known || !surface) return;
    const name = nameOf(figureOf(surface)!);
    const [w, h] = [Math.round(size.width * 0.4), 28.8];
    const [x, y] = [(size.width - w) / 2, (size.height - h) / 2];
    const thing = newText(named(), name, { x, y, w, h }, known);
    add(surface, thing);
    choose(thing, false);
    const [text] = textsIn(thing);
    text!.focus({ preventScroll: true });
    getSelection()!.selectAllChildren(text!.querySelector("p")!);
    getSelection()!.collapseToStart();
    thing.scrollIntoView({ block: "nearest" });
    return text;
  };

  /** A new table: in a place that nothing is in yet, or in the middle of a slide. */
  const addTable = async (slide: number, size: [number, number]) => {
    const { opened, size: whole, scale } = live.current;
    const surface = surfaceAt(slide);
    if (!surface) return;
    const wide = (whole.width * 2) / 3;
    const high = size[0] * HIGH;
    const room = roomOn(surface);
    const { x, y, w } = room
      ? boxOf(room)
      : freeOn(surface, [wide, high], whole, scale);
    const name = named();
    const on = nameOf(figureOf(surface)!);
    const grid = gridFor(size, w, named);
    const stands = { box: [x, y, w, high], grid };
    let shape: SlideShape | undefined;
    try {
      [shape] = (await lookOf(on, { thing: name }, stands)) ?? [];
    } catch (error) {
      const said = error instanceof ApiError && error.message;
      return void toast.error(said || "The table couldn’t be added.");
    }
    const { looks, picture, whole: step, phone } = live.current;
    const known = looks();
    // The deck may have been drawn anew meanwhile.
    if (!shape || !known || live.current.opened !== opened) return;
    if (!surface.isConnected) return;
    const at = { ...shape, x, y, w, h: high };
    const thing = newTable(name, on, grid, at, known, picture);
    step("add", () => {
      if (room?.isConnected) room.remove();
      add(surface, thing);
    });
    // A phone's keyboard would only come with the next tap.
    if (phone) choose(thing);
    else goInto(textsIn(thing)[0]!);
    thing.scrollIntoView({ block: "nearest" });
  };

  /** Puts the caret into a cell. */
  const goInto = (cell: HTMLElement) => {
    cell.focus({ preventScroll: true });
    goTo({ p: cell.querySelector("p")!, at: 0 });
    choose(thingOf(cell), false);
  };

  /** Does something to the row or the column that a cell is in. */
  const regrid = (cell: HTMLElement, what: Cells) => {
    const thing = thingOf(cell);
    const { looks, size, whole, changed } = live.current;
    const known = looks();
    if (!thing || !known || thing.hasAttribute("data-still")) return;
    if (isFull(cell as Cell, what))
      return void toast.error("A table on a slide can’t have more than that.");
    if (what === "table" || isWhole(cell as Cell, what)) {
      choose(thing);
      return drop();
    }
    const { x, w } = boxOf(thing);
    // It may get wider as long as there's as much room beside it as on its other side.
    const beside = Math.min(Math.max(x, 0), size.width * MARGIN);
    const most = Math.max(w, size.width - beside - x);
    const slide = nameOf(figureOf(thing)!);
    whole("table", () => {
      const kit = { looks: known, named, slide, most };
      const next = change(cell as Cell, what, kit);
      if (next) goInto(next);
      next?.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
    changed();
    void dressed();
  };

  /** A new picture: in a place that's meant (`into`), about a point on the slide, where there's room
   * for something, or in its middle. */
  const addPicture = (
    slide: number,
    name: string,
    own: Size,
    { point, into }: { point?: Point; into?: HTMLElement } = {},
  ) => {
    const { size, picture, whole } = live.current;
    const surface = surfaceAt(slide);
    if (!surface) return;
    const given = into?.isConnected ? into : null;
    const seat = given ?? (point ? null : seatFor(surface));
    const room = seat
      ? boxOf(seat)
      : { x: 0, y: 0, w: size.width, h: size.height };
    const shares = [room.w / own[0], room.h / own[1]] as const;
    const fills = !!seat && isFilled(seat);
    const less = fills
      ? Math.max(...shares)
      : Math.min(
          seat ? Infinity : 1,
          ...shares.map((one) => one * (seat ? 1 : 0.6)),
        );
    // What there's no room for in a place that it fills isn't seen, on both sides.
    const [w, h] = own.map((one, at) => {
      const all = one * less;
      return fills ? [room.w, room.h][at]! : Math.round(all * 10) / 10;
    }) as Size;
    const over = fills
      ? [w, h].map((one, at) => (1 - one / (own[at]! * less)) / 2)
      : [];
    const cut = over.some((one) => one > 0.001)
      ? [...over, ...over].map((one) => Math.max(0, +one.toFixed(5)))
      : undefined;
    const { left, top } = surface.getBoundingClientRect();
    const each = live.current.scale * PT;
    const [x, y] =
      point && !seat
        ? [(point.clientX - left) / each, (point.clientY - top) / each]
        : [room.x + room.w / 2, room.y + room.h / 2];
    const at = { x: x - w / 2, y: y - h / 2, w, h };
    const thing = newPicture(named(), name, at, picture, cut);
    whole("add", () => {
      seat?.remove();
      add(surface, thing);
    });
    choose(thing);
    thing.scrollIntoView({ block: "nearest" });
    return thing;
  };

  /** Takes a picture out again that the server couldn't take in. */
  const dropPicture = (name: string) => {
    const all = deck.current?.querySelectorAll<HTMLElement>("[data-picture]");
    const { whole, changed } = live.current;
    whole("drop", () => {
      for (const one of all ?? [])
        if (one.dataset.picture === name) one.remove();
    });
    changed();
  };

  const describe = (alt: string) => {
    const { thing } = now.current ?? {};
    const image = thing?.querySelector("img");
    if (!thing || !image) return;
    live.current.whole("describe", () => {
      thing.dataset.alt = alt;
      image.alt = alt;
    });
    live.current.changed();
  };

  return {
    ...{ chosen, seen, pulling, ring, card },
    ...{ measure, choose, press, hold, keyed, enter },
    ...{ drop, lay, copy, describe, addText, addPicture, dropPicture },
    ...{ addTable, regrid, dressed, named, take, give },
    /** A pointer came down on the slides. */
    point: ({
      clientX,
      clientY,
      pointerId,
      pointerType,
      altKey,
    }: React.PointerEvent) => {
      pointer.current = pointerType;
      pointed.current = { clientX, clientY, pointerId, pointerType, altKey };
    },
    /** The caret came into a text. */
    typing: (at: EventTarget) => {
      const thing = thingOf(at as Element);
      if (thing) choose(thing, false);
    },
    /** Whether the mouse is over something that would be pulled there, not typed into. */
    isGrip: (event: Point & { target: EventTarget }) => {
      const at = found(event, slideOf(event.target as Element));
      return !!at && !at.words && !!textsIn(at.thing).length;
    },
    current: now,
  };
}

const slideNumber = (at: HTMLElement) =>
  Number(figureOf(at)?.dataset.index ?? 0);

/** What's pressed for something else: the frame, and what asks for a picture. */
const ELSE = ".thing-layer, .column-line, .slide-seat > button";
/** What was copied last, and what the clipboard has of it. */
const KEPT = "application/x-aether-thing";
let kept: { mark: string; of: Opened; thing: HTMLElement } | null = null;

const near = (one: number, other: number) => Math.abs(one - other) < 1;

/** Where there's room on a slide for something so large: in its middle, or under what's there if
 * that would be covered. */
function freeOn(
  surface: HTMLElement,
  [w, h]: Step,
  { width, height }: { width: number; height: number },
  scale: number,
): At {
  const [x, y] = [(width - w) / 2, (height - h) / 2];
  const others = thingsOn(surface).map((one) => edgesOf(seenBox(one, scale)));
  const covers = others.some(
    (one) =>
      one.x[0] < x + w && one.x[1] > x && one.y[0] < y + h && one.y[1] > y,
  );
  const under = Math.max(...others.map((one) => one.y[1])) + NEXT;
  const fits = covers && under + h + NEXT <= height;
  return { x, y: fits ? under : y, w, h };
}

/** So much wider or higher, from its top left. */
function larger(thing: HTMLElement, box: Box, wide: number, high: number) {
  const { w, h } = box;
  const share = wide ? (w + wide) / w : (h + high) / h;
  const size: Step = isKeeping(thing)
    ? [w * share, h * share]
    : [w + wide, isTable(thing) ? h : h + high];
  return sized(box, [1, 1], size);
}

/** The same box, or as near to it as some of it is still on the slide. */
function inReach(
  box: Box,
  { width, height }: { width: number; height: number },
) {
  const { x, y } = edgesOf(box);
  const back = ([low, high]: readonly [number, number], most: number) =>
    high < SEEN ? SEEN - high : low > most - SEEN ? most - SEEN - low : 0;
  return { ...box, x: box.x + back(x, width), y: box.y + back(y, height) };
}

/** What something is like once it's been pulled to a point. */
function pulledTo(
  to: Step,
  keys: {
    shiftKey: boolean;
    altKey: boolean;
    metaKey: boolean;
    ctrlKey: boolean;
  },
  {
    began,
    taller,
    from,
    by,
    flip,
    others,
    near,
    thing,
  }: {
    began: Box;
    taller: number;
    from: Step;
    by: Pull;
    flip: string;
    others: Edges[];
    near: number;
    thing: HTMLElement;
  },
): { box: Box; flip: string; lines: Line[]; says?: string } {
  const { shiftKey, altKey } = keys;
  // Held, it goes where it's pulled and nowhere else.
  const reach = keys.metaKey || keys.ctrlKey ? 0 : near;
  let step: Step = [to[0] - from[0], to[1] - from[1]];
  if (by === "turn") {
    const turn = turnedTo(began, from, to, shiftKey);
    return { box: { ...began, turn }, flip, lines: [], says: `${turn}°` };
  }
  if (by === "move") {
    if (shiftKey)
      step =
        Math.abs(step[0]) > Math.abs(step[1]) ? [step[0], 0] : [0, step[1]];
    const box = { ...began, x: began.x + step[0], y: began.y + step[1] };
    const own = edgesOf({ ...box, h: box.h + taller });
    const found = inLine(own, others, reach);
    const [x, y] = [box.x + found.step[0], box.y + found.step[1]];
    return { box: { ...box, x, y }, flip, lines: found.lines };
  }
  if (by === "start" || by === "end") {
    const [first, last] = endsOf(began, flip);
    const other = by === "start" ? last : first;
    let end = to;
    let lines: Line[] = [];
    if (shiftKey) end = straight(other, to);
    else {
      const [x, y] = to;
      const found = inLine({ x: [x, x], y: [y, y] }, others, reach);
      end = [x + found.step[0], y + found.step[1]];
      lines = found.lines;
    }
    const now =
      by === "start"
        ? between(end, other, began.turn)
        : between(other, end, began.turn);
    const far = Math.hypot(end[0] - other[0], end[1] - other[1]);
    return { ...now, lines, says: `${inches(far)} in` };
  }
  const [right, down] = by;
  const keep = isKeeping(thing) !== shiftKey && !!right && !!down;
  let box = pulled(began, by, step, { keep, middle: altKey });
  let lines: Line[] = [];
  if (!began.turn) {
    const own = {
      x: right ? [right > 0 ? 2 : 0] : [],
      y: down ? [down > 0 ? 2 : 0] : [],
    };
    const { step: more } = inLine(edgesOf(box), others, reach, own);
    if (keep) {
      // It goes along its diagonal: what's nearer has the say.
      const [across, along] = [more[0] * right, more[1] * down];
      const wide =
        across && (!along || Math.abs(across) < Math.abs(along))
          ? box.w + across
          : along
            ? ((box.h + along) * box.w) / box.h
            : box.w;
      box = sized(began, by, [wide, (wide * began.h) / began.w], altKey);
    } else if (more[0] || more[1])
      box = pulled(began, by, [step[0] + more[0], step[1] + more[1]], {
        middle: altKey,
      });
    ({ lines } = inLine(edgesOf(box), others, 0.03, own));
  }
  const says = `${inches(box.w)} × ${inches(box.h)} in`;
  return { box, flip, lines, says };
}

/** A point to which something goes straight, or half way between that. */
function straight([x, y]: Step, [a, b]: Step): Step {
  const far = Math.hypot(a - x, b - y);
  const eighth = Math.PI / 4;
  const angle = Math.round(Math.atan2(b - y, a - x) / eighth) * eighth;
  return [x + Math.cos(angle) * far, y + Math.sin(angle) * far];
}
