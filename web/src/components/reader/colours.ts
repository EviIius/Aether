import type { Swatch } from "./Tools";

/** The colours of a slide's theme, for what stands on it and what's written there. */

const parts = (colour: string) =>
  [1, 3, 5].map((at) => parseInt(colour.slice(at, at + 2), 16) / 255);

/** From 0 for black to 1 for white, as eyes see it. */
function lightOf(colour: string) {
  const [red = 0, green = 0, blue = 0] = parts(colour).map((one) =>
    one <= 0.04045 ? one / 12.92 : ((one + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

/** How two colours stand on each other: from 1, for the same, to 21. Words are read from 4.5 on. */
export function contrast(one: string, other: string) {
  const [a, b] = [lightOf(one), lightOf(other)];
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

const by = (word: string, shares: number[]) =>
  shares.map((share) => `${word} ${share}%`);

/** What PowerPoint calls the five variants of a colour, by how light that is: those that the server
 * works out (drawing.py). */
function variants(colour: string) {
  const all = parts(colour);
  const light = (Math.max(...all) + Math.min(...all)) / 2;
  if (light > 0.995) return by("darker", [5, 15, 25, 35, 50]);
  if (light > 0.8) return by("darker", [10, 25, 50, 75, 90]);
  if (light < 0.005) return by("lighter", [50, 35, 25, 15, 5]);
  if (light < 0.2) return by("lighter", [90, 75, 50, 25, 10]);
  return [...by("lighter", [80, 60, 40]), ...by("darker", [25, 50])];
}

/** The colour of a slide's ground, that of its words, and those it accents things with. */
const main = ([ground, words, , , ...rest]: string[]) =>
  ground && words ? [ground, words, ...rest.slice(0, 6)] : [];
const nameOf = (at: number) => ["Background", "Text"][at] ?? `Accent ${at - 1}`;

/** Those that letters can have. */
export function inksOf(palette: string[] = []): Swatch[] {
  const [ground, , ...accents] = main(palette);
  if (!ground) return [];
  return [
    ["", "Automatic"],
    [ground, "Background"],
    ...accents.map((colour, at): Swatch => [colour, nameOf(at + 2)]),
  ];
}

/** Those that something can be filled with: eight beside each other, and under each its variants. */
export function paintsOf(palette: string[] = []): Swatch[] {
  const own = main(palette);
  const more = own.map(variants);
  return [
    ...own.map((colour, at): Swatch => [colour, nameOf(at)]),
    ...palette.slice(10).map((colour, at): Swatch => {
      const column = at % own.length;
      const row = Math.floor(at / own.length);
      return [colour, `${nameOf(column)}, ${more[column]![row]}`];
    }),
  ];
}

/** Which of a slide's two colours for words is seen better on something. */
export const seenOn = (ground: string, palette: string[] = []) => {
  const [paper = "#FFFFFF", ink = "#000000"] = palette;
  return contrast(paper, ground) > contrast(ink, ground) ? paper : ink;
};
