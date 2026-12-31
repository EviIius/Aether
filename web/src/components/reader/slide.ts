import type {
  Slide,
  SlideArrow,
  SlideCell,
  SlideLine,
  SlideParagraph,
  SlideShape,
  SlideThing,
  SlideWords,
  SlidesModel,
  WordBlock,
} from "@/lib/files";
import type { Box } from "./boxes";
import { spotsOf } from "./cells";
import { drawChart } from "./chart";
import { fontStack } from "./fonts";
import { counted } from "./lists";
import {
  drawRuns,
  emptyLine,
  lastLine,
  lengthOf,
  PLAIN,
  type Inks,
} from "./paragraphs";

/** A slide as the page shows it, from what the server read of it (slide_model.py): every shape
 * where PowerPoint has it, with its outline, fill and line, its words in place to type into. What
 * stands on it by itself is an element of its own that says where it is (things.ts); the shapes of
 * a group are in one. */

/** Pixels to a point. */
export const PT = 4 / 3;
const SVG = "http://www.w3.org/2000/svg";
/** What a prompt has of the line that it stands for. */
const LIKE = [
  ...(["fontSize", "fontFamily", "fontWeight", "fontStyle"] as const),
  ...(["lineHeight", "letterSpacing", "textAlign", "textTransform"] as const),
];
const PROMPTS: Record<string, string> = {
  title: "Click to add title",
  ctrTitle: "Click to add title",
  subTitle: "Click to add subtitle",
  body: "Click to add text",
};
/** An arrow on a hair line is as large as on one of two points. */
const ARROW = 2;

type Picture = (part: string) => string;

const px = (value: number) => `${+(value * PT).toFixed(2)}px`;
const pt = (value: number) => `${+value.toFixed(2)}pt`;

export function drawSlide(
  slide: Slide,
  size: SlidesModel["size"],
  picture: Picture,
  editable: boolean,
): HTMLElement {
  const surface = document.createElement("div");
  surface.className = "slide-surface";
  surface.style.width = px(size.width);
  surface.style.height = px(size.height);
  surface.style.background = slide.background;
  if (slide.image)
    surface.style.background = covered(picture(slide.image), slide);
  surface.setAttribute("aria-label", `Slide ${slide.index + 1}`);
  const about = new Map((slide.things ?? []).map((one) => [one.id, one]));
  const drawn = new Map<string, HTMLElement>();
  for (const shape of slide.shapes) {
    const { thing: name, fixed } = shape;
    const more: Partial<SlideThing> = about.get(name ?? "") ?? {};
    const { box } = more;
    const own = box
      ? { ...shape, x: shape.x - box.x, y: shape.y - box.y }
      : shape;
    const element = drawShape(own, picture, editable && !fixed);
    if (!name) {
      surface.append(element);
      continue;
    }
    let thing = drawn.get(name);
    if (!thing) {
      thing = box ? document.createElement("div") : element;
      if (box) thing.className = "slide-group";
      thing.dataset.thing = name;
      for (const what of [
        "still",
        "stiff",
        "once",
        "plain",
        "lone",
        "parts",
      ] as const)
        thing.toggleAttribute(`data-${what}`, !!more[what]);
      if (shape.start && !box) thing.dataset.start = shape.start;
      if (shape.end && !box) thing.dataset.end = shape.end;
      stand(thing, box ?? shape);
      const { w, h } = box ?? shape;
      told.set(thing, [{ w, h, shapes: [] }]);
      drawn.set(name, thing);
      surface.append(thing);
    }
    if (box) thing.append(element);
    told.get(thing)![0]!.shapes.push(own);
  }
  return surface;
}

/** What can't be done to something, and what can. */
function flag(thing: HTMLElement, about: Partial<SlideThing>) {
  for (const what of FLAGS)
    thing.toggleAttribute(`data-${what}`, !!about[what]);
}
const FLAGS = ["still", "stiff", "once", "plain", "lone", "parts"] as const;

/* What stands on a slide, at another size. */

/** The shapes of a thing as the server told them, at the sizes it was asked about: where they are
 * in it, if it's a group. */
type Told = { w: number; h: number; shapes: SlideShape[] };
const told = new WeakMap<HTMLElement, Told[]>();

/** The shape of a thing that's only one, as the deck was opened with it. */
export const shapeOf = (thing: HTMLElement) => told.get(thing)?.[0]?.shapes[0];

/** What else is known of something that looks like another. */
export const alike = (thing: HTMLElement, other: HTMLElement) => {
  if (told.has(other)) told.set(thing, told.get(other)!);
  if (began.has(other)) began.set(thing, began.get(other)!);
};

/** Where the parts of a group that was made here were in it at first, and how large it was. */
export type Began = { w: number; h: number; boxes: Box[] };
export const began = new WeakMap<HTMLElement, Began>();

/** What came out of a group, as the server says that it is now: a part with its shapes. Its
 * `elements` are those that it had in there, and stay what they are, with what's typed in them. */
export function drawPart(
  about: SlideThing,
  shapes: SlideShape[],
  elements: HTMLElement[],
  picture: Picture,
): HTMLElement {
  const [first] = shapes;
  const { box } = about;
  const thing = box ? document.createElement("div") : elements[0]!;
  const at = box ?? first!;
  if (box) {
    thing.className = "slide-group";
    thing.append(...elements);
  }
  const own = box
    ? shapes.map((one) => ({ ...one, x: one.x - box.x, y: one.y - box.y }))
    : shapes;
  flag(thing, about);
  stand(thing, at);
  for (const end of ["start", "end"] as const)
    if (first?.[end] && !box) thing.dataset[end] = first[end];
    else delete thing.dataset[end];
  told.set(thing, [{ w: at.w, h: at.h, shapes: own }]);
  if (first?.type !== "table")
    redraw(thing, { w: at.w, h: at.h, flip: at.flip }, picture);
  return thing;
}

/** How the shapes of a thing look at a size, now that the server has said so. */
export function learn(thing: HTMLElement, one: Told) {
  const all = told.get(thing);
  if (all && !all.some((other) => isFor(other, one.w, one.h))) all.push(one);
}

const isFor = (one: Told, w: number, h: number) =>
  Math.abs(one.w - w) < 0.06 && Math.abs(one.h - h) < 0.06;

/** A straight line says only where it ends. */
const STRAIGHT = /^M0 0 L[^MLCQAZ]*$/;

/** Whether only the server knows how something looks at another size: an arrow's head doesn't grow
 * with its shaft, round corners leave less room for words, and of a line that's bent nothing is
 * seen while it's flat. */
export const isAsked = (thing: HTMLElement, w: number, h: number) => {
  const all = told.get(thing) ?? [];
  if (all.some((one) => isFor(one, w, h))) return false;
  return !!all[0]?.shapes.some(({ type, chart, radius, paths, w, h }) =>
    type === "line"
      ? !(w && h) && !paths?.every(({ d }) => STRAIGHT.test(d))
      : chart || radius || paths,
  );
};

/** A new thing on a slide: one shape, that's told as the server would. */
export function drawNew(
  name: string,
  shape: SlideShape,
  picture: Picture,
): HTMLElement {
  const thing = drawShape(shape, picture, true);
  thing.dataset.thing = name;
  stand(thing, shape);
  told.set(thing, [{ w: shape.w, h: shape.h, shapes: [shape] }]);
  return thing;
}

/** Says where a thing is, and puts it there. */
export function stand(
  thing: HTMLElement,
  box: Pick<SlideShape, "x" | "y" | "w" | "h" | "rotate" | "flip">,
) {
  const { x, y, w, h, rotate, flip = "" } = box;
  thing.dataset.box = [x, y, w, h, rotate].join(" ");
  if (flip) thing.dataset.flip = flip;
  else delete thing.dataset.flip;
  setPlace(thing, box);
}

/** Where it is, in points of the slide. */
export function boxOf({ dataset }: HTMLElement): Box {
  const [x = 0, y = 0, w = 0, h = 0, turn = 0] = (dataset.box ?? "")
    .split(" ")
    .map(Number);
  return { x, y, w, h, turn };
}

const setPlace = (
  { style }: HTMLElement,
  { x, y, w, h, rotate }: Parameters<typeof stand>[1],
) => {
  style.left = px(x);
  style.top = px(y);
  style.width = px(w);
  style.height = px(h);
  style.transform = rotate ? `rotate(${rotate}deg)` : "";
};

/** What something is filled with, the colour of the line around it, "" for none, and how wide that
 * is in points. */
export type Paint = { fill?: string; line?: string; width?: number };

/** What's been said of its colours since the deck was opened. It's on the page (`data-fill`). */
const saidOf = ({ dataset: { fill, line, width } }: HTMLElement): Paint => ({
  ...(fill !== undefined && { fill }),
  ...(line !== undefined && { line }),
  ...(width !== undefined && { width: Number(width) }),
});

/** A shape in those colours. */
function painted(shape: SlideShape, { fill, line, width }: Paint): SlideShape {
  const now = { ...shape };
  if (fill !== undefined) {
    now.fill = fill;
    // A picture has its own (`image`), which isn't what it's filled with.
    for (const key of ["gradient", "image", "put", "tiles", "opacity"] as const)
      delete now[key];
  }
  if (line === "") delete now.line;
  else if (line ?? width) {
    const was = shape.line ?? { color: line!, width: 0.75 };
    now.line = {
      ...was,
      ...(line && { color: line }),
      ...(width && { width }),
    };
  }
  return now;
}

/** The colours something has now. */
export function paintOf(thing: HTMLElement): Required<Paint> {
  const { fill = "", line } = painted(shapeOf(thing)!, saidOf(thing));
  return { fill, line: line?.color ?? "", width: line?.width ?? 0 };
}

/** Gives it others, and draws it so. */
export function paint(thing: HTMLElement, more: Paint, picture: Picture) {
  for (const [name, value] of Object.entries(more))
    thing.dataset[name] = String(value);
  const { w, h } = boxOf(thing);
  redraw(thing, { w, h, flip: thing.dataset.flip }, picture);
}

/** Draws the shapes of a thing as they are at another size, or the other way round. A table has its
 * own way for that (slide-grid.ts). */
export function redraw(
  thing: HTMLElement,
  { w, h, flip }: Pick<SlideShape, "w" | "h" | "flip">,
  picture: Picture,
) {
  const all = told.get(thing);
  if (!all) return;
  const known = all.find((one) => isFor(one, w, h)) ?? all[0]!;
  const across = known.w ? w / known.w : 1;
  const down = known.h ? h / known.h : 1;
  const single = thing.matches(".slide-shape");
  const shapes = single
    ? [thing]
    : [...thing.querySelectorAll<HTMLElement>(":scope > .slide-shape")];
  shapes.forEach((element, at) => {
    const shape = known.shapes[at];
    if (!shape) return;
    // What's flat says nothing of how much higher it is.
    const to = single ? [w, h] : [shape.w * across, shape.h * down];
    const sized = grown(shape, across, down, to as [number, number]);
    const now = single ? painted(sized, saidOf(thing)) : sized;
    if (single) now.flip = flip;
    else setPlace(element, now);
    const fresh = document.createElement("div");
    drawLook(fresh, now, picture);
    for (const old of [...element.children])
      if (old.matches(".slide-ground, .slide-crop, .slide-chart")) old.remove();
    element.prepend(...fresh.childNodes);
    const words = element.querySelector<HTMLElement>(":scope > .slide-text");
    if (words) setWords(words, now as SlideWords, now);
  });
}

/** A shape so many times as wide and as high, which is `to`. */
function grown(
  shape: SlideShape,
  across: number,
  down: number,
  to: [number, number],
): SlideShape {
  const { x, y, w, h, paths, radius, chart } = shape;
  const boxed = (box?: number[]) =>
    box?.map((one, at) => one * (at % 2 ? down : across));
  const own = (d: string) =>
    STRAIGHT.test(d) ? `M0 0 L${to[0]} ${to[1]}` : grownPath(d, across, down);
  return {
    ...shape,
    ...{ x: x * across, y: y * down, w: to[0], h: to[1] },
    ...(paths && { paths: paths.map((path) => ({ ...path, d: own(path.d) })) }),
    ...(radius && {
      radius: (radius * Math.min(...to)) / Math.min(w, h),
    }),
    ...(shape.put && !shape.tiles && { put: boxed(shape.put) }),
    ...(chart && {
      chart: {
        ...chart,
        ...(chart.inner && { inner: boxed(chart.inner) }),
        ...(chart.outer && { outer: boxed(chart.outer) }),
        ...(chart.legend_at && { legend_at: boxed(chart.legend_at) }),
      },
    }),
  };
}

/** An outline so many times as wide and as high. An arc says its two sizes first, then three
 * things that stay, and where it ends. */
export function grownPath(d: string, across: number, down: number) {
  return d.replace(/([MLCQA])([^MLCQAZ]*)/g, (_, step: string, sizes: string) =>
    [
      step,
      (sizes.match(/-?[\d.]+(?:e-?\d+)?/g) ?? [])
        .map((size, at) => {
          if (step === "A" && at > 1 && at < 5) return size;
          const own =
            (step === "A" && at > 4 ? at - 1 : at) % 2 ? down : across;
          return String(+(Number(size) * own).toFixed(2));
        })
        .join(" "),
    ].join(""),
  );
}

/** What lies on a sheet or in a document: a chart, a picture or shapes, in a box of their own.
 * `words` draws what's written in a document's text boxes. */
export function drawThing(
  { shapes, w, h }: { shapes: SlideShape[]; w: number; h: number },
  picture: Picture,
  words?: Words,
): HTMLElement {
  const surface = document.createElement("div");
  surface.className = "slide-surface";
  surface.style.width = px(w);
  surface.style.height = px(h);
  for (const shape of shapes)
    surface.append(drawShape(shape, picture, false, words));
  return surface;
}

type Words = (blocks: WordBlock[]) => HTMLElement[];

/** A picture that fills something: stretched over it, or where it's put, once or in tiles. */
function covered(
  url: string,
  { put, tiles }: { put?: number[]; tiles?: boolean },
  unit = px,
) {
  if (!put) return `url("${url}") center / 100% 100% no-repeat`;
  const [x, y, w, h] = put.map(unit);
  return `url("${url}") ${x} ${y} / ${w} ${h} ${tiles ? "repeat" : "no-repeat"}`;
}

function drawShape(
  shape: SlideShape,
  picture: Picture,
  editable: boolean,
  words?: Words,
): HTMLElement {
  const box = document.createElement("div");
  box.className = "slide-shape";
  box.dataset.kind = shape.type;
  setPlace(box, shape);
  if (shape.fixed) box.dataset.fixed = "";
  if (shape.type === "other") {
    box.dataset.label = shape.label ?? "";
    return box;
  }
  if (shape.type === "table") {
    box.append(drawTable(shape, picture, editable));
    return box;
  }
  if (shape.fits && shape.blocks && words && !shape.paths && !shape.rotate)
    return drawFitting(box, shape, words(shape.blocks));
  if (shape.type === "picture" && shape.shadow)
    box.style.filter = `drop-shadow(${shape.shadow})`;
  drawLook(box, shape, picture);
  if (shape.type !== "text") return box;
  if (shape.grows && editable)
    box.dataset.grows = shape.wrap === false ? "both" : "down";
  if (shape.blocks && words) {
    const held = { ...shape, paragraphs: [] } as SlideShape & SlideWords;
    const inside = drawWords(held, shape, picture, false);
    inside.append(...words(shape.blocks));
    // Words that don't fit aren't seen, unless the shape is as high as they are.
    if (!shape.fits) inside.style.overflow = "hidden";
    box.append(inside);
    return box;
  }
  if (isSeat(shape)) {
    if (editable && shape.placeholder === "pic") box.append(drawSeat());
    return box;
  }
  const said = hasWords(shape);
  if (shape.paragraphs && (said || !shape.fixed))
    box.append(drawWords(shape as SlideWords, shape, picture, editable));
  return box;
}

const hasWords = ({ paragraphs = [] }: SlideShape) =>
  paragraphs.some((one) => one.runs.some((run) => run.text));
/** A layout's place for something that isn't text, which has nothing in it yet. */
const SEATS = new Set(["pic", "tbl", "chart", "dgm", "media", "clipArt"]);
export const isSeat = (shape: SlideShape) =>
  SEATS.has(shape.placeholder ?? "") && !hasWords(shape);

/** Asks for a picture where one should be. */
function drawSeat() {
  const seat = document.createElement("div");
  seat.className = "slide-seat";
  const button = document.createElement("button");
  button.type = "button";
  const icon = document.createElementNS(SVG, "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(SVG, "path");
  // A frame with hills and the sun.
  path.setAttribute(
    "d",
    "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM21 15l-3.1-3.1a2 2 0 0 0-2.8 0L6 21M7 9a2 2 0 1 0 4 0a2 2 0 1 0-4 0",
  );
  icon.append(path);
  button.append(icon, "Add a picture");
  seat.append(button);
  return seat;
}

/** What a shape is without its words. */
function drawLook(box: HTMLElement, shape: SlideShape, picture: Picture) {
  if (shape.type === "art") return box.append(drawArt(shape));
  if (shape.type === "picture") drawPicture(box, shape, picture);
  drawGround(box, shape, picture);
  if (shape.type === "chart" && shape.chart)
    box.append(drawChart(shape.chart, shape.w, shape.h));
}

/** A text box that's as high as the words in it. */
function drawFitting(
  box: HTMLElement,
  shape: SlideShape,
  words: HTMLElement[],
) {
  const [left, top, right, bottom] = shape.insets ?? [7.2, 3.6, 7.2, 3.6];
  const { style } = box;
  box.dataset.fits = "";
  style.height = "auto";
  style.boxSizing = "border-box";
  style.padding = [top, right, bottom, left].map((side) => pt(side!)).join(" ");
  if (shape.fill) style.background = shape.fill;
  if (shape.radius) style.borderRadius = px(shape.radius);
  if (shape.line)
    style.border = `${px(shape.line.width)} ${shape.line.dash ? "dashed" : "solid"} ${shape.line.color}`;
  if (shape.shadow) style.boxShadow = shape.shadow;
  box.append(...words);
  return box;
}

/** Words drawn as a picture, as wide and as high as their box: "DRAFT" across a page. */
function drawArt({ w, h, text = "", font, bold, fill, opacity }: SlideShape) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", "slide-ground");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", text);
  svg.style.width = px(w);
  svg.style.height = px(h);
  const words = document.createElementNS(SVG, "text");
  // Capitals are as high as the box; what hangs below the line needs room there.
  const low = /[a-z]/.test(text) && /[gjpqy,;]/.test(text) ? 0.24 : 0.02;
  const size = h / (0.72 + low);
  for (const [name, value] of [
    ["x", 0],
    ["y", size * 0.72],
    ["font-size", size],
    ["font-weight", bold ? 700 : 400],
    ["textLength", w],
    ["lengthAdjust", "spacingAndGlyphs"],
    ["fill", fill || "#000"],
    ["fill-opacity", opacity ?? 1],
  ] as const)
    words.setAttribute(name, String(value));
  if (font) words.style.fontFamily = fontStack(font);
  words.textContent = text;
  svg.append(words);
  return svg;
}

/* What a shape is before anything is written on it. */

const roundRect = (w: number, h: number, r: number) =>
  `M${r} 0H${w - r}A${r} ${r} 0 0 1 ${w} ${r}V${h - r}A${r} ${r} 0 0 1 ${w - r} ${h}H${r}A${r} ${r} 0 0 1 0 ${h - r}V${r}A${r} ${r} 0 0 1 ${r} 0Z`;

function drawGround(box: HTMLElement, shape: SlideShape, picture: Picture) {
  const { w, h, line, fill } = shape;
  const image = shape.type === "picture" ? undefined : shape.image;
  const filled = shape.type !== "picture" && (fill || image);
  if (!filled && !line) return;
  const shade = shape.shadow ? `drop-shadow(${shape.shadow})` : "";
  if (filled && !line && !shape.paths) {
    // Only an area, as most are.
    const area = document.createElement("div");
    area.className = "slide-ground";
    area.style.background = image
      ? covered(picture(image), shape)
      : (fill ?? "");
    if (shape.radius) area.style.borderRadius = px(shape.radius);
    if (shape.opacity !== undefined) area.style.opacity = String(shape.opacity);
    if (shade) area.style.filter = shade;
    box.append(area);
    return;
  }
  const paths: NonNullable<SlideShape["paths"]> = shape.paths ?? [
    {
      d: shape.radius ? roundRect(w, h, shape.radius) : `M0 0H${w}V${h}H0Z`,
      fill: true,
      stroke: true,
    },
  ];
  if (image) {
    // The picture shows through the outline; its size is in points, as the path is.
    const area = document.createElement("div");
    area.className = "slide-ground";
    Object.assign(area.style, {
      inset: "auto",
      left: "0",
      top: "0",
      width: `${w}px`,
      height: `${h}px`,
      transform: `scale(${PT})`,
      transformOrigin: "0 0",
      background: covered(picture(image), shape, (value) => `${value}px`),
      clipPath: clipped(paths),
      opacity: String(shape.opacity ?? 1),
    });
    box.append(area);
  }
  const wide = Math.max(w, 1);
  const tall = Math.max(h, 1);
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", "slide-ground");
  svg.setAttribute("viewBox", `0 0 ${wide} ${tall}`);
  svg.setAttribute("aria-hidden", "true");
  // Nothing's behind the words of a shape that's only a line around them.
  if (!filled) svg.dataset.line = "";
  svg.style.width = px(wide);
  svg.style.height = px(tall);
  if (shape.flip)
    svg.style.transform = `scale(${shape.flip.includes("h") ? -1 : 1}, ${shape.flip.includes("v") ? -1 : 1})`;
  if (shade) svg.style.filter = shade;
  const paint = shape.gradient && !image ? gradient(svg, shape.gradient) : fill;
  for (const path of paths) {
    const drawn = document.createElementNS(SVG, "path");
    drawn.setAttribute("d", path.d);
    drawn.setAttribute(
      "fill",
      path.fill && paint && !image && shape.type !== "picture" ? paint : "none",
    );
    drawn.setAttribute("fill-rule", "evenodd");
    svg.append(drawn);
    if (path.shade && filled) {
      // A side in more or less light than the rest: the lid of a can.
      const side = drawn.cloneNode() as SVGPathElement;
      side.setAttribute("fill", path.shade > 0 ? "#fff" : "#000");
      side.setAttribute("fill-opacity", String(Math.abs(path.shade)));
      svg.append(side);
    }
    if (line && path.stroke) stroke(svg, svg.lastChild as SVGPathElement, line);
  }
  if (shape.type === "line" && shape.thing)
    for (const { d } of paths) {
      // It's pressed as if it were wider.
      const near = document.createElementNS(SVG, "path");
      near.setAttribute("class", "slide-near");
      near.setAttribute("d", d);
      svg.append(near);
    }
  box.append(svg);
}

const clipped = (paths: NonNullable<SlideShape["paths"]>) =>
  `path(evenodd, "${paths.map((path) => path.d).join(" ")}")`;

let names = 0;

function gradient(
  svg: SVGSVGElement,
  { stops, angle = 0, round }: NonNullable<SlideShape["gradient"]>,
) {
  const id = `slide-paint-${++names}`;
  const made = document.createElementNS(
    SVG,
    round ? "radialGradient" : "linearGradient",
  );
  made.id = id;
  const set = (name: string, value: number) =>
    made.setAttribute(name, String(+value.toFixed(4)));
  if (round) {
    set("cx", round[0] / 100);
    set("cy", round[1] / 100);
    set("r", 0.7071 + Math.hypot(round[0] - 50, round[1] - 50) / 100);
  } else {
    const turn = (angle * Math.PI) / 180;
    set("x1", 0.5 - Math.cos(turn) / 2);
    set("y1", 0.5 - Math.sin(turn) / 2);
    set("x2", 0.5 + Math.cos(turn) / 2);
    set("y2", 0.5 + Math.sin(turn) / 2);
  }
  for (const [at, color] of stops) {
    const stop = document.createElementNS(SVG, "stop");
    stop.setAttribute("offset", `${at}%`);
    stop.setAttribute("stop-color", color);
    made.append(stop);
  }
  svg.append(made);
  return `url(#${id})`;
}

function stroke(svg: SVGSVGElement, path: SVGPathElement, line: SlideLine) {
  path.setAttribute("stroke", line.color);
  path.setAttribute("stroke-width", String(line.width));
  if (line.dash)
    path.setAttribute(
      "stroke-dasharray",
      line.dash.map((part) => part * line.width).join(" "),
    );
  for (const [end, arrow] of [
    ["start", line.head],
    ["end", line.tail],
  ] as const)
    if (arrow)
      path.setAttribute(`marker-${end}`, `url(#${tip(svg, line, arrow)})`);
}

/** The end of a line, as wide and long as so many of its widths. */
function tip(svg: SVGSVGElement, line: SlideLine, arrow: SlideArrow) {
  const id = `slide-tip-${++names}`;
  const marker = document.createElementNS(SVG, "marker");
  const width = Math.max(line.width, ARROW);
  marker.id = id;
  marker.setAttribute("viewBox", "0 0 10 10");
  marker.setAttribute("markerWidth", String(arrow.l * width));
  marker.setAttribute("markerHeight", String(arrow.w * width));
  marker.setAttribute("preserveAspectRatio", "none");
  marker.setAttribute("markerUnits", "userSpaceOnUse");
  marker.setAttribute("orient", "auto-start-reverse");
  const middle = arrow.type === "oval" || arrow.type === "diamond";
  marker.setAttribute("refX", middle ? "5" : "9.4");
  marker.setAttribute("refY", "5");
  const drawn = document.createElementNS(SVG, "path");
  drawn.setAttribute(
    "d",
    {
      oval: "M0 5A5 5 0 1 1 10 5A5 5 0 1 1 0 5Z",
      diamond: "M0 5L5 0L10 5L5 10Z",
      stealth: "M0 0L10 5L0 10L3.2 5Z",
      arrow: "M1.5 1L9 5L1.5 9",
    }[arrow.type] ?? "M0 0L10 5L0 10Z",
  );
  if (arrow.type === "arrow") {
    drawn.setAttribute("fill", "none");
    drawn.setAttribute("stroke", line.color);
    drawn.setAttribute("stroke-width", String(10 / Math.max(arrow.w, 2)));
  } else drawn.setAttribute("fill", line.color);
  marker.append(drawn);
  svg.append(marker);
  return id;
}

function drawPicture(box: HTMLElement, shape: SlideShape, picture: Picture) {
  if (!shape.image) return;
  const crop = document.createElement("div");
  crop.className = "slide-crop";
  if (shape.radius) crop.style.borderRadius = px(shape.radius);
  const img = document.createElement("img");
  img.src = picture(shape.image);
  img.alt = shape.alt ?? shape.says?.join(" ").slice(0, 400) ?? "";
  img.draggable = false;
  if (shape.opacity !== undefined) img.style.opacity = String(shape.opacity);
  const [left, top, right, bottom] = shape.cut ?? [0, 0, 0, 0];
  const wide = Math.max(1 - left - right, 0.01);
  const tall = Math.max(1 - top - bottom, 0.01);
  if (shape.cut)
    Object.assign(img.style, {
      width: `${100 / wide}%`,
      height: `${100 / tall}%`,
      left: `${(-100 * left) / wide}%`,
      top: `${(-100 * top) / tall}%`,
    });
  if (shape.paths) {
    const { w, h } = shape;
    Object.assign(crop.style, {
      inset: "auto",
      left: "0",
      top: "0",
      width: `${w}px`,
      height: `${h}px`,
      transform: `scale(${PT})`,
      transformOrigin: "0 0",
      clipPath: clipped(shape.paths),
    });
  }
  if (shape.flip)
    img.style.transform = `scale(${shape.flip.includes("h") ? -1 : 1}, ${shape.flip.includes("v") ? -1 : 1})`;
  crop.append(img);
  box.append(crop);
}

/* Words. */

/** Where the words of a shape stand in it. */
function setWords(box: HTMLElement, words: SlideWords, shape: SlideShape) {
  const [left, top, right, bottom] = words.insets;
  box.style.padding = [top, right, bottom, left].map(pt).join(" ");
  if (words.turned) {
    // Written along the other side of its box.
    Object.assign(box.style, {
      inset: "auto",
      width: px(shape.h),
      height: px(shape.w),
      left: px((shape.w - shape.h) / 2),
      top: px((shape.h - shape.w) / 2),
    });
  }
  const turn = (words.turned ?? 0) + (shape.upright ?? 0);
  if (turn) box.style.transform = `rotate(${turn}deg)`;
}

function drawWords(
  words: SlideWords,
  shape: SlideShape,
  picture: Picture,
  editable: boolean,
): HTMLElement {
  const box = document.createElement("div");
  box.className = "slide-text";
  box.dataset.anchor = words.anchor;
  setWords(box, words, shape);
  if (words.wrap === false) box.dataset.wrap = "no";
  if (words.columns) box.style.columns = String(words.columns);
  const { paragraphs } = words;
  const prompt = shape.prompt ?? PROMPTS[shape.placeholder ?? ""];
  write(
    box,
    words,
    picture,
    editable,
    shape.placeholder === "title" ? "Slide title" : "Text box",
  );
  const [line] = box.children;
  if (prompt && editable && line instanceof HTMLElement) {
    box.dataset.prompt = prompt;
    box.dataset.seat = shape.placeholder;
    if (paragraphs.every((one) => !one.runs.some((run) => run.text)))
      box.toggleAttribute("data-empty", true);
    // It stands where what's typed will, and looks like that.
    for (const name of LIKE) box.style[name] = line.style[name];
    const { paddingInlineStart: at } = line.style;
    if (at) box.style.setProperty("--prompt-at", at);
  }
  return box;
}

function write(
  box: HTMLElement,
  { paragraphs, scale = 1 }: SlideWords,
  picture: Picture,
  editable: boolean,
  name: string,
) {
  if (editable && paragraphs.some((paragraph) => !paragraph.locked))
    typable(box, name);
  for (const paragraph of paragraphs)
    box.append(drawParagraph(paragraph, picture, scale, editable));
  // Each text is by itself, whatever lies over or under it.
  const first = paragraphs.find((one) => one.id);
  if (editable && first) box.dataset.cell = box.dataset.first = first.id;
}

/** Has something be typed into, and says what it is. */
export function typable(box: HTMLElement, name: string) {
  box.contentEditable = "true";
  box.tabIndex = 0;
  box.spellcheck = true;
  box.setAttribute("role", "textbox");
  box.setAttribute("aria-multiline", "true");
  box.setAttribute("aria-label", name);
}

/** Which letter of the opened deck each looks like, for a paragraph that's typed into: by its name
 * and their place in there, unless they say it themselves. */
function namesOf(id: string): Inks {
  let at = 0;
  return {
    other: () => null,
    dress: ({ dataset }, run) => {
      dataset.run = run.as ?? (id ? `${id}:${at}` : PLAIN);
      if (run.set) dataset.set = JSON.stringify(run.set);
      at += lengthOf(run.text ?? "");
    },
  };
}

export function drawParagraph(
  paragraph: SlideParagraph,
  picture: Picture,
  scale: number,
  editable = false,
) {
  const p = document.createElement("p");
  if (paragraph.id) p.dataset.id = paragraph.id;
  if (paragraph.locked) {
    p.contentEditable = "false";
    p.dataset.locked = "yes";
  }
  const { style } = p;
  style.textAlign = paragraph.align;
  style.fontSize = pt(paragraph.size * scale);
  style.lineHeight = paragraph.leading
    ? pt(paragraph.leading * scale)
    : String(+(1.2 * (paragraph.line ?? 1)).toFixed(3));
  if (paragraph.before) style.marginTop = pt(paragraph.before * scale);
  if (paragraph.after) style.marginBottom = pt(paragraph.after * scale);
  if (paragraph.rtl) p.dir = "rtl";
  if (paragraph.left) style.paddingInlineStart = pt(paragraph.left);
  if (paragraph.level) p.dataset.level = String(paragraph.level);
  if (paragraph.count) p.dataset.count = paragraph.count.join(" ");
  if (paragraph.bullet) {
    // A checked box and the like are letters: phones would draw them as small pictures.
    p.dataset.bullet = paragraph.bullet.replace(
      /[\u2611\u2714\u263a]/,
      "$&\ufe0e",
    );
    const at = Math.max(0, paragraph.left + paragraph.indent);
    const before = paragraph.rtl ? "right" : "left";
    if (paragraph.left <= at || ![before, "justify"].includes(paragraph.align))
      // Not in front of the text's edge: it goes with the first word.
      p.dataset.sign = "inline";
    for (const [name, value] of [
      ["at", at && pt(at)],
      ["gap", paragraph.left > at && pt(paragraph.left - at)],
      ["color", paragraph.bullet_color],
      ["size", paragraph.bullet_size && `${paragraph.bullet_size}em`],
      ["font", paragraph.bullet_font && fontStack(paragraph.bullet_font)],
      ["weight", paragraph.bullet_bold && "700"],
      ["style", paragraph.bullet_italic && "italic"],
    ] as const)
      if (value) style.setProperty(`--sign-${name}`, value);
  } else if (paragraph.indent) style.textIndent = pt(paragraph.indent);
  if (paragraph.color) style.color = paragraph.color;
  if (paragraph.font) style.fontFamily = fontStack(paragraph.font);
  if (paragraph.bold) style.fontWeight = "700";
  if (paragraph.italic) style.fontStyle = "italic";
  if (paragraph.caps === "all") style.textTransform = "uppercase";
  if (paragraph.caps === "small") style.fontVariantCaps = "small-caps";
  if (paragraph.spacing) style.letterSpacing = pt(paragraph.spacing);
  const { runs, end, id } = paragraph;
  const inks = editable && !paragraph.locked ? namesOf(id) : undefined;
  // What's typed on a line without words looks as that says.
  const line = runs.some((run) => run.text) ? undefined : (runs[0] ?? end);
  if (inks && line) p.append(emptyLine(line, picture, scale, inks));
  else {
    p.append(drawRuns(runs, picture, scale, inks));
    lastLine(p, runs);
  }
  p.toggleAttribute("data-blank", !p.textContent);
  return p;
}

/** Counts the numbers of the paragraphs in a box, as they follow each other now. Those without
 * words aren't counted. */
export function recount(box: Element) {
  const counts = new Map<number, number>();
  for (const { dataset, textContent } of box.querySelectorAll("p")) {
    const level = Number(dataset.level ?? 0);
    const [kind, from] = dataset.count?.split(" ") ?? [];
    for (const known of [...counts.keys()])
      if (known > level || (known === level && !kind)) counts.delete(known);
    if (!kind) continue;
    const before = counts.get(level);
    if (textContent) counts.set(level, (before ?? Number(from) - 1) + 1);
    const sign = numbered(counts.get(level) ?? Number(from), kind);
    if (dataset.bullet !== sign) dataset.bullet = sign;
  }
}

/** "alphaLcPeriod" and 3: "c.". */
export function numbered(count: number, kind: string) {
  let text = String(count);
  if (kind.startsWith("alpha")) {
    text = "";
    for (let left = Math.max(count, 1); left; left = Math.floor(--left / 26))
      text = String.fromCharCode(97 + ((left - 1) % 26)) + text;
  } else if (kind.startsWith("roman")) text = counted(count, "lowerRoman");
  if (kind.includes("Uc")) text = text.toUpperCase();
  if (kind.endsWith("ParenBoth")) return `(${text})`;
  if (kind.endsWith("ParenR")) return `${text})`;
  return kind.endsWith("Plain") ? text : `${text}.`;
}

/* Tables. */

function drawTable(
  shape: SlideShape,
  picture: Picture,
  editable: boolean,
): HTMLElement {
  const table = document.createElement("table");
  table.className = "slide-grid";
  const { cols = [], rows = [] } = shape;
  const widths = document.createElement("colgroup");
  widths.append(...cols.map(() => document.createElement("col")));
  const body = document.createElement("tbody");
  rows.forEach((row, r) => {
    const line = document.createElement("tr");
    row.cells.forEach((cell, c) => {
      const box = document.createElement(shape.head && !r ? "th" : "td");
      box.className = "slide-cell";
      if (cell.span) box.colSpan = cell.span;
      if (cell.down) box.rowSpan = cell.down;
      dressCell(box, cell, picture);
      write(box, cell, picture, editable, `Row ${r + 1}, cell ${c + 1}`);
      line.append(box);
    });
    body.append(line);
  });
  table.append(widths, body);
  setGrid(
    table,
    cols,
    rows.map(({ h }) => h),
  );
  if (editable) {
    // From now on each is called by where it was.
    const lines = [...table.rows];
    for (const all of [table.querySelectorAll("col"), lines])
      all.forEach((one, at) => (one.dataset.is = String(at)));
    for (const { box, row, column } of spotsOf(lines))
      box.dataset.is = `${row}.${column}`;
  }
  return table;
}

/** How wide the columns of a table are, and how high its rows at the least, in points. */
export function setGrid(
  table: HTMLTableElement,
  cols: number[],
  rows: number[],
) {
  table.style.width = px(cols.reduce((sum, col) => sum + col, 0));
  const say = (one: HTMLElement, side: "width" | "height", size = 0) => {
    one.dataset.size = String(size);
    one.style[side] = px(size);
  };
  table
    .querySelectorAll("col")
    .forEach((col, at) => say(col, "width", cols[at]));
  [...table.rows].forEach((row, at) => say(row, "height", rows[at]));
}

/** The look of a cell, whatever is in it. */
export function dressCell(
  { style }: HTMLElement,
  cell: SlideCell,
  picture: Picture,
) {
  const [left, top, right, bottom] = cell.insets;
  style.padding = [top, right, bottom, left].map(pt).join(" ");
  style.verticalAlign = cell.anchor;
  style.background = cell.image
    ? covered(picture(cell.image), cell)
    : cell.fill;
  style.writingMode = !cell.turned
    ? ""
    : cell.turned < 0
      ? "sideways-lr"
      : "vertical-rl";
  for (const [side, name] of [
    ["t", "Top"],
    ["r", "Right"],
    ["b", "Bottom"],
    ["l", "Left"],
  ] as const) {
    const line = cell.lines[side];
    style[`border${name}`] = line
      ? `${px(line.width)} ${line.dash ? "dashed" : "solid"} ${line.color}`
      : "";
  }
}
