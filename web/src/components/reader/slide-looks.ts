import type {
  Dress,
  Look,
  Slide,
  SlideDress,
  SlideParagraph,
  SlideSaid,
  SlidesModel,
  SlideWords,
  WordRun,
} from "@/lib/files";
import {
  dyed,
  Typed,
  type Dressing,
  type Kind,
  type Named,
  type Sample,
  type Shape,
} from "./dressing";
import { isLocked, lengthOf, PLAIN, readRuns, saidOf } from "./paragraphs";
import { drawParagraph } from "./slide";
import { lifted } from "./word";

/** What the paragraphs of a deck look like while they're typed into. A paragraph is at one of nine
 * levels, and each says how what's at it looks; over that goes what the paragraph says itself. The
 * server works that out for the deck as it's opened (slide_model.py), and the page for what's said
 * of it since (`data-look`), so that it shows what the file will say. */

/** What all paragraphs of a text box or a cell have in common. */
export type Text = {
  levels: SlideSaid[];
  /** What a table's style says of the words in its cells. */
  base: Look;
  scale: number;
  tighter: number;
  title: boolean;
  /** The colour of links on its slide, and the font that numbers have. */
  links: string;
  major: string;
};

/** The size and the font of letters where nobody says one (slides.css). */
const USUAL = 18;
const FONT = "Calibri";
/** How far from its sign a paragraph begins, for how large its letters are: as PowerPoint has it. */
const HANGS: Record<Kind, [size: number, room: number][]> = {
  bullet: [
    [12, 13.5],
    [18, 22.5],
    [24, 27],
    [32, 36],
    [44, 45],
    [Infinity, 67.5],
  ],
  number: [
    [12, 18],
    [18, 27],
    [24, 36],
    [32, 40.5],
    [44, 58.5],
    [Infinity, 81],
  ],
};
const hangOf = (kind: Kind, size: number) =>
  HANGS[kind].find(([most]) => size <= most)![1];

/** What a paragraph has said since the deck was opened. */
const toldOf = (p: HTMLElement) => saidOf(p) as SlideDress | undefined;

/** One look over another. */
export const over = (
  one: SlideSaid = {},
  other: SlideSaid = {},
): SlideSaid => ({
  ...one,
  ...other,
  run: { ...one.run, ...other.run },
});

const kindIn = ({ bullet }: SlideSaid): Kind | "" =>
  bullet?.count ? "number" : bullet?.char ? "bullet" : "";

/** Where the sign of a level stands, or its words if it has none. */
const edgeOf = ({ left = 0, indent = 0 }: SlideSaid) =>
  Math.max(0, left + Math.min(0, indent));

/** What a paragraph says once something more has been said of it. Its numbers have the font of
 * the deck's titles, as PowerPoint gives them that. */
export function saying(
  own: SlideSaid = {},
  told: SlideDress = {},
  major = "",
): SlideSaid {
  const now: SlideSaid = { ...own };
  if (told.sign !== undefined) {
    delete now.bullet;
    delete now.bullet_font;
    delete now.bullet_color;
    delete now.bullet_size;
    if (told.sign === "") now.bullet = {};
    if (told.sign === "bullet") {
      now.bullet = { char: "•" };
      now.bullet_font = "Arial";
    }
    if (told.sign === "number") {
      now.bullet = { count: "arabicPeriod", from: 1 };
      now.bullet_font = major;
    }
  }
  for (const [name, value] of [
    ["left", told.left],
    ["indent", told.first],
  ] as const)
    if (value === null) delete now[name];
    else if (value !== undefined) now[name] = value;
  if (told.align) now.align = told.align;
  if (told.line) now.line = { share: told.line };
  return now;
}

const rounded = (value: number, to = 100) => Math.round(value * to) / to;

/** How a paragraph with these words is drawn that looks so: the same as the server says of one
 * that's in the file. */
export function shaped(
  said: SlideSaid,
  level: number,
  runs: WordRun[],
  { base, tighter, title }: Pick<Text, "base" | "tighter" | "title">,
): SlideParagraph {
  const shared: Look = { ...said.run, ...base };
  const [line] = runs;
  const bare = !runs.some((run) => run.text);
  const usual = (bare && line?.size) || (shared.size ?? USUAL);
  const words = runs.filter((run) => run.text?.trim());
  // Lines are as high as their largest words, whatever the paragraph would have.
  const size = words.length
    ? Math.max(...words.map((run) => run.size ?? usual))
    : usual;
  const spaced = (space: SlideSaid["before"]) =>
    rounded(space?.points ?? (space?.share ?? 0) * size * 1.2, 10);
  const { color, font, caps, spacing, b, i } = shared;
  const found: SlideParagraph = {
    ...{ id: "", locked: false, level, size, title, bullet: "" },
    align: said.align ?? "left",
    runs: runs.map((run) => ({
      ...(size !== usual && { size: usual }),
      ...run,
      text: run.text ?? "",
    })),
    left: Math.max(0, said.left ?? 0),
    indent: said.indent ?? 0,
    before: spaced(said.before),
    after: spaced(said.after),
    ...(said.rtl && { rtl: true }),
    ...(said.line?.points !== undefined
      ? { leading: said.line.points }
      : { line: rounded((said.line?.share ?? 1) - tighter, 1000) }),
    ...(color !== undefined && { color }),
    ...(font !== undefined && { font }),
    ...(caps !== undefined && { caps }),
    ...(spacing !== undefined && { spacing }),
    ...(b && { bold: true }),
    ...(i && { italic: true }),
  };
  const { bullet: sign, bullet_font, bullet_color, bullet_size } = said;
  if (!sign?.char && !sign?.count) return found;
  if (sign.count) found.count = [sign.count, sign.from ?? 1];
  // The page counts them as they follow each other.
  found.bullet = sign.char ?? "1.";
  // It looks like the first words after it, except in what's said of it.
  const first = words[0] ?? {};
  const large = ((first.size ?? usual) / size) * (bullet_size || 1);
  const looks = {
    bullet_color: bullet_color || first.color,
    bullet_size: Math.abs(large - 1) > 0.01 && rounded(large),
    bullet_font,
    bullet_bold: first.b,
    bullet_italic: first.i,
  };
  for (const [name, value] of Object.entries(looks))
    if (value) Object.assign(found, { [name]: value });
  return found;
}

/** What a run may look like without saying so itself: the server tells it all the same. */
const ALIKE = ["b", "i", "u", "size"] as const;

/** A run of the opened deck with only what it says of its look itself. */
export function itself(
  { own = [], text: _, ...look }: WordRun,
  block: Pick<SlideParagraph, "level" | "own">,
  { levels, base }: Pick<Text, "levels" | "base">,
): WordRun {
  const { run } = over(levels[block.level], block.own);
  const shared: Look = { size: USUAL, ...run, ...base };
  for (const key of ALIKE)
    if (!own.includes(key) && (look[key] || false) === (shared[key] || false))
      delete look[key];
  return look;
}

/** What's said of a paragraph's look on the page itself. */
const SHOWN = ["level", "count", "bullet", "sign", "blank"];

export class SlideLooks extends Typed implements Dressing {
  private blocks = new Map<string, SlideParagraph>();
  private texts = new Map<string, Text>();
  /** How a new text box looks on each slide, and the sets of levels there are for it. */
  private plain = new Map<string, Text>();
  private levels = new Map<string, SlideSaid[][]>();

  constructor(
    { slides, levels = [] }: SlidesModel,
    private picture: (part: string) => string,
  ) {
    super();
    slides.forEach((slide, at) => this.learn(String(at), slide, levels));
  }

  /** What's on a slide, by what that's called, with the levels its texts have. */
  learn(
    name: string,
    { shapes, plain = -1, links = "", major = "" }: Slide,
    levels: SlideSaid[][],
  ) {
    const both = { links, major };
    this.levels.set(name, levels);
    this.plain.set(name, {
      ...{ levels: levels[plain] ?? [{}], base: {}, scale: 1, tighter: 0 },
      ...{ title: false, ...both },
    });
    const told = (words: Partial<SlideWords>) => {
      const { paragraphs = [], scale = 1, tighter = 0, base = {} } = words;
      const own = levels[words.levels ?? -1] ?? [{}];
      for (const block of paragraphs) {
        if (!block.id) continue;
        const { title } = block;
        const text = { levels: own, base, scale, tighter, title, ...both };
        this.blocks.set(block.id, block);
        this.texts.set(block.id, text);
      }
    };
    for (const shape of shapes) {
      told(shape);
      for (const { cells } of shape.rows ?? []) cells.forEach(told);
    }
  }

  /** The same for one that's like another. */
  alike(name: string, slide: Slide, other: string) {
    this.learn(name, slide, this.levels.get(other)!);
  }

  /** The first paragraph of a new text box, or of a new table's cell with what its style says of the
   * words there (`base`). It's known by a name from now on. */
  fresh(name: string, slide: string, base: Look = {}): SlideParagraph {
    const text = { ...this.plain.get(slide)!, base };
    this.texts.set(name, text);
    return shaped(text.levels[0] ?? {}, 0, [], text);
  }

  /** The first paragraph of a new shape, as the server says that it looks there, with the levels
   * of what's written in it. */
  taken(
    name: string,
    slide: string,
    block: SlideParagraph,
    levels: SlideSaid[],
  ): SlideParagraph {
    this.texts.set(name, { ...this.plain.get(slide)!, levels });
    this.blocks.set(name, block);
    // Its letters may say something themselves, as the deck has it: they're called by its name.
    const end = block.end && { ...block.end, as: `${name}:0` };
    return { ...block, end, id: "" };
  }

  /** The table's style says something else of the words in a cell now, as that's in another row. */
  rebase(cell: HTMLElement, base: Look) {
    const all = [...cell.querySelectorAll<HTMLElement>("p")].filter(
      (p) => !isLocked(p),
    );
    const said = JSON.stringify(base);
    if (!all[0] || said === JSON.stringify(this.stand(all[0]).text.base))
      return;
    const were = all.map((p) => ({ words: this.words(p), was: this.of(p) }));
    cell.dataset.base = said;
    all.forEach((p, at) => this.again(p, were[at]!.words, were[at]!.was.look));
  }

  /** The paragraph it was, or that it's like, what it now says itself, and at which level. */
  private stand(p: HTMLElement) {
    const { id, like } = p.dataset;
    const known = id ?? like ?? "";
    const { first = "", base } =
      p.closest<HTMLElement>("[data-first]")?.dataset ?? {};
    const own = (this.texts.get(known) ?? this.texts.get(first))!;
    const text = base ? { ...own, base: JSON.parse(base) as Look } : own;
    const block = this.blocks.get(known);
    const told = toldOf(p);
    const level = told?.level ?? block?.level ?? 0;
    const says = saying(block?.own, told, text.major);
    const here = text.levels[level] ?? {};
    return { text, block, level, own: says, here, said: over(here, says) };
  }

  of(p: HTMLElement): Shape {
    const { text, level, said } = this.stand(p);
    const kind = kindIn(said);
    return {
      ...{ heading: 0, marker: "", before: 0, after: 0, level },
      align: said.align ?? "",
      line: said.line?.share ?? 1,
      ...(said.line?.points !== undefined && { leading: said.line.points }),
      left: Math.max(0, said.left ?? 0),
      first: said.indent ?? 0,
      ...(said.rtl && { rtl: true }),
      ...(kind && { list: kind }),
      look: { size: USUAL, font: FONT, ...said.run, ...text.base },
    };
  }

  /* Words. */

  /** What letters of the opened deck say of their look themselves, by one of them. */
  private own(name = ""): WordRun {
    const [id = "", place] = name.split(":");
    const block = this.blocks.get(id);
    if (!block) return {};
    let left = Number(place);
    const run = block.runs.find((one) => (left -= lengthOf(one.text)) < 0);
    // A line without words says how those will look that come.
    if (!run) return block.runs.length ? {} : { ...block.end };
    return itself(run, block, this.texts.get(id)!);
  }

  protected inked(_p: HTMLElement, { as, set }: Named): WordRun {
    const run = as === PLAIN ? {} : this.own(as);
    return set ? dyed(run, set) : run;
  }

  linked(run: WordRun): WordRun {
    return { ...run, color: this.links };
  }
  /** The colour links have on the slide that was typed on last. */
  private links = "";

  words(p: HTMLElement): WordRun[] {
    const { text, said } = this.stand(p);
    const look: Look = { ...said.run, ...text.base };
    this.links = text.links;
    return readRuns(p).map(({ b, i, ...run }) => {
      const { rid, link, ...own } =
        run.as === PLAIN ? ({} as WordRun) : this.own(run.as);
      // Letters that aren't of a link any more haven't its colour either.
      if (rid && !run.rid && !run.set?.color) delete own.color;
      const to = run.rid?.startsWith("+")
        ? { link: run.rid.slice(1) }
        : run.rid && link && { link };
      const from = {
        ...lifted(look),
        ...(to && !rid ? this.linked(own) : own),
        ...to,
      };
      for (const key of ["b", "i", "u", "s"] as const) delete from[key];
      const all: WordRun = {
        ...from,
        ...run,
        ...(!!b !== !!look.b && { b: !!b }),
        ...(!!i !== !!look.i && { i: !!i }),
      };
      return run.set ? dyed(all, {}) : all;
    });
  }

  private drawn(p: HTMLElement, runs: WordRun[]) {
    const { text, level, said } = this.stand(p);
    const block = shaped(said, level, runs, text);
    return drawParagraph(block, this.picture, text.scale, true);
  }

  draw(p: HTMLElement, runs: WordRun[]) {
    const fresh = this.drawn(p, runs);
    for (const name of SHOWN) {
      const value = fresh.dataset[name];
      if (value === undefined) delete p.dataset[name];
      else p.dataset[name] = value;
    }
    if (fresh.dir) p.dir = fresh.dir;
    else p.removeAttribute("dir");
    p.style.cssText = fresh.style.cssText;
    p.replaceChildren(...fresh.childNodes);
  }

  /** Whether it's drawn as its words ask for now: the largest of them say how high its lines are,
   * and the first how its sign looks. */
  fits(p: HTMLElement) {
    const fresh = this.drawn(p, this.words(p));
    return fresh.style.cssText === p.style.cssText;
  }

  protected piecesOf = (p: HTMLElement) => [p];

  protected sizes(p: HTMLElement) {
    const { scale } = this.stand(p).text;
    const own = this.of(p).look.size ?? USUAL;
    return { own, drawn: parseFloat(p.style.fontSize) / scale };
  }

  protected isPlain(p: HTMLElement) {
    const { own, drawn } = this.sizes(p);
    const plain = !Object.keys(lifted(this.of(p).look)).length;
    return Math.abs(own - drawn) < 0.02 && plain;
  }

  /* Paragraphs. */

  private tell(p: HTMLElement, more: SlideDress, words = this.words(p)) {
    const { look } = this.of(p);
    p.dataset.look = JSON.stringify({ ...toldOf(p), ...more });
    this.again(p, words, look);
  }

  /** Draws its words anew once it looks another way than it did: what they had of that they have of
   * how it looks now. */
  private again(p: HTMLElement, words: WordRun[], look: Look) {
    const was = lifted(look);
    const is = lifted(this.of(p).look);
    const alike = (run: WordRun) =>
      Object.keys(was).filter(
        (key) => run[key as keyof Look] === was[key as keyof Look],
      );
    this.draw(
      p,
      words.map((run) => {
        const own = { ...run };
        for (const key of alike(run)) delete own[key as keyof Look];
        return { ...is, ...own };
      }),
    );
  }

  /** What a document would say, in a deck's own terms: what its level has, it needn't. */
  say(
    p: HTMLElement,
    { list, left, first, ...more }: Dress,
    words?: WordRun[],
  ) {
    const { here } = this.stand(p);
    const asked = (value: number | undefined, usual = 0) =>
      value === undefined
        ? undefined
        : Math.abs(value - usual) < 0.05
          ? null
          : value;
    const told: SlideDress = {
      ...(more.align && { align: more.align }),
      ...(more.line && { line: more.line }),
      ...(list === null && { sign: kindIn(here) ? "" : null }),
      left: asked(left, here.left),
      first: asked(first, here.indent),
    };
    this.tell(p, JSON.parse(JSON.stringify(told)), words);
  }

  make(
    beside: HTMLElement,
    where: "before" | "after",
    runs: WordRun[],
    { like, look }: { like?: string; look?: Dress },
  ): HTMLElement {
    const p = document.createElement("p");
    if (like) p.dataset.like = like;
    if (look) p.dataset.look = JSON.stringify(look);
    beside[where](p);
    this.draw(p, runs);
    return p;
  }

  next() {
    return undefined;
  }

  indents(p: HTMLElement) {
    const { here, said } = this.stand(p);
    if (kindIn(here) && !kindIn(said)) return { left: edgeOf(here), first: 0 };
    return { left: here.left ?? 0, first: here.indent ?? 0 };
  }

  /* Lists. */

  kindOf({ list }: Pick<Shape, "list">) {
    return (list ?? "") as Kind | "";
  }

  begin(kind: Kind): Sample {
    return { list: kind };
  }

  /** Gives it a sign: that of its level, if that's of the kind, or as PowerPoint has them. */
  list(p: HTMLElement, { list }: Sample) {
    const kind = list as Kind;
    const { here } = this.stand(p);
    if (kindIn(here) === kind)
      return this.tell(p, { sign: null, left: null, first: null });
    const words = this.words(p);
    const size = words.find((run) => run.text?.trim())?.size;
    const room = hangOf(kind, size ?? this.of(p).look.size ?? USUAL);
    const left = edgeOf(here) + room;
    this.tell(p, { sign: kind, left, first: -room }, words);
  }

  unlisted(p: HTMLElement): Dress {
    return { list: null, left: edgeOf(this.stand(p).here), first: 0 };
  }

  leveled() {
    return true;
  }

  /** Has it go to another level. How far in it says itself that it begins goes along. */
  deeper(p: HTMLElement, step: 1 | -1) {
    const { text, level, own, here } = this.stand(p);
    const there = text.levels[level + step];
    if (!there) return false;
    const by = (there.left ?? 0) - (here.left ?? 0);
    const left = own.left === undefined ? undefined : own.left + by;
    this.tell(p, {
      level: level + step,
      ...(left !== undefined && { left: Math.max(0, left) }),
    });
    return true;
  }

  /* A deck has no styles to choose from. */

  styleOf() {
    return undefined;
  }
  restyle() {}
  heading() {
    return undefined;
  }
}
