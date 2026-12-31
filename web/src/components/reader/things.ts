import type {
  Slide,
  SlideSaid,
  SlideShape,
  ThingOp,
  WordRun,
} from "@/lib/files";
import {
  between,
  carried,
  edgesOf,
  endsOf,
  sized,
  type Box,
  type Step,
} from "./boxes";
import { rectsOf } from "./lines";
import { equal, readRuns } from "./paragraphs";
import {
  alike,
  began,
  boxOf,
  drawNew,
  paintOf,
  PT,
  redraw,
  stand,
  type Paint,
} from "./slide";
import { gridOf, stretch } from "./slide-grid";
import type { SlideLooks } from "./slide-looks";
import { around, goes, taken } from "./together";

/** What stands on a slide by itself, on the page: a text box, a picture, a table, a group. Each is
 * an element on the slide's own that says what the deck calls it (`data-thing`) and where it is
 * (`data-box`). New ones have a name of the page's own, with a plus before it. How they stand now
 * is compared with how they did when the deck was opened, and that's what is saved. */

const THING = "[data-thing]";
/** What can be typed into: a text box, or a cell of a table. */
export const WORDS = ":is(.slide-text, .slide-cell)";
const OPEN = `${WORDS}[contenteditable=true]`;

type Picture = (part: string) => string;

const elementAt = (at: Node | null) =>
  at instanceof Element ? at : (at?.parentElement ?? null);
export const thingOf = (at: Node | null) =>
  elementAt(at)?.closest<HTMLElement>(THING) ?? null;
export const slideOf = (at: Node | null) =>
  elementAt(at)?.closest<HTMLElement>(".slide-surface") ?? null;
/** All that stands on a slide, from the lowest. */
export const thingsOn = (surface: Element) => [
  ...surface.querySelectorAll<HTMLElement>(`:scope > ${THING}`),
];
/** Some of them, from the lowest. */
export const inOrder = (all: HTMLElement[]) =>
  thingsOn(all[0]!.parentElement!).filter((one) => all.includes(one));
/** What a group is made of that was made here: things like those on a slide, but called
 * `data-part` while they're in it, so that it's the group that's chosen. Where they are is said
 * from its corner. */
export const partsOf = (thing: Element) => [
  ...thing.querySelectorAll<HTMLElement>(":scope > [data-part]"),
];
/** What the deck or the page calls one of either. */
export const calledOf = ({ dataset }: HTMLElement) =>
  dataset.thing ?? dataset.part!;
/** All that stands on a slide, and all that's in groups that were made here. */
export const everyOn = (surface: Element) => [
  ...surface.querySelectorAll<HTMLElement>(`${THING}, [data-part]`),
];
/** What it's called, and what all that's in it is. */
const namesIn = (thing: HTMLElement) => [
  thing.dataset.thing!,
  ...everyOn(thing).map(calledOf),
];
/** What can be typed into in one of them. */
export const textsIn = (thing: HTMLElement) => [
  ...thing.querySelectorAll<HTMLElement>(OPEN),
];
export const isTable = (thing: HTMLElement) => thing.dataset.kind === "table";
export const isLine = (thing: HTMLElement) => thing.dataset.kind === "line";
/** A picture and a group are as wide for their height as they were. */
export const isKeeping = (thing: HTMLElement) =>
  thing.matches('.slide-group, [data-kind="picture"]');
/** A shape, a picture or a line, and not something else that's seen by its picture. */
const OWN =
  ':is([data-kind="text"], [data-kind="picture"], [data-kind="line"]):not([data-plain])';
/** What can be filled with another colour, and what can have a line around it. */
export const canFill = (thing: HTMLElement) =>
  thing.matches(`${OWN}[data-kind="text"]`);
export const canRule = (thing: HTMLElement) => thing.matches(OWN);
/** The colours all of them have that can have any. Where they're not the same, it doesn't say. */
export function paintOfAll(all: HTMLElement[]): Paint | null {
  const own = all.filter(canRule);
  if (!own.length) return null;
  const same = <Of>([first, ...rest]: Of[]) =>
    rest.every((one) => one === first) ? first : undefined;
  const paints = own.map(paintOf);
  return {
    fill: same(own.filter(canFill).map((one) => paintOf(one).fill)),
    line: same(paints.map(({ line }) => line)),
    width: same(paints.map(({ width }) => width)),
  };
}
/** PowerPoint doesn't turn tables, charts, diagrams and what's from another program. */
export const canTurn = (thing: HTMLElement): boolean =>
  thing.matches(`.slide-group:not([data-stiff]), ${OWN}`) &&
  partsOf(thing).every(canTurn);
/** Some can be one, but no tables and nothing that the layout has a place for; and what is can be
 * taken apart. */
export const canGroup = (all: HTMLElement[]) =>
  all.length > 1 && !all.some((one) => isStill(one) || isLone(one));
const isLone = (thing: HTMLElement) =>
  thing.hasAttribute("data-lone") || isTable(thing);
export const canPart = (thing: HTMLElement) =>
  !isStill(thing) &&
  (thing.hasAttribute("data-parts") || partsOf(thing).length > 0);
/** What's locked in place, and what stays as large as it is. */
export const isStill = (thing: HTMLElement) => thing.hasAttribute("data-still");
export const isStiff = (thing: HTMLElement) => thing.hasAttribute("data-stiff");
/** What has a file of its own can't be there twice. */
export const canCopy = (thing: HTMLElement) => !thing.hasAttribute("data-once");
const isNew = (thing: HTMLElement) => calledOf(thing).startsWith("+");
/** Whether a text is a cell that wasn't in its table when the deck was opened. */
const isAdded = (text: HTMLElement) =>
  text.matches(".slide-cell:not([data-is])");

/** What somebody calls it who can't see it, or several that are chosen together. */
export const sayAll = (all: HTMLElement[]) =>
  all.length > 1
    ? `${all.length} together: ${all.slice(0, 5).map(sayOf).join(", ")}`
    : sayOf(all[0]!);
export function sayOf(thing: HTMLElement) {
  const { kind = "group" } = thing.dataset;
  const alt = thing.querySelector("img")?.alt;
  const lines = [...thing.querySelectorAll("p")].map((p) => p.textContent);
  const whole = lines.length ? lines.join(" ") : (thing.textContent ?? "");
  const words = whole.trim().replace(/\s+/g, " ").slice(0, 60);
  const ground = thing.querySelector(":scope > .slide-ground");
  const names: Record<string, string> = {
    ...{ text: ground ? "Shape" : "Text box", picture: "Picture" },
    ...{ line: "Line", table: "Table", chart: "Chart", group: "Group" },
  };
  const name = names[kind] ?? "Object";
  const said = kind === "picture" ? alt : words;
  return said ? `${name}: ${said}` : name;
}

/** Where it's seen: a table is as high as its words make it. `scale` is how large the slide is
 * shown. */
export function seenBox(thing: HTMLElement, scale: number): Box {
  const box = boxOf(thing);
  const table = isTable(thing) && thing.querySelector("table");
  if (!table) return box;
  const high = table.getBoundingClientRect().height / (scale * PT);
  return { ...box, h: Math.max(box.h, high) };
}

/** A hundredth of a point is less than anything one sees. */
const exact = (points: number) => Math.round(points * 100) / 100;

/** Puts it somewhere, and draws it anew if it's of another size there. */
export function put(
  thing: HTMLElement,
  { turn, ...own }: Box,
  picture: Picture,
  flip = thing.dataset.flip ?? "",
) {
  const was = boxOf(thing);
  const box = {
    ...{ x: exact(own.x), y: exact(own.y) },
    ...{ w: exact(own.w), h: exact(own.h) },
  };
  const other = flip !== (thing.dataset.flip ?? "");
  stand(thing, { ...box, rotate: turn, flip });
  if (!other && box.w === was.w && box.h === was.h) return;
  const parts = partsOf(thing);
  if (isTable(thing)) stretch(thing, box.w / was.w, box.h / was.h);
  else if (parts.length) {
    // From how it began, so that it's the same again at the same size.
    const { w, h, boxes } = began.get(thing)!;
    const from = { x: 0, y: 0, w, h, turn: 0 };
    const to = { x: 0, y: 0, w: box.w, h: box.h, turn: 0 };
    parts.forEach((one, at) => put(one, taken(boxes[at]!, from, to), picture));
  } else redraw(thing, { ...box, flip }, picture);
}

/** Has the lines go along that hold on to some things, wherever those are put. An end that holds
 * on to something else stays there, and one that holds on to nothing does, unless its line is one
 * of them itself: then `goes` says where it is. */
export function lead(all: HTMLElement[], picture: Picture) {
  const surface = all[0]!.parentElement!;
  const there = new Set<string | undefined>(everyOn(surface).map(calledOf));
  const own = new Map<string | undefined, { one: HTMLElement; from: Box }>(
    all.flatMap((one) => {
      const held = { one, from: boxOf(one) };
      return namesIn(one).map((name) => [name, held] as const);
    }),
  );
  const at = ":scope > :is([data-start], [data-end])";
  const lines = [...surface.querySelectorAll<HTMLElement>(at)].flatMap(
    (line) => {
      const { start, end, flip = "" } = line.dataset;
      const names = [start, end];
      if (!names.some((name) => own.has(name))) return [];
      const free = names.map((name) => all.includes(line) && !there.has(name));
      const box = boxOf(line);
      return [{ line, box, names, free, ends: endsOf(box, flip) }];
    },
  );
  const go = (goes: (point: Step) => Step = (point) => point) => {
    for (const { line, box, names, free, ends } of lines) {
      const [a, b] = ends.map((point, at) => {
        const held = own.get(names[at]);
        if (held) return carried(point, held.from, boxOf(held.one));
        return free[at] ? goes(point) : point;
      });
      const next = between(a!, b!, box.turn);
      put(line, next.box, picture, next.flip);
    }
  };
  return { led: new Set(lines.map(({ line }) => line)), go };
}

/** Takes hold of some things to put them somewhere else, each where `to` says, and the lines that
 * hold on to them along with that. A box that's wider or narrower there is as high as its words. */
export function taking(all: HTMLElement[], picture: Picture, scale: number) {
  const { led, go } = lead(all, picture);
  const own = all.flatMap((one) => (led.has(one) ? [] : [[one, boxOf(one)]]));
  return (
    to: (was: Box, one: HTMLElement) => Box,
    goes?: (point: Step) => Step,
    flip?: string,
  ) => {
    for (const [one, was] of own as [HTMLElement, Box][]) {
      const box = to(was, one);
      put(one, box, picture, flip);
      if (Math.abs(box.w - was.w) > 0.005) fitWords(one, scale, picture);
    }
    go(goes);
  };
}

/** Some things as if they were one: the box around them, and what puts that somewhere else, larger
 * or smaller, with all of them in it. */
export function asOne(all: HTMLElement[], picture: Picture, scale: number) {
  const put = taking(all, picture, scale);
  const [one, ...more] = all;
  if (!more.length)
    return {
      box: boxOf(one!),
      to: (box: Box, flip?: string) => put(() => box, undefined, flip),
    };
  const from = around(all.map((each) => seenBox(each, scale)));
  return {
    box: from,
    to: (to: Box) =>
      put(
        (was) => taken(was, from, to),
        (point) => goes(point, from, to),
      ),
  };
}

/** Has a line let go of what it holds on to. */
export function letGo(line: HTMLElement, ends: ("start" | "end")[]) {
  for (const end of ends) delete line.dataset[end];
}
/** So do lines that go somewhere else themselves, unless what they hold on to goes, too. */
export function loosen(all: HTMLElement[]) {
  const names = new Set<string | undefined>(all.flatMap(namesIn));
  for (const line of all.flatMap((one) => [one, ...everyOn(one)])) {
    const { start, end } = line.dataset;
    if (!isLine(line) || names.has(start) || names.has(end)) continue;
    letGo(line, ["start", "end"]);
  }
}

/** Makes a box as high as its words, if it's one that is. The side they stand at stays. */
export function fitWords(thing: HTMLElement, scale: number, picture: Picture) {
  const { grows } = thing.dataset;
  const text =
    grows && thing.querySelector<HTMLElement>(":scope > .slide-text");
  const all = text ? [...text.querySelectorAll("p")] : [];
  if (!text || !all.length) return false;
  const box = boxOf(thing);
  const { transform } = thing.style;
  // It's measured upright.
  if (box.turn) thing.style.transform = "";
  const each = scale * PT;
  const pad = (side: string) =>
    parseFloat(text.style.getPropertyValue(`padding-${side}`)) || 0;
  const top = all[0]!.getBoundingClientRect().top;
  const bottom = all.at(-1)!.getBoundingClientRect().bottom;
  const h = (bottom - top) / each + pad("top") + pad("bottom");
  let { w } = box;
  if (grows === "both") {
    const rects = all.flatMap((p) => [...rectsOf(p)]);
    const left = Math.min(...rects.map((one) => one.left));
    const right = Math.max(...rects.map((one) => one.right));
    if (right > left) w = (right - left) / each + pad("left") + pad("right");
  }
  if (box.turn) thing.style.transform = transform;
  if (Math.abs(h - box.h) < 0.3 && Math.abs(w - box.w) < 0.3) return false;
  const { anchor } = text.dataset;
  const { textAlign } = all[0]!.style;
  const down = anchor === "bottom" ? -1 : 1;
  const right = textAlign === "right" ? -1 : 1;
  const next = sized(box, [right, down], [w, h]);
  const middle = sized(box, [right, down], [w, h], true);
  put(
    thing,
    {
      ...next,
      ...(textAlign === "center" && { x: middle.x }),
      ...(anchor === "middle" && { y: middle.y }),
    },
    picture,
  );
  return true;
}

/** Once something has been typed: the box is as high as it is now, and what holds on to it goes
 * along. */
export function settled(thing: HTMLElement, scale: number, picture: Picture) {
  const { go } = lead([thing], picture);
  if (fitWords(thing, scale, picture)) go();
}

/** A place on a slide that nothing is in yet, for anything; and for a picture, if there's one for
 * that. */
export const roomOn = (surface: HTMLElement) =>
  thingOf(surface.querySelector('.slide-text[data-seat="body"][data-empty]'));
export const seatFor = (surface: HTMLElement) =>
  thingOf(surface.querySelector(".slide-seat")) ?? roomOn(surface);
/** A picture fills a place that's made for one. */
export const isFilled = (seat: HTMLElement) =>
  !!seat.querySelector(":scope > .slide-seat");

/* New ones. */

export type At = Pick<Box, "x" | "y" | "w" | "h">;

/** A new text box, with a line to type on. */
export function newText(
  name: string,
  slide: string,
  at: At,
  looks: SlideLooks,
) {
  const thing = drawNew(
    name,
    {
      ...{ type: "text", ...at, rotate: 0, grows: true, placeholder: "" },
      ...{ anchor: "top", insets: [7.2, 3.6, 7.2, 3.6] },
      paragraphs: [looks.fresh(name, slide)],
    },
    () => "",
  );
  const [box] = textsIn(thing);
  box!.dataset.cell = box!.dataset.first = name;
  for (const p of box!.querySelectorAll("p")) p.dataset.like = name;
  return thing;
}

/** A new shape, as the server says that it looks, with what its words are like in it if it can have
 * some. */
export function newShape(
  name: string,
  form: string,
  slide: string,
  shape: SlideShape,
  levels: SlideSaid[][],
  looks: SlideLooks,
  picture: Picture,
) {
  const [first] = shape.paragraphs ?? [];
  const own = levels[shape.levels ?? -1] ?? [{}];
  const paragraphs = first && [looks.taken(name, slide, first, own)];
  const thing = drawNew(name, { ...shape, paragraphs }, picture);
  thing.dataset.form = form;
  for (const box of textsIn(thing)) {
    box.dataset.cell = box.dataset.first = name;
    for (const p of box.querySelectorAll("p")) p.dataset.like = name;
  }
  return thing;
}

/** A new picture. `cut` are the shares of it that aren't seen. */
export function newPicture(
  name: string,
  image: string,
  at: At,
  picture: Picture,
  cut?: number[],
) {
  const thing = drawNew(
    name,
    { type: "picture", ...at, rotate: 0, image, ...(cut && { cut }) },
    picture,
  );
  thing.dataset.picture = image;
  if (cut) thing.dataset.cut = cut.join(" ");
  return thing;
}

/** One like another. What's written in it is like that, too, and goes its own way from now on.
 * `fresh` gives names for it and its parts, and `named` is told which has whose. */
export function copyOf(
  thing: HTMLElement,
  fresh: () => string,
  named: (old: string, copy: HTMLElement) => void,
) {
  const parts = partsOf(thing);
  const copy = thing.cloneNode(!parts.length) as HTMLElement;
  const name = fresh();
  alike(copy, thing);
  copy.append(...parts.map((one) => copyOf(one, fresh, named)));
  copy.dataset[thing.dataset.thing ? "thing" : "part"] = name;
  named(calledOf(thing), copy);
  delete copy.dataset.chosen;
  letGo(copy, ["start", "end"]);
  if (parts.length) return copy;
  if (!isNew(thing)) copy.dataset.like = calledOf(thing);
  // Only a place that the layout has can't be in a group, not what's like it.
  if (!isTable(thing)) copy.removeAttribute("data-lone");
  copy.querySelectorAll<HTMLElement>(WORDS).forEach((text, at) => {
    const { first } = text.dataset;
    if (isAdded(text)) text.dataset.cell = `${name}.${at}`;
    else if (first)
      text.dataset.cell = first.startsWith("+") ? name : `${name}:${first}`;
  });
  for (const { dataset } of copy.querySelectorAll("p")) {
    if (dataset.id) dataset.like = dataset.id;
    delete dataset.id;
  }
  return copy;
}

/* One together, and apart. */

/** Has some things be one from now on, where the highest of them is. */
export function grouped(all: HTMLElement[], name: string, scale: number) {
  const box = around(all.map((one) => seenBox(one, scale)));
  const [x, y, w, h] = [box.x, box.y, box.w, box.h].map(exact) as [
    number,
    number,
    number,
    number,
  ];
  const group = document.createElement("div");
  group.className = "slide-group";
  group.dataset.thing = name;
  stand(group, { x, y, w, h, rotate: 0 });
  group.toggleAttribute("data-once", !all.every(canCopy));
  group.toggleAttribute("data-stiff", all.some(isStiff));
  all.at(-1)!.after(group);
  for (const one of all) {
    const own = boxOf(one);
    stand(one, {
      ...{ ...own, x: exact(own.x - x), y: exact(own.y - y) },
      ...{ rotate: own.turn, flip: one.dataset.flip },
    });
    one.dataset.part = one.dataset.thing;
    delete one.dataset.thing;
    group.append(one);
  }
  began.set(group, { w, h, boxes: all.map(boxOf) });
  return group;
}

/** Takes a group apart that was made here. */
export function parted(group: HTMLElement) {
  const { x, y, w, h, turn } = boxOf(group);
  const angle = (turn * Math.PI) / 180;
  const parts = partsOf(group);
  for (const one of parts) {
    const own = boxOf(one);
    const [a, b] = [own.x + (own.w - w) / 2, own.y + (own.h - h) / 2];
    const middle = [
      x + w / 2 + a * Math.cos(angle) - b * Math.sin(angle),
      y + h / 2 + a * Math.sin(angle) + b * Math.cos(angle),
    ] as const;
    stand(one, {
      ...{ w: own.w, h: own.h, flip: one.dataset.flip },
      ...{ x: exact(middle[0] - own.w / 2), y: exact(middle[1] - own.h / 2) },
      rotate: (own.turn + turn) % 360,
    });
    one.dataset.thing = one.dataset.part;
    delete one.dataset.part;
  }
  group.replaceWith(...parts);
  return parts;
}

/** The groups that were in the deck and that have been taken apart, each with what was in it. A
 * slide says it itself, so that it's undone with that. */
export const apartOn = ({ dataset }: HTMLElement): [string, string[]][] =>
  (dataset.apart ?? "")
    .split(" ")
    .filter(Boolean)
    .map((one) => {
      const [name, parts = ""] = one.split("=");
      return [name!, parts.split(",").map((part) => `${name}.${part}`)];
    });

/* Over each other. */

export type Layer = "front" | "forward" | "backward" | "back";

const touches = (one: HTMLElement, other: HTMLElement) => {
  const [a, b] = [edgesOf(boxOf(one)), edgesOf(boxOf(other))];
  return (["x", "y"] as const).every(
    (way) => a[way][0] < b[way][1] && b[way][0] < a[way][1],
  );
};

/** Where one goes when it's laid over the others or under them: past the next one that it
 * touches, so that something is seen of it. Nothing when it's there already. Those that go
 * `together` with it don't count. */
function beyond(thing: HTMLElement, to: Layer, together: HTMLElement[]) {
  const all = thingsOn(thing.parentElement!);
  const at = all.indexOf(thing);
  const up = to === "front" || to === "forward";
  const rest = (up ? all.slice(at + 1) : all.slice(0, at).reverse()).filter(
    (one) => !together.includes(one),
  );
  if (to === "front" || to === "back") return rest.at(-1);
  return rest.find((one) => touches(one, thing));
}

/** Which ways there are for them to go. */
export const layersOf = (all: HTMLElement[]): Layer[] =>
  (["front", "forward", "backward", "back"] as const).filter((to) =>
    all.some((one) => !!beyond(one, to, all)),
  );

export function layTo(all: HTMLElement[], to: Layer) {
  const up = to === "front" || to === "forward";
  const own = inOrder(all);
  // The one that's nearest to where they go is the first, so that they stay in their order.
  for (const thing of up ? own.reverse() : own) {
    const next = beyond(thing, to, all);
    if (up) next?.after(thing);
    else next?.before(thing);
  }
}

/* What's saved. */

type Told = Box & { flip: string; start?: string; end?: string };

/** Where all that stands on a slide was when the deck was opened, by its name, from the lowest. */
function toldOf({ shapes, things = [] }: Slide) {
  const groups = new Map(things.map(({ id, box }) => [id, box]));
  const was = new Map<string, Told>();
  for (const shape of shapes) {
    const { thing } = shape;
    if (!thing || was.has(thing)) continue;
    const group = groups.get(thing);
    const { x, y, w, h, rotate, flip = "" } = group ?? shape;
    const { start, end } = group ? {} : (shape as Partial<SlideShape>);
    was.set(thing, { x, y, w, h, turn: rotate, flip, start, end });
  }
  return was;
}

/** Where it is on its slide, as if no group that it's in were turned. */
export function onSlide(thing: HTMLElement): Box {
  const box = boxOf(thing);
  const around = thing.parentElement?.closest<HTMLElement>(".slide-group");
  if (!around) return box;
  const { x, y } = onSlide(around);
  return { ...box, x: exact(box.x + x), y: exact(box.y + y) };
}

/** What's to be said of how one stands now, that's otherwise than it was. */
function saidOf(thing: HTMLElement, from?: Told) {
  const { x, y, w, h, turn } = onSlide(thing);
  const grid = gridOf(thing);
  const { flip = "", alt, cut, start, end, fill, line, width } = thing.dataset;
  // What came out of a group says all of it.
  const out = !isNew(thing) && !from && calledOf(thing).includes(".");
  const held = (end: "start" | "end") => (out ? isLine(thing) : from?.[end]);
  const loose = [
    ...(held("start") && !start ? (["st"] as const) : []),
    ...(held("end") && !end ? (["end"] as const) : []),
  ];
  const surface = slideOf(thing);
  const beside = surface ? everyOn(surface).map(calledOf) : [];
  const isHere = (name?: string) => !!name && beside.includes(name);
  // What it's like may be turned and go the other way: then it says that it doesn't.
  const all = out || (isNew(thing) && !!thing.dataset.like);
  const holds = isNew(thing) && {
    ...(isHere(start) && { start }),
    ...(isHere(end) && { end }),
  };
  const same = (one: number, other?: number) =>
    other !== undefined && Math.abs(one - other) < 0.05;
  const stays =
    same(x, from?.x) &&
    same(y, from?.y) &&
    same(w, from?.w) &&
    same(h, from?.h);
  return {
    ...(!stays && { box: [x, y, w, h] }),
    ...((all || !same(turn, from?.turn ?? 0)) && { turn }),
    ...((all || flip !== (from?.flip ?? "")) && { flip }),
    ...(alt !== undefined && { alt }),
    ...(cut !== undefined && { cut: cut.split(" ").map(Number) }),
    ...(loose.length && { loose }),
    ...(holds && Object.keys(holds).length && { holds }),
    ...(grid && { grid }),
    ...(fill !== undefined && { fill }),
    ...(line !== undefined && { line }),
    ...(width !== undefined && { width: Number(width) }),
  };
}

/** How something stands on a slide, for the server to say how it looks. */
export type Stands = Extract<ThingOp, { op: "add_thing" | "put_thing" }>;
export const standOf = (thing: HTMLElement, slide: string): Stands => {
  const { like, form } = thing.dataset;
  const id = calledOf(thing);
  const stands = saidOf(thing);
  return isNew(thing)
    ? {
        ...{ op: "add_thing", id, slide, ...stands },
        ...(like ? { like } : form && { shape: form }),
      }
    : { op: "put_thing", id, ...stands };
};

/** What has become of all that stood on a slide. `taken` is what the server calls a new picture once
 * it has taken it in. */
export function thingOps(
  slide: string,
  surface: HTMLElement,
  told: Slide,
  taken: (picture: string) => string | undefined,
): ThingOp[] {
  const was = toldOf(told);
  const apart = apartOn(surface);
  const here = new Set(everyOn(surface).map(calledOf));
  const isApart = (name: string) => apart.some(([group]) => group === name);
  const ops: ThingOp[] = apart.map(([id, parts]) => {
    const gone = parts.filter((name) => !here.has(name) && !isApart(name));
    return { op: "ungroup", id, ...(gone.length && { gone }) };
  });
  /** Says of one what it is now, and before that of all that's in it. Not of what isn't anything
   * yet. */
  const tell = (thing: HTMLElement): boolean => {
    const { like, picture = "", form } = thing.dataset;
    const id = calledOf(thing);
    const parts = partsOf(thing);
    if (parts.length) {
      const all = parts.filter(tell).map(calledOf);
      const { x, y, w, h, turn } = onSlide(thing);
      const said = { box: [x, y, w, h], ...(turn && { turn }) };
      if (all.length) ops.push({ op: "group", id, slide, all, ...said });
      return !!all.length;
    }
    if (isNew(thing) && !isThere(thing, taken)) return false;
    const said = saidOf(thing, was.get(id));
    const image = !like && taken(picture);
    if (isNew(thing))
      ops.push({
        ...{ op: "add_thing", id, slide },
        ...(like && { like }),
        ...(image && { picture: image }),
        ...(form && !like && { shape: form }),
        ...said,
      });
    else if (Object.keys(said).length)
      ops.push({ op: "put_thing", id, ...said });
    return true;
  };
  const names = thingsOn(surface).filter(tell).map(calledOf);
  const old = [...was.keys()];
  // New ones come over all others, in the order they're named in.
  const usual = [
    ...old.filter((name) => names.includes(name)),
    ...names.filter((name) => !was.has(name)),
  ];
  const others = apart.length > 0 || ops.some(({ op }) => op === "group");
  if (names.length)
    if (others || usual.some((name, at) => name !== names[at]))
      ops.push({ op: "order_things", slide, all: names });
  for (const id of old)
    if (!here.has(id) && !isApart(id)) ops.push({ op: "drop_thing", id });
  return ops;
}

export const hasWords = (thing: HTMLElement) => !!thing.textContent?.trim();

/** Whether a new one is something by itself: a text box without words isn't. */
export const isThing = (thing: HTMLElement) => {
  const { like, picture, form } = thing.dataset;
  const made = !!(like ?? picture ?? form) || partsOf(thing).length > 0;
  return made || isTable(thing) || hasWords(thing);
};

/** Whether it can be told of yet: not a picture that the server hasn't taken in. */
function isThere(thing: HTMLElement, taken: (name: string) => unknown) {
  const { like, picture } = thing.dataset;
  return isThing(thing) && (!!like || !picture || !!taken(picture));
}

/** Whether nothing was written in a new cell, nor said of how that would look. */
function isBare(cell: HTMLElement) {
  const [first, ...more] = cell.querySelectorAll("p");
  if (!first) return true;
  const said = more.length || first.dataset.look;
  return !said && readRuns(first).every(({ text, set }) => !text && !set);
}

/** What's to be told of the words on the slides: all paragraphs, but for those of copies that say
 * what was there when the deck was opened, which the server knows, and of what isn't anything yet.
 * `own` are the paragraphs each text had then, by the first of them. */
export function wordsOf(
  deck: HTMLElement,
  original: Map<string, WordRun[]>,
  own: Map<string, string[]>,
) {
  const texts = [
    ...deck.querySelectorAll<HTMLElement>(
      `.slide-shape:not([data-fixed]) ${WORDS}`,
    ),
  ];
  return texts
    .filter((text) => {
      const { cell = "", first = "" } = text.dataset;
      if (!cell.startsWith("+")) return true;
      if (isAdded(text)) return !isBare(text);
      if (!cell.includes(":")) {
        const thing = thingOf(text)!;
        // Without words it may say how those will look that come.
        const says = (p: HTMLElement) => p.dataset.look || readRuns(p).length;
        const lines = [...text.querySelectorAll("p")];
        return hasWords(thing) || (isThing(thing) && lines.some(says));
      }
      const was = own.get(first) ?? [];
      const all = [...text.querySelectorAll("p")];
      return !(
        all.length === was.length &&
        all.every(
          (p, at) =>
            p.dataset.like === was[at] &&
            !p.dataset.look &&
            equal(readRuns(p), original.get(was[at]!) ?? []),
        )
      );
    })
    .flatMap((container) =>
      [...container.querySelectorAll("p")].map((element) => ({
        element,
        container,
      })),
    );
}
