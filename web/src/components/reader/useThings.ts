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
  type SlideSaid,
  type SlideShape,
  type SlideThing,
  type ThingOp,
} from "@/lib/files";
import {
  edgesOf,
  type Box,
  type Edges,
  type Grip,
  type Line,
  type Step,
} from "./boxes";
import type { Box as Cell, Cells } from "./cells";
import { contrast, seenOn } from "./colours";
import type { Opened } from "./deck";
import { figureOf, figuresIn, nameOf, numbered, surfaceOf } from "./figures";
import { ink } from "./format";
import { meaning } from "./lines";
import type { Size } from "./photos";
import { caretAt, under } from "./pointing";
import { inReach, larger, pulledTo, SEEN, type Pull } from "./pulling";
import { noClick } from "./quiet";
import { goTo, lengthIn } from "./shape";
import type { Form } from "./shapes";
import {
  boxOf,
  drawPart,
  isAsked,
  learn,
  paint,
  PT,
  redraw,
  type Paint,
} from "./slide";
import {
  change,
  dress,
  gridFor,
  HIGH,
  isFull,
  isWhole,
  newTable,
  signOf,
} from "./slide-grid";
import type { SlideLooks } from "./slide-looks";
import { MAC } from "./steps";
import {
  asOne,
  calledOf,
  canCopy,
  canFill,
  canGroup,
  canPart,
  canRule,
  canTurn,
  copyOf,
  everyOn,
  grouped,
  inOrder,
  isFilled,
  isKeeping,
  isLine,
  isStiff,
  isStill,
  isTable,
  isThing,
  layTo,
  lead,
  letGo,
  loosen,
  newPicture,
  newShape,
  newText,
  onSlide,
  paintOfAll,
  parted,
  partsOf,
  put,
  roomOn,
  seatFor,
  seenBox,
  slideOf,
  standOf,
  taking,
  textsIn,
  thingOf,
  thingsOn,
  type At,
  type Layer,
  type Stands,
} from "./things";
import { around, inRow, isIn, spread, type Side } from "./together";

/** What stands on a slide is chosen with a click or a tap, and pulled: somewhere else, larger or
 * smaller, or round. Near to being in line with something else it is. The keys are those of
 * PowerPoint. */

/** Things of one slide that are chosen as a whole, the last of them by itself, too; or one that has
 * the caret in its words. */
export type Chosen = {
  thing: HTMLElement;
  all: HTMLElement[];
  whole: boolean;
};
/** Where its slide is seen in the frame and how large a point of it is, in pixels, and how far there
 * is anything to be seen; and where what's chosen is on it, in points: the box around all of it,
 * and that of each. */
export type Seen = At & {
  each: number;
  most: readonly [number, number];
  box: Box;
  all: { box: Box; flip: string }[];
  /** The colours all of them have, if they can have others. */
  paint: Paint | null;
};
/** What's asked about, and what the server says of a group that's taken apart: what was in it, and
 * the lines that hold on to that. */
type Asks = Stands | Extract<ThingOp, { op: "ungroup" }>;
type Apart = {
  parts?: SlideThing[];
  held?: { id: string; start?: string; end?: string }[];
};
/** A frame that's pulled around some things, in pixels of the frame the slides are in. */
type Net = { left: number; top: number; width: number; height: number };
export type Pulling = { by: Pull; lines: Line[]; says?: string };

/** So near to a line it's in it, in pixels. */
const NEAR = 6;
/** So far something has to be pulled before it goes, by a mouse and by a finger. */
const FAR = { mouse: 3, touch: 8 };
/** What an arrow key moves, and with the key held that makes it little. */
const NUDGE = 6;
const LITTLE = 1;
const NEXT = 18;
/** A table that gets more columns leaves so much of a slide's width free beside it. */
const MARGIN = 0.05;
/** So far is a new shape from the one it's put beside, in points. */
const APART = 30;
/** Words that stand out less than this aren't seen (colours.ts). */
const FAINT = 1.9;
/** Room there is on either side of the slides, and under all of them, in pixels (slides.css). */
const BESIDE = 12;
const UNDER = 72;
const TURN = 15;

type Point = { clientX: number; clientY: number };
type Pressed = Point & {
  pointerId: number;
  pointerType: string;
  altKey: boolean;
};
type Keys = { shiftKey: boolean; metaKey: boolean; ctrlKey: boolean };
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
  /** Something stands otherwise now; and all of some texts looks otherwise, too. */
  changed: () => void;
  wrote: (texts: HTMLElement[]) => void;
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
  const [net, setNet] = useState<Net | null>(null);
  /** With a finger there's no key to hold: a tap on something chooses it, too, from now on. */
  const [more, setMore] = useState(false);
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
    const was = now.current?.all ?? [];
    const all = was.filter((one) => one.isConnected && slideOf(one));
    const surface = all[0] && slideOf(all[0]);
    if (!element || !surface) {
      now.current = null;
      setChosen(null);
      setMore(false);
      return setSeen(null);
    }
    if (all.length < was.length) {
      now.current = { ...now.current!, all, thing: all.at(-1)! };
      setChosen(now.current);
    }
    const { scale } = live.current;
    const own = surface.getBoundingClientRect();
    const whole = element.getBoundingClientRect();
    const slides = deck.current!.getBoundingClientRect();
    const end = element.querySelector(".slides-more") ?? deck.current!;
    const [left, top] = [
      element.scrollLeft - whole.left,
      element.scrollTop - whole.top,
    ];
    const boxes = all.map((one) => seenBox(one, scale));
    const next: Seen = {
      ...{ x: own.left + left, y: own.top + top, w: own.width, h: own.height },
      each: scale * PT,
      // What's beyond that isn't to make more room to scroll in.
      most: [
        Math.max(element.clientWidth, slides.right + left + BESIDE),
        end.getBoundingClientRect().bottom + top + UNDER,
      ],
      box: boxes.length > 1 ? around(boxes) : boxes[0]!,
      all: boxes.map((box, at) => ({
        box,
        flip: all[at]!.dataset.flip ?? "",
      })),
      paint: paintOfAll(all),
    };
    setSeen((old) =>
      JSON.stringify(old) === JSON.stringify(next) ? old : next,
    );
  }, [deck, frame]);

  const choose = useCallback(
    (next: HTMLElement | HTMLElement[] | null, whole = true) => {
      const was = now.current;
      const all = next ? [next].flat() : [];
      const thing = all.at(-1);
      const before = was?.all ?? [];
      const same =
        before.length === all.length &&
        before.every((one, at) => one === all[at]);
      if (same && (!was || was.whole === whole)) return;
      now.current = thing ? { thing, all, whole } : null;
      setChosen(now.current);
      if (!thing) setMore(false);
      const gone = before.filter((one) => !all.includes(one));
      for (const one of gone) delete one.dataset.chosen;
      for (const one of all) one.dataset.chosen = "";
      measure();
      if (whole) {
        // Nothing is typed any more, and nothing selected.
        const typed = document.activeElement as HTMLElement | null;
        if (deck.current?.contains(typed)) {
          getSelection()?.removeAllRanges();
          typed?.blur();
        }
      }
      // New text boxes that nothing was written in.
      const bare = gone.filter(
        (one) =>
          one.isConnected &&
          one.dataset.thing?.startsWith("+") &&
          !isThing(one),
      );
      if (!bare.length) return;
      const { whole: step, changed } = live.current;
      step("drop", () => bare.forEach((one) => one.remove()));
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

  /** Has the server say how some things on a slide look that stand so, by their names; and the
   * `levels` of what's written in new ones. */
  const lookOf = useCallback(async (slide: string, ops: Asks[]) => {
    const { opened } = live.current;
    // The slides that they're on, and that what they're like is on, if those were added.
    const others = ops.flatMap((op) => {
      const like = "like" in op ? op.like : undefined;
      return /^s(\+\d+)o/.exec(like ?? "")?.[1] ?? [];
    });
    const begun = opened.begun(new Set([slide, ...others]));
    // What was in a group is known to the server once that has been taken apart.
    const around = ops.flatMap(({ id }) => {
      const steps = id.startsWith("+") ? [] : id.split(".").slice(0, -1);
      return steps.map((_, at) => steps.slice(0, at + 1).join("."));
    });
    const apart = [...new Set(around)].map((id) => ({
      ...{ op: "ungroup" as const, id },
    }));
    const { ref, version: base } = opened;
    return files.things(ref, { base, ops: [...begun, ...apart, ...ops] });
  }, []);

  /** The same for those that are of another size now, if the page can't know. */
  const learned = useCallback(
    async (all: Iterable<HTMLElement>) => {
      // Of a group that was made here it's what's in it that may look otherwise.
      const apart = (thing: HTMLElement): HTMLElement[] => {
        const parts = partsOf(thing);
        return parts.length ? parts.flatMap(apart) : [thing];
      };
      const asked = [...all].flatMap(apart).flatMap((thing) => {
        const box = onSlide(thing);
        return isAsked(thing, box.w, box.h) ? [{ thing, ...box }] : [];
      });
      if (!asked.length) return;
      const slide = nameOf(figureOf(asked[0]!.thing)!);
      const ops = asked.map(({ thing }) => standOf(thing, slide));
      // If it can't say, they're shown as the page has them.
      const told = await lookOf(slide, ops).catch(() => null);
      let others = false;
      for (const { thing, x, y, w, h } of asked) {
        const shapes = told?.[calledOf(thing)];
        if (!shapes?.length) continue;
        const inner = thing.matches(".slide-group")
          ? shapes.map((one) => ({ ...one, x: one.x - x, y: one.y - y }))
          : shapes;
        learn(thing, { w, h, shapes: inner });
        const is = boxOf(thing);
        if (!thing.isConnected || is.w !== w || is.h !== h) continue;
        const { flip = "" } = thing.dataset;
        redraw(thing, { w, h, flip }, live.current.picture);
        others = true;
      }
      if (others) live.current.changed();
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
        const slide = nameOf(figureOf(thing)!);
        const asked = lookOf(slide, [standOf(thing, slide)]).catch(() => null);
        const [shape] = (await asked)?.[thing.dataset.thing!] ?? [];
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

  /** Puts what's chosen somewhere, as one step: `change` says where the box around it goes. */
  const place = useCallback(
    (type: string, change: (box: Box) => Box) => {
      const { all = [] } = now.current ?? {};
      if (!all.length || all.some(isStill)) return;
      const { whole, picture, scale, size, changed } = live.current;
      whole(type, () => {
        const { box, to } = asOne(all, picture, scale);
        loosen(all);
        to(inReach(change(box), size));
      });
      changed();
      void learned(new Set([...all, ...lead(all, picture).led]));
    },
    [learned],
  );
  /** Has each of them go so far by itself. */
  const go = (all: HTMLElement[], steps: Step[]) => {
    const { whole, picture, scale, changed } = live.current;
    whole("arrange", () => {
      const to = taking(all, picture, scale);
      loosen(all);
      to((was, one) => {
        const [x, y] = steps[all.indexOf(one)]!;
        return { ...was, x: was.x + x, y: was.y + y };
      });
    });
    changed();
  };

  /* Pulled. */

  /** Follows a finger or the mouse until it's let go. `end` is told whether that was the end of
   * it, and not given up. */
  const follow = (
    pointerId: number,
    go: (event: PointerEvent) => void,
    end: (done: boolean) => void,
  ) => {
    const off = new AbortController();
    const { signal } = off;
    const over = (done: boolean) => {
      off.abort();
      end(done);
    };
    const own = (work: (event: PointerEvent) => void) =>
      ((other: PointerEvent) =>
        other.pointerId === pointerId && work(other)) as EventListener;
    addEventListener("pointermove", own(go), { signal });
    addEventListener(
      "pointerup",
      own(() => over(true)),
      { signal },
    );
    addEventListener(
      "pointercancel",
      own(() => over(false)),
      { signal },
    );
    // A second finger makes the slides larger or smaller.
    addEventListener(
      "pointerdown",
      (other) => other.pointerId !== pointerId && over(false),
      { signal },
    );
    addEventListener(
      "keydown",
      (event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        over(false);
      },
      { signal, capture: true },
    );
  };
  /** Whether it's gone far enough to have been meant. */
  const isFar = (from: Point, to: Point, pointerType: string) =>
    Math.hypot(to.clientX - from.clientX, to.clientY - from.clientY) >=
    (pointerType === "mouse" ? FAR.mouse : FAR.touch);

  /** Pulls what's chosen. `tap` is what's done when it wasn't pulled. */
  const pull = (event: Pressed, by: Pull, tap?: () => void) => {
    const { holding, size, picture, scale } = live.current;
    let { all } = now.current!;
    const surface = slideOf(all[0]!)!;
    const at = ({ clientX, clientY }: Point): Step => {
      const { left, top } = surface.getBoundingClientRect();
      return [(clientX - left) / (scale * PT), (clientY - top) / (scale * PT)];
    };
    const from = at(event);
    const [thing] = all;
    const one = all.length === 1;
    let held = asOne(all, picture, scale);
    const began = held.box;
    // A table may be higher than it says.
    const taller = one ? seenBox(thing!, scale).h - began.h : 0;
    const flip = (one && thing!.dataset.flip) || "";
    const keeps = !one || isKeeping(thing!);
    const others: Edges[] = [
      edgesOf({ x: 0, y: 0, w: size.width, h: size.height, turn: 0 }),
      ...thingsOn(surface)
        .filter((other) => !all.includes(other) && !isLine(other))
        .map((other) => edgesOf(seenBox(other, scale))),
    ];
    const near = NEAR / (scale * PT);
    const still = all.some(isStill);
    let going = false;

    const go = (now: PointerEvent) => {
      if (!going) {
        if (still || !isFar(event, now, now.pointerType)) return;
        going = true;
        if (by === "move") choose(all);
        holding.begin();
        if (by === "move" && now.altKey && all.every(canCopy)) {
          // As in PowerPoint and Keynote: others go, and these stay.
          all = copies(inOrder(all));
          surface.append(...all);
          choose(all);
        }
        held = asOne(all, picture, scale);
        if (by === "start" || by === "end") letGo(thing!, [by]);
        else loosen(all);
      }
      const { box, lines, says, ...more } = pulledTo(at(now), now, {
        ...{ began, taller, from, by, flip, others, near, keeps },
        always: !one,
      });
      held.to(inReach(box, size), more.flip);
      measure();
      setPulling({ by, lines, says });
    };
    follow(event.pointerId, go, (done) => {
      if (!going) return void (done && tap?.());
      noClick();
      holding.end(done ? "place" : undefined);
      setPulling(null);
      measure();
      if (!done) return;
      live.current.changed();
      void learned(new Set([...all, ...lead(all, picture).led]));
    });
  };

  /** Pulls a frame around things from a place where nothing is: what's altogether in it is chosen,
   * and what was `kept`. */
  const cast = (
    event: Pressed,
    surface: HTMLElement,
    kept: HTMLElement[],
    tap?: () => void,
  ) => {
    const { scale } = live.current;
    const inFrame = ({ clientX, clientY }: Point): Step => {
      const element = frame.current!;
      const { left, top } = element.getBoundingClientRect();
      return [
        clientX - left + element.scrollLeft,
        clientY - top + element.scrollTop,
      ];
    };
    const [a, b] = inFrame(event);
    const boxes = thingsOn(surface).map(
      (one) => [one, seenBox(one, scale)] as const,
    );
    let going = false;
    const go = (now: PointerEvent) => {
      going ||= isFar(event, now, "mouse");
      if (!going) return;
      const [c, d] = inFrame(now);
      const [left, top] = [Math.min(a, c), Math.min(b, d)];
      const [width, height] = [Math.abs(c - a), Math.abs(d - b)];
      setNet({ left, top, width, height });
      const [x, y] = inFrame({
        clientX: surface.getBoundingClientRect().left,
        clientY: surface.getBoundingClientRect().top,
      });
      const each = scale * PT;
      const within: Edges = {
        x: [(left - x) / each, (left + width - x) / each],
        y: [(top - y) / each, (top + height - y) / each],
      };
      const caught = boxes.flatMap(([one, box]) =>
        !kept.includes(one) && isIn(box, within) ? [one] : [],
      );
      choose([...kept, ...caught]);
    };
    follow(event.pointerId, go, (done) => {
      setNet(null);
      if (!done) choose(kept);
      else if (!going) tap?.();
    });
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
      const { thing, all = [] } = now.current ?? {};
      const [text] = thing && all.length === 1 ? textsIn(thing) : [];
      if (!thing || !text) return;
      if (point) enterAt(thing, point, ring.current);
      else {
        text.focus({ preventScroll: true });
        const [p, ...more] = text.querySelectorAll("p");
        // Without words yet, those that come look as it's been said for them.
        if (p && !more.length && !lengthIn(p)) goTo({ p, at: 0 });
        else getSelection()!.selectAllChildren(text);
      }
      choose(thing, false);
    },
    [choose],
  );

  /** Chooses one more, or that one no more. They're all on one slide. */
  const toggle = (thing: HTMLElement) => {
    const { all = [] } = now.current ?? {};
    if (all.includes(thing)) return choose(all.filter((one) => one !== thing));
    const beside = all.filter((one) => slideOf(one) === slideOf(thing));
    choose([...beside, thing]);
  };
  /** Whether what's pressed is meant beside what's chosen already. */
  const isMore = (event: Keys) =>
    event.shiftKey ||
    event.metaKey ||
    (event.ctrlKey && !MAC) ||
    (more && pointer.current !== "mouse");

  /** A place on a slide was pressed. What isn't about its words isn't for the browser. */
  const press = (event: MouseEvent<HTMLElement>) => {
    const target = event.target as Element;
    if (!editable || event.button || target.closest(ELSE)) return;
    const surface = slideOf(target);
    if (surface) live.current.shown(slideNumber(surface));
    const one = found(event, surface);
    const mouse = pointer.current === "mouse";
    const at = { ...pointed.current!, altKey: event.altKey };
    const text = one && textsIn(one.thing).find((box) => isTyped(box));
    // With the same key a link is followed.
    if (!event.shiftKey && (event.metaKey || event.ctrlKey))
      if (target.closest("a")) return;
    if (isMore(event)) {
      // Where it's being typed, more of that is selected.
      if (one?.words && text) return;
      event.preventDefault();
      const { all = [], whole } = now.current ?? {};
      if (one) toggle(one.thing);
      else if (mouse && surface) cast(at, surface, whole ? all : []);
      else setMore(false);
      return;
    }
    if (!one) {
      choose(null);
      if (!surface) return;
      // The browser would look for the next text to put the caret in.
      event.preventDefault();
      if (mouse) cast(at, surface, []);
      return;
    }
    if (one.words) {
      if (!mouse || !one.weak || text) return;
      // Beside the words of a box that isn't seen, it may be a frame that's wanted.
      event.preventDefault();
      return cast(at, surface!, [], () => enterAt(one.thing, at));
    }
    event.preventDefault();
    choose(one.thing);
    if (mouse) pull(at, "move");
  };
  const pointed = useRef<Pressed | null>(null);

  /** What's chosen was pressed: one of its handles, or itself (`own`, of several). */
  const hold = (
    event: React.PointerEvent<HTMLElement>,
    by: Pull,
    own?: HTMLElement,
  ) => {
    if (event.button || !now.current) return;
    pointer.current = event.pointerType;
    const { clientX, clientY, pointerId, pointerType, altKey } = event;
    const at = { clientX, clientY, pointerId, pointerType, altKey };
    const { all, whole } = now.current;
    const thing = own ?? now.current.thing;
    const mouse = pointerType === "mouse";
    // What a finger touched is done with: what the browser tells of a mouse after that isn't meant.
    const once = (work: () => void) => () => {
      noClick();
      work();
    };
    const over = () => found(at, slideOf(thing));
    if (by !== "move")
      // Something small is under a finger's handles: only touched there, it's what's meant.
      return pull(at, by, () => {
        const own = over()?.thing === thing && by !== "turn";
        if (whole && own && !mouse && all.length === 1) enter(at);
      });
    if (!whole)
      return pull(
        at,
        "move",
        once(() => choose(thing)),
      );
    const above = ({ thing: one }: { thing: HTMLElement }) =>
      one !== thing &&
      !!(thing.compareDocumentPosition(one) & Node.DOCUMENT_POSITION_FOLLOWING);
    const other = over();
    const there = other && above(other) ? other.thing : thing;
    if (isMore(event)) {
      if (mouse) return toggle(there);
      return pull(
        at,
        "move",
        once(() => toggle(there)),
      );
    }
    // Something smaller that lies over it.
    if (mouse && there !== thing && !other!.words && !all.includes(there))
      choose(there);
    if (all.length > 1 && now.current.all === all)
      return pull(
        at,
        "move",
        once(() => choose(there)),
      );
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
    const { thing, all } = now.current!;
    const one = all.length === 1;
    if (way) {
      const [x, y] = way;
      const far = held ? LITTLE : NUDGE;
      if (altKey) return x && all.every(canTurn) ? () => turn(x * TURN) : null;
      if (!shiftKey) return () => step([x * far, y * far]);
      if (all.some(isStiff) || (one && isLine(thing))) return () => {};
      const as = { keeps: !one || isKeeping(thing), lies: isTable(thing) };
      return () =>
        place("nudge", (box) => larger(box, [x * far, -y * far], as));
    }
    // With Alt a Mac makes another letter of it.
    if (held && event.code === "KeyG")
      return shiftKey ? () => void ungroup() : group;
    if (altKey) return null;
    if (key === "ContextMenu" || (key === "F10" && shiftKey))
      return () => card.current?.querySelector("button")?.focus();
    if (held) {
      const act = {
        ...(!shiftKey && { d: copy, a: () => chooseAll(figureOf(thing)!) }),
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

  /** Whether a key is for the words of what's chosen: one that writes something goes into them, in
   * place of what's there, as in PowerPoint. */
  const typed = ({ key, metaKey, ctrlKey, altKey }: KeyboardEvent) => {
    const { thing, all = [] } = now.current ?? {};
    // Letters may be made of several keys.
    const writes = [...key].length === 1 || /^(Dead|Process)$/.test(key);
    if (!thing || !writes || metaKey || ctrlKey || altKey) return false;
    if (all.length > 1 || textsIn(thing).length !== 1) return false;
    enter();
    return true;
  };

  /* What else is done to it. */

  /** Each about its own middle. */
  const turn = (by: number) => {
    const { all = [] } = now.current ?? {};
    const { whole, picture, scale, changed } = live.current;
    if (!all.length || all.some(isStill)) return;
    whole("nudge", () => {
      const to = taking(all, picture, scale);
      loosen(all);
      to((was) => ({ ...was, turn: (was.turn + by + 360) % 360 }));
    });
    changed();
  };

  const next = (by: 1 | -1) => {
    const { thing } = now.current!;
    const all = thingsOn(slideOf(thing)!);
    const other = all[(all.indexOf(thing) + by + all.length) % all.length]!;
    choose(other);
    other.scrollIntoView({ block: "nearest", inline: "nearest" });
  };

  /** All that stands on a slide. */
  const chooseAll = (figure: Element) => {
    const surface = surfaceOf(figure as HTMLElement);
    if (surface) choose(thingsOn(surface));
    // They may have been already.
    ring.current?.focus({ preventScroll: true });
  };

  const drop = () => {
    const all = (now.current?.all ?? []).filter((one) => !isStill(one));
    if (!all.length) return;
    live.current.whole("drop", () => all.forEach((one) => one.remove()));
    choose(null);
    live.current.changed();
  };

  const lay = (to: Layer) => {
    const { all } = now.current ?? {};
    if (!all) return;
    live.current.whole("order", () => layTo(all, to));
    live.current.changed();
  };

  /** Those that go by themselves when what's chosen is put in line: not the lines between them. */
  const apart = () => {
    const { all = [] } = now.current ?? {};
    if (!all.length || all.some(isStill)) return [];
    const { led } = lead(all, live.current.picture);
    return all.filter((one) => !led.has(one));
  };
  const seenOf = (all: HTMLElement[]) =>
    all.map((one) => seenBox(one, live.current.scale));
  /** Puts them in line with each other, or one with its slide. */
  const row = (way: keyof Edges, side: Side) => {
    const all = apart();
    if (!all.length) return;
    const { width: w, height: h } = live.current.size;
    const slide = all.length > 1 ? undefined : { x: 0, y: 0, w, h, turn: 0 };
    go(all, inRow(seenOf(all), way, side, slide));
  };
  /** Has them be as far from each other. */
  const even = (way: keyof Edges) => {
    const all = apart();
    if (all.length > 2) go(all, spread(seenOf(all), way));
  };

  /** Puts something new over all that's on a slide, a little beside what's there already. */
  const add = (surface: HTMLElement, all: HTMLElement[]) => {
    const { picture, size, changed, whole } = live.current;
    whole("add", () => {
      const there = thingsOn(surface).map(boxOf);
      const boxes = all.map(boxOf);
      const isTaken = (by: number) =>
        boxes.every((box) =>
          there.some(({ x, y }) => near(x, box.x + by) && near(y, box.y + by)),
        );
      let by = 0;
      while (isTaken(by)) by += NEXT;
      const from = around(boxes);
      const to = inReach({ ...from, x: from.x + by, y: from.y + by }, size);
      all.forEach((one, at) => {
        const { x, y } = boxes[at]!;
        const box = { x: x + to.x - from.x, y: y + to.y - from.y };
        put(one, { ...boxes[at]!, ...box }, picture);
      });
      surface.append(...all);
      numbered(figureOf(surface)!);
    });
    changed();
  };

  /** Others like some, from the lowest, that go their own way. A line between two of them is one
   * between theirs. */
  const copies = (all: HTMLElement[], name = named) => {
    const names = new Map<string | undefined, string>();
    const own = all.flatMap((one) => [one, ...everyOn(one)]);
    const copied = new Map<string, HTMLElement>();
    const made = all.map((one) =>
      copyOf(one, name, (old, copy) => {
        names.set(old, calledOf(copy));
        copied.set(old, copy);
      }),
    );
    for (const one of own)
      for (const end of ["start", "end"] as const) {
        const held = names.get(one.dataset[end]);
        if (held) copied.get(calledOf(one))!.dataset[end] = held;
      }
    return made;
  };

  const copy = () => {
    const { all = [] } = now.current ?? {};
    if (!all.length || !all.every(canCopy)) return;
    const others = copies(inOrder(all));
    add(slideOf(all[0]!)!, others);
    choose(others);
  };

  /** Has what's chosen be one from now on. */
  const group = () => {
    const { all = [] } = now.current ?? {};
    if (!canGroup(all)) return;
    const { whole, scale, changed } = live.current;
    let one: HTMLElement;
    whole("group", () => (one = grouped(inOrder(all), named(), scale)));
    choose(one!);
    changed();
  };

  /** Takes what's chosen apart, and chooses all that was in it. Of a group that the deck came with
   * the server says how that stands by itself. */
  const ungroup = async () => {
    const { thing, all = [] } = now.current ?? {};
    if (!thing || all.length > 1 || !canPart(thing)) return;
    const { whole, changed } = live.current;
    if (partsOf(thing).length) {
      let parts: HTMLElement[] = [];
      whole("ungroup", () => (parts = parted(thing)));
      choose(parts);
      return changed();
    }
    const { opened } = live.current;
    const surface = slideOf(thing)!;
    const slide = nameOf(figureOf(thing)!);
    const { box, flip } = thing.dataset;
    const id = calledOf(thing);
    let told: Awaited<ReturnType<typeof lookOf>>;
    try {
      told = await lookOf(slide, [
        { ...standOf(thing, slide), turn: boxOf(thing).turn, flip: flip ?? "" },
        { op: "ungroup", id },
      ]);
    } catch (error) {
      const said = error instanceof ApiError && error.message;
      return void toast.error(said || "That couldn’t be taken apart.");
    }
    // It may be somewhere else meanwhile, or gone.
    const same = thing.dataset.box === box && thing.dataset.flip === flip;
    if (!thing.isConnected || !same || live.current.opened !== opened) return;
    const { parts = [], held = [] } = told as unknown as Apart;
    const about = parts.filter((one) =>
      /^\.\d+$/.test(one.id.slice(id.length)),
    );
    const elements = [
      ...thing.querySelectorAll<HTMLElement>(":scope > .slide-shape"),
    ];
    const shapes = about.map((one) => told[one.id] ?? []);
    if (!about.length || shapes.flat().length !== elements.length)
      return void toast.error("That can only be taken apart in PowerPoint.");
    const { like } = thing.dataset;
    const names = new Map(
      about.map((one) => [one.id, like ? named() : one.id]),
    );
    let made: HTMLElement[] = [];
    whole("ungroup", () => {
      // Those that hold on to something in it hold on to that, and others let go.
      for (const line of everyOn(surface)) {
        const mine = held.find((one) => one.id === calledOf(line));
        for (const end of ["start", "end"] as const) {
          if (line.dataset[end] !== id) continue;
          const now = names.get(mine?.[end] ?? "");
          if (now) line.dataset[end] = now;
          else delete line.dataset[end];
        }
      }
      made = about.map((one, at) => {
        const own = elements.splice(0, shapes[at]!.length);
        const part = drawPart(one, shapes[at]!, own, live.current.picture);
        const name = names.get(one.id)!;
        const index = one.id.slice(id.length + 1);
        part.dataset.thing = name;
        for (const end of ["start", "end"] as const) {
          const now = names.get(part.dataset[end] ?? "");
          if (now) part.dataset[end] = now;
          else delete part.dataset[end];
        }
        if (!like) return part;
        part.dataset.like = `${like}.${index}`;
        for (const { dataset } of textsIn(part))
          dataset.cell = `${name}:${dataset.first}`;
        return part;
      });
      if (!like) {
        const said = about.map((one) => one.id.slice(id.length + 1)).join();
        const was = surface.dataset.apart;
        surface.dataset.apart = `${was ? `${was} ` : ""}${id}=${said}`;
      }
      thing.replaceWith(...made);
    });
    choose(made);
    changed();
  };

  const surfaceAt = (slide: number) => {
    const figure = figuresIn(deck.current)[slide];
    return figure && surfaceOf(figure);
  };

  /* Copied from one place to another. */

  /** Puts what's chosen on the clipboard, for this deck, and its words for anywhere else. Says
   * whether it's there. */
  const take = (data: DataTransfer) => {
    const { all = [], whole } = now.current ?? {};
    if (!all.length || !whole) return false;
    const own = inOrder(all);
    const words = own.flatMap(textsIn).map((one) => one.innerText.trim());
    data.setData("text/plain", words.join("\n"));
    if (!own.every(canCopy)) return false;
    let at = 0;
    kept = {
      mark: `${Math.random()}`,
      of: live.current.opened,
      all: copies(own, () => `+${at++}`),
    };
    data.setData(KEPT, kept.mark);
    return true;
  };
  /** Puts it on a slide again, or says that it isn't of this deck: then it's a picture at most. */
  const give = (data: DataTransfer, slide: number) => {
    const mine = !!kept && data.getData(KEPT) === kept.mark;
    const surface = surfaceAt(slide);
    if (!mine || !surface) return null;
    const { of, all } = kept!;
    if (of !== live.current.opened)
      return all[0]!.querySelector<HTMLImageElement>(
        ":scope > .slide-crop > img",
      );
    const fresh = copies(all);
    add(surface, fresh);
    choose(fresh);
    fresh.at(-1)!.scrollIntoView({ block: "nearest", inline: "nearest" });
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
    add(surface, [thing]);
    choose(thing, false);
    const [text] = textsIn(thing);
    text!.focus({ preventScroll: true });
    getSelection()!.selectAllChildren(text!.querySelector("p")!);
    getSelection()!.collapseToStart();
    thing.scrollIntoView({ block: "nearest" });
    return text;
  };

  /** Puts something new on a slide that only the server knows the look of: `make` draws it once
   * that has been said. */
  const addAsked = async (
    surface: HTMLElement,
    at: At,
    more: Pick<Extract<ThingOp, { op: "add_thing" }>, "grid" | "shape">,
    make: (
      name: string,
      slide: string,
      told: { shape: SlideShape; levels: SlideSaid[][] },
      looks: SlideLooks,
    ) => HTMLElement,
    room?: HTMLElement | null,
  ) => {
    const { opened } = live.current;
    const [id, slide] = [named(), nameOf(figureOf(surface)!)];
    const box = [at.x, at.y, at.w, at.h];
    const op = { op: "add_thing" as const, id, slide, box, ...more };
    let told: Awaited<ReturnType<typeof lookOf>>;
    try {
      told = await lookOf(slide, [op]);
    } catch (error) {
      const said = error instanceof ApiError && error.message;
      return void toast.error(said || "That couldn’t be added.");
    }
    const { looks, whole } = live.current;
    const [[shape] = [], known] = [told[id], looks()];
    // The deck may have been drawn anew meanwhile.
    if (!shape || !known || live.current.opened !== opened) return;
    if (!surface.isConnected) return;
    const levels = (told.levels ?? []) as unknown as SlideSaid[][];
    const thing = make(
      id,
      slide,
      { shape: { ...shape, ...at }, levels },
      known,
    );
    whole("add", () => {
      if (room?.isConnected) room.remove();
      add(surface, [thing]);
    });
    return thing;
  };

  /** A new table: in a place that nothing is in yet, or in the middle of a slide. */
  const addTable = async (slide: number, size: [number, number]) => {
    const { size: whole, scale, picture, phone } = live.current;
    const surface = surfaceAt(slide);
    if (!surface) return;
    const h = size[0] * HIGH;
    const room = roomOn(surface);
    const { x, y, w } = room
      ? boxOf(room)
      : freeOn(surface, [(whole.width * 2) / 3, h], whole, scale);
    const grid = gridFor(size, w, named);
    const thing = await addAsked(
      ...([surface, { x, y, w, h }, { grid }] as const),
      (name, on, { shape }, looks) =>
        newTable(name, on, grid, shape, looks, picture),
      room,
    );
    if (!thing) return;
    // A phone's keyboard would only come with the next tap.
    if (phone) choose(thing);
    else goInto(textsIn(thing)[0]!);
    thing.scrollIntoView({ block: "nearest" });
  };

  /** A new shape: beside what's chosen on that slide, so that one follows the other, or else in its
   * middle. What's typed next is written in it. */
  const addShape = async (slide: number, { form, size: own }: Form) => {
    const { size: whole, picture } = live.current;
    const surface = surfaceAt(slide);
    if (!surface) return;
    const [w, h] = own.map((one) => (one * whole.width) / 960) as Size;
    const { thing: chosen } = now.current ?? {};
    const beside = chosen && slideOf(chosen) === surface ? chosen : null;
    const thing = await addAsked(
      ...([surface, besideOf(beside, [w, h], whole), { shape: form }] as const),
      (name, on, { shape, levels }, looks) =>
        newShape(name, form, on, shape, levels, looks, picture),
    );
    if (!thing) return;
    choose(thing);
    thing.scrollIntoView({ block: "nearest", inline: "nearest" });
  };

  /** Gives what's chosen other colours. Words that wouldn't be seen on what's behind them any more
   * have another one from now on, too. */
  const dye = (more: Paint) => {
    const { fill } = more;
    const can = fill === undefined ? canRule : canFill;
    const all = (now.current?.all ?? []).filter(can);
    const { looks, picture, whole, changed } = live.current;
    const known = looks();
    if (!all.length || !known) return;
    const texts: HTMLElement[] = [];
    whole("paint", () => {
      for (const thing of all) {
        paint(thing, more, picture);
        for (const text of fill?.startsWith("#") ? textsIn(thing) : []) {
          if (isSeen(text, known, fill!)) continue;
          const color = seenOn(fill!, paletteOf(thing));
          meaning(text, () => ink(text, known, { color }));
          texts.push(text);
        }
      }
    });
    if (texts.length) live.current.wrote(texts);
    else changed();
  };
  const paletteOf = (thing: HTMLElement) =>
    live.current.opened.slides.get(nameOf(figureOf(thing)!))?.palette;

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
    if (!thing || !known || isStill(thing)) return;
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
      add(surface, [thing]);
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
    ...{ chosen, seen, pulling, net, ring, card },
    ...{ measure, choose, chooseAll, press, hold, keyed, enter },
    ...{ drop, lay, row, even, copy, describe, more, setMore },
    ...{ group, ungroup },
    ...{ addText, addPicture, dropPicture },
    ...{ addTable, addShape, regrid, dressed, dye, paletteOf, typed },
    ...{ named, take, give },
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

/** Whether something is being typed into a text. */
const isTyped = (text: HTMLElement) => text.contains(document.activeElement);

/** Puts the caret among the words of something, where it's pressed. What lies `over` the slides
 * isn't meant. */
function enterAt(thing: HTMLElement, point: Point, over?: HTMLElement | null) {
  const layer = over?.closest<HTMLElement>(".thing-layer");
  layer?.style.setProperty("display", "none");
  const { clientX, clientY } = point;
  const at = document.elementFromPoint(clientX, clientY);
  const texts = textsIn(thing);
  const own = texts.find((one) => one.contains(at)) ?? texts[0];
  if (own) caretAt(own, clientX, clientY);
  layer?.style.removeProperty("display");
}

/** What's pressed for something else: the frame, and what asks for a picture. */
const ELSE = ".thing-layer, .column-line, .slide-seat > button";
/** What was copied last, from the lowest, and what the clipboard has of it. */
const KEPT = "application/x-aether-thing";
let kept: { mark: string; of: Opened; all: HTMLElement[] } | null = null;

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

/** Where something new stands beside something else: right of it or, if there's no room, under it;
 * and in the middle of the slide without any. */
function besideOf(
  thing: HTMLElement | null,
  [w, h]: Size,
  { width, height }: { width: number; height: number },
): At {
  const middle = { x: (width - w) / 2, y: (height - h) / 2, w, h };
  if (!thing) return middle;
  const { x, y } = edgesOf(boxOf(thing));
  const at = (span: readonly [number, number], long: number) =>
    (span[0] + span[1] - long) / 2;
  if (x[1] + APART + w + SEEN <= width)
    return { ...middle, x: x[1] + APART, y: at(y, h) };
  if (y[1] + APART + h + SEEN <= height)
    return { ...middle, x: at(x, w), y: y[1] + APART };
  return middle;
}

/** Whether all words of a text are seen on what it's filled with now. */
const isSeen = (text: HTMLElement, looks: SlideLooks, fill: string) =>
  [...text.querySelectorAll<HTMLElement>("p")].every((p) => {
    const usual = looks.of(p).look.color ?? "#000000";
    const all = looks.words(p).map((run) => run.color ?? usual);
    return (all.length ? all : [usual]).every(
      (colour) => !colour.startsWith("#") || contrast(colour, fill) >= FAINT,
    );
  });
