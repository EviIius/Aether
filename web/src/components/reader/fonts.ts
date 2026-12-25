import { paragraphsOf, type SlidesModel, type WordBlock } from "@/lib/files";

/** Office's fonts on a machine that has few of them. */

const FONTS: Record<string, string> = {
  calibri: "Calibri, Carlito, 'Like Calibri', system-ui, sans-serif",
  "calibri light":
    "'Calibri Light', Calibri, Carlito, 'Like Calibri', system-ui, sans-serif",
  candara: "Candara, Calibri, Carlito, 'Like Calibri', system-ui, sans-serif",
  corbel: "Corbel, Calibri, Carlito, 'Like Calibri', system-ui, sans-serif",
  cambria: "Cambria, Caladea, Georgia, serif",
  arial: "Arial, Helvetica, sans-serif",
  "arial narrow": "'Arial Narrow', 'Helvetica Neue', Arial, sans-serif",
  helvetica: "Helvetica, Arial, sans-serif",
  "segoe ui": "'Segoe UI', 'Like Aptos', system-ui, sans-serif",
  "times new roman": "'Times New Roman', Times, serif",
  georgia: "Georgia, serif",
  garamond: "Garamond, 'EB Garamond', Georgia, serif",
  aptos: "Aptos, 'Like Aptos', system-ui, sans-serif",
  "aptos display":
    "'Aptos Display', Aptos, 'Like Aptos', system-ui, sans-serif",
  "courier new": "'Courier New', ui-monospace, monospace",
  consolas: "Consolas, ui-monospace, monospace",
  // What Office has and an iPhone doesn't, and what comes nearest there.
  "century gothic": "'Century Gothic', 'Avenir Next', Futura, sans-serif",
  "tw cen mt": "'Tw Cen MT', Futura, 'Avenir Next', sans-serif",
  "gill sans mt": "'Gill Sans MT', 'Gill Sans', sans-serif",
  "franklin gothic book":
    "'Franklin Gothic Book', 'Helvetica Neue', sans-serif",
  "franklin gothic medium":
    "'Franklin Gothic Medium', 'Helvetica Neue', sans-serif",
  "trebuchet ms": "'Trebuchet MS', sans-serif",
  tahoma: "Tahoma, Verdana, sans-serif",
  verdana: "Verdana, sans-serif",
  "lucida sans unicode": "'Lucida Sans Unicode', 'Lucida Grande', sans-serif",
  "palatino linotype": "'Palatino Linotype', Palatino, serif",
  "book antiqua": "'Book Antiqua', Palatino, serif",
  constantia: "Constantia, Georgia, serif",
  "bookman old style": "'Bookman Old Style', Bookman, Georgia, serif",
  "century schoolbook": "'Century Schoolbook', Georgia, serif",
  "goudy old style": "'Goudy Old Style', 'Hoefler Text', Georgia, serif",
  rockwell: "Rockwell, 'American Typewriter', Georgia, serif",
  perpetua: "Perpetua, 'Hoefler Text', Georgia, serif",
};

/** Those everybody has or knows, to choose from in a document that doesn't have them yet. */
const USUAL = [
  ...["Aptos", "Arial", "Calibri", "Cambria", "Courier New", "Garamond"],
  ...["Georgia", "Palatino Linotype", "Times New Roman", "Trebuchet MS"],
  "Verdana",
];

/** The fonts to choose from: a file's own, those with the most letters first, and then the others.
 * `own` is how many are its own. */
export type Fonts = { all: string[]; own: number };

function offered(said: Iterable<[font?: string, text?: string]>): Fonts {
  const letters = new Map<string, number>();
  for (const [font, text] of said)
    if (font && text?.trim())
      letters.set(font, (letters.get(font) ?? 0) + text.length);
  const own = [...letters]
    .sort(([, one], [, other]) => other - one)
    .slice(0, 8)
    .map(([name]) => name);
  const others = USUAL.filter((name) => !own.includes(name));
  return { all: [...own, ...others], own: own.length };
}

/** For a document, whose words have this font if they don't say another. */
export function fontsFor(blocks: WordBlock[], usual?: string) {
  function* said(all: WordBlock[]): Generator<[string?, string?]> {
    for (const block of all)
      if (block.type === "p")
        for (const { font = block.look.font, text } of block.runs)
          yield [font, text];
      else
        for (const row of block.rows)
          for (const cell of row.cells) yield* said(cell.blocks);
  }
  return offered([[usual, "."], ...said(blocks)]);
}

/** And for a deck. */
export function fontsOn({ slides }: SlidesModel) {
  const all = slides.flatMap(paragraphsOf);
  return offered([
    ...all.map((one): [string?, string?] => [one.font, "."]),
    ...all.flatMap((one) =>
      one.runs.map((run): [string?, string?] => [
        run.font ?? one.font,
        run.text,
      ]),
    ),
  ]);
}

const SERIF = /roman|serif|garamond|baskerville|bodoni|caslon|didot|palatino/i;

/** A font by its name in a file, and what comes nearest where that isn't. */
export function fontStack(name?: string) {
  if (!name) return "";
  return (
    FONTS[name.toLowerCase()] ??
    `'${name.replace(/'/g, "")}', ${SERIF.test(name) ? "serif" : "system-ui, sans-serif"}`
  );
}

/** How high a line of a font is for its size, as Office has it: a font that stands in for
 * another has lines of its own, and a page's would end elsewhere. */
const LINES: Record<string, number> = {
  calibri: 1.2207,
  "calibri light": 1.2207,
  cambria: 1.1724,
  candara: 1.2207,
  consolas: 1.1709,
  constantia: 1.2207,
  corbel: 1.2207,
  aptos: 1.2207,
  "aptos display": 1.2207,
  arial: 1.1499,
  "arial narrow": 1.1475,
  "arial black": 1.4102,
  helvetica: 1.1499,
  "liberation sans": 1.1499,
  "liberation serif": 1.1499,
  "times new roman": 1.1499,
  times: 1.1499,
  "courier new": 1.1328,
  courier: 1.1328,
  georgia: 1.1362,
  verdana: 1.2153,
  tahoma: 1.207,
  "trebuchet ms": 1.1611,
  "comic sans ms": 1.3936,
  impact: 1.2197,
  "segoe ui": 1.3301,
  garamond: 1.1245,
  "book antiqua": 1.246,
  "palatino linotype": 1.3491,
  "century gothic": 1.226,
  "bookman old style": 1.17,
  "century schoolbook": 1.2,
  "franklin gothic book": 1.1328,
  "franklin gothic medium": 1.1328,
  "gill sans mt": 1.1592,
  "tw cen mt": 1.0898,
  rockwell: 1.1733,
  perpetua: 1.1475,
  "lucida console": 1,
  "open sans": 1.3618,
  "noto sans": 1.362,
  roboto: 1.1719,
  montserrat: 1.219,
  poppins: 1.5,
  "ms gothic": 1,
  "ms mincho": 1,
  simsun: 1.1406,
};

export const lineOf = (name?: string) =>
  LINES[(name ?? "").toLowerCase()] ?? 1.2;
