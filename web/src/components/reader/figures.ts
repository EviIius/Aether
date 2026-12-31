import type { Slide, SlidesModel } from "@/lib/files";
import { says } from "./lists";
import { alike, drawSlide } from "./slide";
import { calledOf, everyOn, WORDS } from "./things";

/** The slides of a deck on the page, one under the other. Each has a name (`data-slide`): its number
 * as the deck was opened, or for one that was added since, one with a plus before it. What's on it
 * goes by that name, too: "s3o2", "s+1p0". */

export const isAdded = (name: string) => name.startsWith("+");
export const figuresIn = (deck: Element | null) =>
  [...(deck?.children ?? [])] as HTMLElement[];
export const nameOf = (figure: Element) =>
  (figure as HTMLElement).dataset.slide!;
export const figureOf = (at: Element | null) =>
  at?.closest<HTMLElement>(".slide") ?? null;
export const surfaceOf = (figure: Element) =>
  figure.querySelector<HTMLElement>(":scope > .slide-surface")!;

export function drawFigure(
  name: string,
  slide: Slide,
  size: SlidesModel["size"],
  picture: (part: string) => string,
  editable: boolean,
) {
  const figure = document.createElement("figure");
  figure.className = "slide";
  figure.dataset.slide = name;
  figure.toggleAttribute("data-hidden", !!slide.hidden);
  const caption = document.createElement("figcaption");
  caption.className = "slide-caption";
  caption.append(document.createElement("b"), slide.notes);
  figure.append(drawSlide(slide, size, picture, editable), caption);
  return figure;
}

/** Numbers the slides as they follow each other now: what's said of them, and what's on them.
 * `first` is the number of the first one. */
export function number(deck: HTMLElement, first = 1) {
  deck.dataset.first = String(first);
  figuresIn(deck).forEach((figure, at) => {
    const { dataset } = figure;
    if (dataset.index === String(at)) return;
    dataset.index = String(at);
    const hidden = dataset.hidden !== undefined ? " · Hidden" : "";
    figure.querySelector(".slide-caption > b")!.textContent =
      `${at + 1}${hidden}`;
    surfaceOf(figure).setAttribute("aria-label", `Slide ${at + 1}`);
    numbered(figure);
  });
}

/** What on a slide says its number says the one it has. */
export function numbered(figure: HTMLElement) {
  const { first = "1" } = figure.parentElement!.dataset;
  const own = String(Number(first) + Number(figure.dataset.index));
  for (const field of figure.querySelectorAll<HTMLElement>(
    "[data-field=slide]",
  ))
    if (field.textContent !== own) says(field, own);
}

/** A name on one slide as it is on another that's like it. */
const elsewhere = (from: string, to: string) => {
  const begins = new RegExp(`^s${from.replace("+", "\\+")}(?=[opt]\\d)`);
  return (name: string) => name.replace(begins, `s${to}`);
};

/** What's told of a slide, for one that's like it. */
export function toldAgain(slide: Slide, from: string, to: string): Slide {
  const rename = elsewhere(from, to);
  const NAMES = new Set(["id", "thing", "start", "end"]);
  const again = (value: unknown, key = ""): unknown => {
    if (typeof value === "string")
      return NAMES.has(key) ? rename(value) : value;
    if (Array.isArray(value)) return value.map((one) => again(one));
    if (!value || typeof value !== "object") return value;
    return Object.fromEntries(
      Object.entries(value).map(([key, one]) => [key, again(one, key)]),
    );
  };
  return again(slide) as Slide;
}

/** Another slide like this one, as it is now. What's new on it has other names there. */
export function twinOf(figure: HTMLElement, to: string, fresh: () => string) {
  const copy = figure.cloneNode(true) as HTMLElement;
  const rename = elsewhere(nameOf(figure), to);
  const added = new Map<string, string>();
  const things = everyOn(surfaceOf(copy));
  everyOn(surfaceOf(figure)).forEach((thing, at) => {
    alike(things[at]!, thing);
    const name = calledOf(thing);
    if (isAdded(name)) added.set(name, fresh());
  });
  // And so do new cells in its tables.
  for (const { dataset } of figure.querySelectorAll<HTMLElement>(
    ".slide-cell:not([data-is])",
  ))
    if (dataset.cell) added.set(dataset.cell, fresh());
  const NAMES = {
    // What it's called itself, and what's written in it.
    own: ["thing", "part", "start", "end", "cell"],
    // What it's like.
    like: ["like", "id", "run", "first"],
  };
  for (const { dataset } of copy.querySelectorAll<HTMLElement>("*")) {
    delete dataset.chosen;
    delete dataset.picked;
    for (const [kind, names] of Object.entries(NAMES))
      for (const name of names) {
        const said = dataset[name];
        if (!said) continue;
        const now = said
          .split(":")
          .map((part) => (kind === "own" && added.get(part)) || rename(part))
          .join(":");
        if (now !== said) dataset[name] = now;
      }
  }
  const { dataset: own } = surfaceOf(copy);
  if (own.apart) own.apart = own.apart.split(" ").map(rename).join(" ");
  copy.dataset.slide = to;
  delete copy.dataset.index;
  return copy;
}

/** What a slide is called in the list: its title, or else its first words. */
export function titleOf(figure: Element) {
  const said = (text?: Element) =>
    text?.textContent?.replace(/\s+/g, " ").trim();
  const own = [
    ...surfaceOf(figure).querySelectorAll<HTMLElement>(
      `.slide-shape:not([data-fixed]) ${WORDS}`,
    ),
  ];
  const title = own.find(({ dataset }) => /title/i.test(dataset.seat ?? ""));
  const words = said(title) || own.map(said).find(Boolean) || "No words";
  return words.length > 120 ? `${words.slice(0, 117)}…` : words;
}
