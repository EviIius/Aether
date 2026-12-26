import type {
  Slide,
  SlideSaid,
  SlideShape,
  ThingOp,
  WordRun,
} from "@/lib/files";
import { between, carried, edgesOf, endsOf, sized, type Box } from "./boxes";
import { rectsOf } from "./lines";
import { equal, readRuns } from "./paragraphs";
import { alike, boxOf, drawNew, PT, redraw, stand } from "./slide";
import { gridOf, stretch } from "./slide-grid";
import type { SlideLooks } from "./slide-looks";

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
/** PowerPoint doesn't turn tables, charts, diagrams and what's from another program. */
export const canTurn = (thing: HTMLElement) =>
  thing.matches(`.slide-group:not([data-stiff]), ${OWN}`);
/** What has a file of its own can't be there twice. */
export const canCopy = (thing: HTMLElement) => !thing.hasAttribute("data-once");
const isNew = ({ dataset }: HTMLElement) => dataset.thing!.startsWith("+");
/** Whether a text is a cell that wasn't in its table when the deck was opened. */
const isAdded = (text: HTMLElement) =>
  text.matches(".slide-cell:not([data-is])");

/** What somebody calls it who can't see it. */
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
  if (isTable(thing)) stretch(thing, box.w / was.w, box.h / was.h);
  else redraw(thing, { ...box, flip }, picture);
}

/** Has the lines go along that hold on to something, wherever that's put. */
export function lead(thing: HTMLElement, picture: Picture) {
  const from = boxOf(thing);
  const name = CSS.escape(thing.dataset.thing!);
  const surface = thing.parentElement!;
  const at = `:scope > :is([data-start="${name}"], [data-end="${name}"])`;
  const all = [...surface.querySelectorAll<HTMLElement>(at)].map((line) => {
    const { start, end, flip = "" } = line.dataset;
    const box = boxOf(line);
    const own = thing.dataset.thing;
    const held = [start === own, end === own];
    return { line, box, held, ends: endsOf(box, flip) };
  });
  return () => {
    const to = boxOf(thing);
    for (const { line, box, held, ends } of all) {
      const [a, b] = ends.map((point, at) =>
        held[at] ? carried(point, from, to) : point,
      );
      const next = between(a!, b!, box.turn);
      put(line, next.box, picture, next.flip);
    }
  };
}

/** Has a line let go of what it holds on to. */
export function letGo(line: HTMLElement, ends: ("start" | "end")[]) {
  for (const end of ends) delete line.dataset[end];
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
  const along = lead(thing, picture);
  if (fitWords(thing, scale, picture)) along();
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
    // Letters may say something themselves, as the deck has it: they're called by its name, too.
    for (const { dataset } of box.querySelectorAll<HTMLElement>("[data-run]"))
      dataset.run = dataset.run!.replace(/^:/, `${name}:`);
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

/** One like another. What's written in it is like that, too, and goes its own way from now on. */
export function copyOf(thing: HTMLElement, name: string) {
  const copy = thing.cloneNode(true) as HTMLElement;
  alike(copy, thing);
  copy.dataset.thing = name;
  delete copy.dataset.chosen;
  letGo(copy, ["start", "end"]);
  if (!isNew(thing)) copy.dataset.like = thing.dataset.thing;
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

/* Over each other. */

export type Layer = "front" | "forward" | "backward" | "back";

const touches = (one: HTMLElement, other: HTMLElement) => {
  const [a, b] = [edgesOf(boxOf(one)), edgesOf(boxOf(other))];
  return (["x", "y"] as const).every(
    (way) => a[way][0] < b[way][1] && b[way][0] < a[way][1],
  );
};

/** Where one goes when it's laid over the others or under them: past the next one that it
 * touches, so that something is seen of it. Nothing when it's there already. */
function beyond(thing: HTMLElement, to: Layer) {
  const all = thingsOn(thing.parentElement!);
  const at = all.indexOf(thing);
  const up = to === "front" || to === "forward";
  const rest = up ? all.slice(at + 1) : all.slice(0, at).reverse();
  if (to === "front" || to === "back") return rest.at(-1);
  return rest.find((one) => touches(one, thing));
}

/** Which ways there are for it to go. */
export const layersOf = (thing: HTMLElement): Layer[] =>
  (["front", "forward", "backward", "back"] as const).filter(
    (to) => !!beyond(thing, to),
  );

export function layTo(thing: HTMLElement, to: Layer) {
  const next = beyond(thing, to);
  if (!next) return false;
  if (to === "front" || to === "forward") next.after(thing);
  else next.before(thing);
  return true;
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

/** What's to be said of how one stands now, that's otherwise than it was. */
function saidOf(thing: HTMLElement, from?: Told) {
  const { x, y, w, h, turn } = boxOf(thing);
  const grid = gridOf(thing);
  const { flip = "", alt, cut, start, end, fill, line, width } = thing.dataset;
  const loose = [
    ...(from?.start && !start ? (["st"] as const) : []),
    ...(from?.end && !end ? (["end"] as const) : []),
  ];
  const same = (one: number, other?: number) =>
    other !== undefined && Math.abs(one - other) < 0.05;
  const stays =
    same(x, from?.x) &&
    same(y, from?.y) &&
    same(w, from?.w) &&
    same(h, from?.h);
  return {
    ...(!stays && { box: [x, y, w, h] }),
    ...(!same(turn, from?.turn ?? 0) && { turn }),
    ...(flip !== (from?.flip ?? "") && { flip }),
    ...(alt !== undefined && { alt }),
    ...(cut !== undefined && { cut: cut.split(" ").map(Number) }),
    ...(loose.length && { loose }),
    ...(grid && { grid }),
    ...(fill !== undefined && { fill }),
    ...(line !== undefined && { line }),
    ...(width !== undefined && { width: Number(width) }),
  };
}

/** How something stands on a slide, for the server to say how it looks. */
export type Stands = Extract<ThingOp, { op: "add_thing" | "put_thing" }>;
export const standOf = (thing: HTMLElement, slide: string): Stands => {
  const { thing: id = "", like, form } = thing.dataset;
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
  const ops: ThingOp[] = [];
  const was = toldOf(told);
  const all = thingsOn(surface).filter(
    (thing) => !isNew(thing) || isThere(thing, taken),
  );
  for (const thing of all) {
    const { thing: id = "", like, picture = "", form } = thing.dataset;
    const from = was.get(id);
    const said = saidOf(thing, from);
    const image = !like && taken(picture);
    if (!from)
      ops.push({
        ...{ op: "add_thing", id, slide },
        ...(like && { like }),
        ...(image && { picture: image }),
        ...(form && !like && { shape: form }),
        ...said,
      });
    else if (Object.keys(said).length)
      ops.push({ op: "put_thing", id, ...said });
  }
  const names = all.map(({ dataset }) => dataset.thing!);
  const old = [...was.keys()];
  // New ones come over all others, in the order they're named in.
  const usual = [
    ...old.filter((name) => names.includes(name)),
    ...names.filter((name) => !was.has(name)),
  ];
  if (usual.some((name, at) => name !== names[at]))
    ops.push({ op: "order_things", slide, all: names });
  for (const id of old)
    if (!names.includes(id)) ops.push({ op: "drop_thing", id });
  return ops;
}

export const hasWords = (thing: HTMLElement) => !!thing.textContent?.trim();

/** Whether a new one is something by itself: a text box without words isn't. */
export const isThing = (thing: HTMLElement) => {
  const { like, picture, form } = thing.dataset;
  return !!(like ?? picture ?? form) || isTable(thing) || hasWords(thing);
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
