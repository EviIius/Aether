import type {
  Dress,
  Inked,
  Look,
  Plain,
  WordBlock,
  WordLevel,
  WordList,
  WordModel,
  WordParagraph,
  WordRun,
  WordShape,
  WordStyle,
} from "@/lib/files";
import { fontStack } from "./fonts";
import { gapOf, Signs } from "./lists";
import { among, type Among } from "./neighbours";
import {
  isKept,
  isLocked,
  lengthOf,
  piecesOf,
  PLAIN,
  readRuns,
  saidOf,
} from "./paragraphs";
import {
  drawParagraph,
  emptyLine,
  fontOf,
  indent,
  inksOf,
  isBox,
  letters,
  lifted,
  sign,
  signed,
  sizeOf,
  under,
  type Block,
  type Kit,
} from "./word";

/** What the paragraphs of a Word document look like while it's typed into. The file is written
 * without being drawn again, so the page has to show what the file will say: a paragraph is drawn
 * from how it was when the document was opened (`data-id`, or `data-like` for one that was split
 * off) and what has been said of it since (`data-look`), and those around it settle what's
 * between them: the room, the box they're in, the numbers of a list. */

type Said = Block & Pick<WordParagraph, "end">;
/** What a list has in front of its items. */
export type Kind = "bullet" | "number";
/** One item's list, and the style it has. */
type Sample = { list: string; style?: string };

/** A line across the page: the lower edge of a paragraph without words. */
const RULE = { w: 0.75, color: "#A6A6A6", space: 1 };
const ASIDE = ".word-anchor, .word-thing";
/** What's said of a paragraph by its look, and not by how it's laid. */
const LOOKS = [
  ...["heading", "keep", "tabs", "box", "whole", "marker", "side", "frame"],
  "over",
];
/** What a box around a paragraph takes, which depends on those beside it. */
const EDGES = [
  ...["margin-top", "padding-top", "padding-bottom", "--start", "--end"],
  ...["border-top", "border-right", "border-bottom", "border-left"],
  ...["--in-left", "--in-right"],
];
/** How a paragraph is laid, which a style can't be given without losing it. */
const LAID = ["before", "after", "line", "leading", "exact", "fill"] as const;
const WHITE = "#FFFFFF";

/** The paragraphs and tables of a text, in their order, each once however many pieces it's in. */
export const blocksIn = (text: ParentNode) =>
  [...text.querySelectorAll<HTMLElement>("p, .word-table")].filter(
    (one) => one.dataset.rest === undefined && !one.closest(ASIDE),
  );

/** The cell something stands in, if it's in a table. */
export const cellAround = (one: Element) =>
  one.parentElement!.closest<HTMLElement>(".word-cell");

/** A paragraph and what it goes on in, in the columns of the next pages. */
export function wholeOf(p: HTMLElement): HTMLElement[] {
  if (!p.dataset.rest && !p.dataset.parted) return [p];
  const all = [
    ...p
      .closest(".word-page")!
      .querySelectorAll<HTMLElement>("p[data-rest], p[data-parted]"),
  ];
  const from = all.indexOf(p);
  const goes = (at: number) =>
    !!all[at]?.dataset.parted &&
    all[at]!.dataset.parted === all[at + 1]?.dataset.rest;
  let [first, last] = [from, from];
  while (goes(first - 1)) first--;
  while (goes(last)) last++;
  return all.slice(first, last + 1);
}

/** Which letter of the opened document some look like, and what's been set of them since. */
type Named = Pick<WordRun, "as" | "set">;
const nameOf = ({ dataset }: HTMLElement): Named => ({
  as: dataset.run,
  ...(dataset.set && { set: JSON.parse(dataset.set) }),
});

const INKS = ["size", "font", "color", "hl"] as const;
const PLAINS: Plain[] = ["b", "i", "u", "s", "size", "font", "color"];

/** Letters with something set of them, in place of what they said of it. */
export function dyed(run: WordRun, change: Inked): WordRun {
  const now: WordRun = { ...run };
  const set: Inked = {};
  // Always in the same order: what's the same is told alike.
  for (const key of INKS) {
    const value = change[key] === undefined ? run.set?.[key] : change[key];
    if (value === undefined) continue;
    Object.assign(set, { [key]: value });
    if (value === null) delete now[key];
    else Object.assign(now, { [key]: value });
  }
  return { ...now, set };
}

const OWN = ["b", "i", "u", "s", "va", "hl", "raised"] as const;
/** What a paragraph's look says for its letters. */
const SAID = [
  ...["b", "i", "u", "s", "va", "hl", "raised"],
  ...["color", "size", "font", "caps", "spacing", "wide"],
] as (keyof Look)[];

/** A run without what it only has from its paragraph. */
function unsaid(run: WordRun, look: Look): WordRun {
  const now = { ...run };
  for (const key of OWN) if (now[key] === look[key]) delete now[key];
  return now;
}

/** What letters look like that say they're none of it. */
const NONE = {
  ...{ color: "#000000", caps: "", spacing: 0, wide: 0 },
  ...{ raised: 0, va: "", hl: "", u: false, s: false },
} as const;

/** A run with all that it says itself, also where its paragraph looks so too, or where it isn't as
 * that is: in one with another style it goes on looking like that. */
function filled(run: WordRun, look: Look): WordRun {
  if (run.held)
    return { ...run, held: run.held.map((one) => filled(one, look)) };
  const { own, ...rest } = run;
  if (!own) return run;
  const always = lifted({ raised: 1, va: "sup", hl: "-", u: true, s: true });
  const said = own.map((key) => [
    key,
    // What a paragraph can't say for its letters they'd have said if they had it.
    (key in always ? undefined : look[key]) ?? NONE[key as keyof typeof NONE],
  ]);
  return { ...rest, ...Object.fromEntries(said) };
}

/** What most of these letters say of their look. With another style that goes, as in Word: only
 * a few of them stand out from the rest. */
function common(words: WordRun[]): Plain[] {
  const own = words.filter((run) => !run.rid && !run.anchor && !run.kept);
  const long = (some: WordRun[]) =>
    some.reduce((sum, { text = "" }) => sum + lengthOf(text), 0);
  return PLAINS.filter(
    (key) => long(own.filter((run) => run[key] !== undefined)) * 2 > long(own),
  );
}

/** Words that say nothing of some of their look any more. Links stay as they are. */
function plainer(words: WordRun[], keys: Plain[]): WordRun[] {
  const inks = INKS.filter((key) => (keys as string[]).includes(key));
  const plain = Object.fromEntries(inks.map((key) => [key, null]));
  return words.map((run) => {
    if (run.rid || run.anchor || run.kept) return run;
    const now = { ...run };
    for (const key of keys) delete now[key];
    return inks.length ? dyed(now, plain) : now;
  });
}

/** Whether a browser gave letters a look of its own, in a box within one that says another. Beside
 * a tab they'd have to stay on one line. */
function isForeign(around: HTMLElement, named: Element) {
  for (let at = around; at !== named; at = at.parentElement!) {
    const { color, fontSize, fontFamily, whiteSpace } = at.style;
    if (color || fontSize || fontFamily || whiteSpace) return true;
  }
  return false;
}

export class Looks {
  /** Its lists and what they look like, with those that were begun here. */
  readonly lists: Record<string, WordList>;
  readonly levels: (WordLevel | null)[][];
  private blocks = new Map<string, WordParagraph>();
  /** What the styles of its tables say of the words in their cells, and which of those each
   * paragraph had around it when the document was opened. */
  private unders: Partial<WordShape>[];
  private within = new Map<string, string>();
  private styles: Map<string | undefined, WordStyle>;
  /** The first item of each kind there was: a new one looks like it. */
  private samples: Partial<Record<Kind, Sample>> = {};
  private begun = 0;
  private made = new Map<string, Said>();
  /** The patterns whose numbers are counted here as they are in the file. */
  private counted = new Set<string>();
  /** The paragraphs and tables as they followed each other when they were settled last, and
   * whether one has been drawn since, as if it stood by itself. */
  private last: { one: HTMLElement; look: string }[] = [];
  private drawn = false;

  constructor(
    readonly model: WordModel,
    readonly kit: Kit,
  ) {
    this.lists = { ...model.lists };
    this.levels = [...(model.levels ?? [])];
    const [usual, ...others] = model.styles ?? [];
    this.styles = new Map([
      ...(usual
        ? ([
            [undefined, usual],
            [usual.id, usual],
          ] as const)
        : []),
      ...others.map((one) => [one.id, one] as const),
    ]);
    this.unders = [...(model.unders ?? [])];
    const signs = new Signs(this);
    const wrong = new Set<string>();
    const visit = (blocks: WordBlock[], under = "") => {
      for (const block of blocks)
        if (block.type === "p") {
          const runs = block.runs.map((run) => filled(run, block.look));
          this.blocks.set(block.id, { ...block, runs });
          this.within.set(block.id, under);
          for (const run of runs)
            if (run.kept) {
              const held = run.held!.map((one) => unsaid(one, block.look));
              kit.kept.set(run.kept, { ...run, held });
            }
          const { list, level, marker, style } = block;
          const of = list && this.lists[list]?.of;
          if (!list || of === undefined) continue;
          const kind = this.kindOf(block);
          if (kind && !block.heading) this.samples[kind] ??= { list, style };
          this.counted.add(of);
          // Some count with others that aren't here: in a header, or in a text box.
          if (signs.next(list, level) !== marker) wrong.add(of);
        } else
          for (const row of block.rows)
            for (const cell of row.cells)
              if (!cell.merged) visit(cell.blocks, String(cell.under ?? ""));
    };
    visit(model.blocks);
    for (const of of wrong) this.counted.delete(of);
  }

  /* What a paragraph looks like. */

  /** As it now stands. */
  of(p: HTMLElement): Said {
    const { id, like, look = "" } = p.dataset;
    const base = this.blocks.get(id ?? like ?? "");
    const cell = cellAround(p)?.dataset.under ?? "";
    const stays = !base || this.within.get(base.id) === cell;
    if (base && !look && stays) return base;
    const key = [base?.id, look, cell].join("|");
    const known = this.made.get(key);
    if (known) return known;
    const own = stays ? base : this.moved(base, cell);
    const made = this.compose(own, look ? JSON.parse(look) : {}, cell);
    this.made.set(key, made);
    return made;
  }

  /** A paragraph of the document in another part of a table, or another table: what it had from
   * where it was, it has from where it is. */
  private moved(base: WordParagraph, cell: string): WordParagraph {
    const was = this.plain(base.style, this.within.get(base.id));
    const is = this.plain(base.style, cell);
    const taken = <T extends object>(
      own: T,
      old: Partial<T>,
      now: Partial<T>,
    ) => {
      const out = { ...own };
      for (const key of [
        ...Object.keys(old),
        ...Object.keys(now),
      ] as (keyof T)[]) {
        if (JSON.stringify(own[key]) !== JSON.stringify(old[key])) continue;
        if (now[key] === undefined) delete out[key];
        else out[key] = now[key]!;
      }
      return out;
    };
    const { look, ...shape } = base;
    const { look: before, ...old } = was;
    const { look: after, ...now } = is;
    return { ...taken(shape, old, now), look: taken(look, before, after) };
  }

  /** What more there is to know of the words in cells, and by what numbers. */
  learn(unders: Partial<WordShape>[]): number[] {
    return unders.map((one) => {
      const said = JSON.stringify(one);
      const at = this.unders.findIndex((held) => JSON.stringify(held) === said);
      return at < 0 ? this.unders.push(one) - 1 : at;
    });
  }

  style(id?: string) {
    return this.styles.get(id) ?? this.styles.get(undefined);
  }

  /** The style of what's written after a paragraph, if that's another than its own. */
  next(p: HTMLElement): string | undefined {
    const next = this.style(this.of(p).style)?.next;
    return next === undefined || this.styles.has(next)
      ? next
      : this.style()?.id;
  }

  /** How a paragraph looks that only says its style, in a cell of a table or outside of any. */
  private plain(id: string | undefined, cell = ""): Block {
    const style = this.style(id);
    const own = style?.look ?? BARE;
    const table = cell && this.unders[Number(cell)];
    if (!table) return own;
    const said = new Set(style?.says);
    const { look, ...rest } = table;
    const others = Object.entries(rest).filter(([key]) => !said.has(key));
    const letters = { ...own.look, ...look };
    for (const key of Object.keys(look ?? {}) as (keyof Look)[])
      if (said.has(`.${key}`)) {
        delete letters[key];
        if (own.look[key] !== undefined)
          Object.assign(letters, { [key]: own.look[key] });
      }
    return { ...own, ...Object.fromEntries(others), look: letters };
  }

  private compose(
    base: WordParagraph | undefined,
    said: Dress,
    cell: string,
  ): Said {
    let now: Said;
    if (base && said.style === undefined) now = { ...base };
    else {
      now = { ...this.plain(said.style, cell) };
      if (now.list) now.sign = this.signOf(now);
      if (base) {
        // Of what it said itself, only its side stays.
        const was = this.plain(base.style, cell);
        if (base.align !== was.align) now.align = base.align;
        if (base.rtl) now.rtl = true;
        if (base.frame) now.frame = base.frame;
        // On a dark ground letters without a colour are white.
        if (base.look.color === WHITE && !was.look.color && !now.look.color)
          now.look = { ...now.look, color: WHITE };
      }
    }
    if (said.list !== undefined) this.enlist(now, said.list, cell);
    if (said.left !== undefined) now.left = said.left;
    if (said.first !== undefined) now.first = said.first;
    if (said.align !== undefined) now.align = said.align;
    if (said.line !== undefined) {
      now.line = said.line;
      delete now.leading;
      delete now.exact;
    }
    if (said.rule) now.lines = { bottom: RULE };
    else if (said.rule !== undefined) delete now.lines;
    return now;
  }

  /** Has a look be that of a paragraph in a list, or in none. */
  private enlist(now: Said, asked: [string, number] | null, cell: string) {
    const own = this.plain(now.style, cell);
    const before = this.levelOf(now)?.tabs?.map(([at]) => at) ?? [];
    const tabs = now.tabs?.filter(([at]) => !before.includes(at)) ?? [];
    now.left = own.left;
    now.first = own.first;
    now.level = 0;
    now.marker = "";
    delete now.list;
    delete now.sign;
    if (asked) {
      [now.list, now.level] = asked;
      const level = this.levelOf(now);
      now.left = level?.left ?? now.left;
      now.first = level?.first ?? now.first;
      tabs.push(...(level?.tabs ?? []));
      tabs.sort(([one], [other]) => one - other);
      now.sign = this.signOf(now);
    }
    if (tabs.length) now.tabs = tabs;
    else delete now.tabs;
  }

  levelOf({ list, level }: Pick<Block, "list" | "level">): WordLevel | null {
    const held = list && this.lists[list];
    return (held && this.levels[held.is]?.[level]) || null;
  }

  /** What a paragraph has in front of it, if it's in a list. */
  kindOf({ list, level }: Pick<Block, "list" | "level">): Kind | "" {
    if (!list) return "";
    const kind = this.levelOf({ list, level })?.kind;
    return kind === undefined || kind === "bullet" ? "bullet" : "number";
  }

  /** A list to begin one with: like the first there was of the kind, or as Word has them. One
   * with numbers begins to count. */
  begin(kind: Kind): Sample {
    const like = this.samples[kind];
    if (like && kind === "bullet") return like;
    const name = `+${like?.list ?? kind}.${++this.begun}`;
    let is = like ? this.lists[like.list]!.is : this.model.fresh?.[kind];
    if (is === undefined) return { list: "" };
    const [first, ...deeper] = this.levels[is]!;
    if (first && first.start !== 1)
      is = this.levels.push([{ ...first, start: 1 }, ...deeper]) - 1;
    this.lists[name] = { of: name, is };
    this.counted.add(name);
    const listed = [...this.styles.values()].find((style) => style.listed);
    return { list: name, style: like ? like.style : listed?.id };
  }

  /** How the sign of a list looks in front of a paragraph: as its end does, and as the list
   * says. */
  private signOf(shape: Said): Said["sign"] {
    const level = this.levelOf(shape);
    const { u: _, ...own } = { ...shape.look, ...shape.end, ...level?.look };
    const found: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(own)) {
      const base = shape.look[key as keyof Look];
      if (value !== base && (value || base)) found[key] = value;
    }
    if (level?.then === "space") found.gap = 0;
    if (level?.side) found.side = level.side;
    return found;
  }

  /* Words. */

  /** A run of the opened document, by one of its letters. */
  private named(name = ""): WordRun | undefined {
    const [id, place] = name.split(":");
    let left = Number(place);
    for (const run of this.blocks.get(id!)?.runs ?? []) {
      left -= lengthOf(run.text ?? "");
      if (left < 0) return run;
    }
  }

  /** The same without what it only had from its paragraph. */
  private own(name = ""): WordRun {
    const run = this.named(name);
    const from = this.blocks.get(name.split(":")[0]!);
    return run && from ? unsaid(run, from.look) : {};
  }

  /** How letters look that say so, in a paragraph. */
  private inked(p: HTMLElement, { as, set }: Named): WordRun {
    const run =
      as === PLAIN ? {} : { ...this.apart(p), ...(this.named(as) ?? {}) };
    return set ? dyed(run, set) : run;
  }

  /** What letters that were somewhere else say in a paragraph that had no words: it looks as its
   * end does, and that's nothing it says for them. */
  private apart(p: HTMLElement): Look {
    const { id, like } = p.dataset;
    const { runs } = this.blocks.get(id ?? like ?? "") ?? {};
    if (!runs || runs.some((run) => run.text && !run.kept)) return {};
    const { look, style } = this.of(p);
    const usual = this.plain(style, cellAround(p)?.dataset.under).look;
    const ground = look.color === WHITE && !usual.color;
    const other = SAID.filter(
      (key) => look[key] !== usual[key] && !(key === "color" && ground),
    );
    const none = { b: false, i: false, ...NONE } as Look;
    return Object.fromEntries(
      other
        .map((key) => [key, usual[key] ?? none[key]] as const)
        .filter(([, value]) => value !== undefined),
    );
  }

  /** Letters as they look in a link that's made of them: as this document's links do, whatever
   * they say of their colour and of a line under them. */
  linked(run: WordRun): WordRun {
    const link: Look = this.model.fresh?.link ?? {};
    const { under: _, under_color: __, ...own } = run;
    const { color = own.color, under, under_color } = link;
    const lines = { color, under, under_color };
    const said = Object.entries(lines).filter(([, value]) => value);
    return { ...link, ...own, u: !!link.u, ...Object.fromEntries(said) };
  }

  /** The words of a paragraph with all of their look, as the document would have them: what's as
   * bold as its paragraph says nothing of that. */
  words(p: HTMLElement): WordRun[] {
    const [first, ...rest] = wholeOf(p);
    const { look } = this.of(first!);
    const apart = this.apart(first!);
    return readRuns(first!, rest).map(({ b, i, ...run }) => {
      const said = run.as === PLAIN ? {} : { ...apart, ...this.own(run.as) };
      const to = run.rid?.startsWith("+") && { link: run.rid.slice(1) };
      const from: WordRun = run.kept
        ? { ...this.kit.kept.get(run.kept), ...to }
        : {
            ...lifted(look),
            // One that's made on the page, of what wasn't in a link.
            ...(to && !said.rid && !said.anchor ? this.linked(said) : said),
            ...to,
          };
      const { text: _, ...own } = from;
      for (const key of ["b", "i", "u", "s"] as const) delete own[key];
      if (!run.u) {
        delete own.under;
        delete own.under_color;
      }
      if (!run.rid && !run.anchor)
        for (const key of ["link", "rid", "anchor"] as const) delete own[key];
      if (run.kept) return { ...own, ...run };
      const all: WordRun = {
        ...own,
        ...run,
        ...(!!b !== !!look.b && { b: !!b }),
        ...(!!i !== !!look.i && { i: !!i }),
      };
      return run.set ? dyed(all, {}) : all;
    });
  }

  /** Draws a paragraph anew, as it looks now and with these words. What hangs from it stays. */
  draw(p: HTMLElement, runs: WordRun[]) {
    this.drawn = true;
    for (const piece of wholeOf(p).slice(1)) piece.remove();
    delete p.dataset.parted;
    const shape = this.of(p);
    const own = {
      ...{ above: shape.before, before: shape.before, after: shape.after },
      ...{ lines: shape.lines ?? {}, joined: false },
    };
    const { type, id, locked } = { type: "p", id: "", locked: false } as const;
    // A line without words yet, that will look like others: a letter has its place there.
    const line = runs.some((run) => run.text) ? undefined : runs[0];
    // It's as high as they'll be; and one without any that says nothing of that, as its end is.
    const usual = runs.length ? shape.look : { ...shape.look, ...shape.end };
    const { size = usual.size, font = usual.font } = line ?? {};
    const look = { ...usual, size, font };
    // What's kept looks as its paragraph does now, but for what it says itself.
    const plain = lifted(look);
    const apart = this.apart(p);
    const all = runs.map((run) =>
      run.held
        ? { ...run, held: run.held.map((one) => ({ ...plain, ...one })) }
        : run.as === PLAIN
          ? run
          : { ...apart, ...run },
    );
    const block = { ...shape, type, id, locked, look, runs: line ? [] : all };
    const fresh = drawParagraph({ ...block, things: undefined }, own, this.kit);
    if (line)
      fresh.replaceChildren(emptyLine(line, inksOf(block, this.kit), this.kit));
    for (const name of LOOKS) note(p, name, fresh.dataset[name]);
    if (shape.rtl) p.dir = "rtl";
    else p.removeAttribute("dir");
    // How far in its section's margins are isn't its own.
    const kept = ["--in", "--out", "margin-bottom"].map(
      (name) => [name, p.style.getPropertyValue(name)] as const,
    );
    p.style.cssText = fresh.style.cssText;
    for (const [name, value] of kept)
      if (value) p.style.setProperty(name, value);
    const hung = [...p.querySelectorAll(".word-anchor")];
    p.replaceChildren(...hung, ...fresh.childNodes);
  }

  /** Says something more of a paragraph's look, and draws it so. */
  say(p: HTMLElement, more: Dress, words?: WordRun[]) {
    const { align, left, first, ...old } = saidOf(p) ?? {};
    // Another style leaves nothing of the rest but its side, and a list has indents of its own.
    const now: Dress =
      more.style !== undefined
        ? { align, ...more }
        : more.list !== undefined
          ? { ...old, align, ...more }
          : { ...old, align, left, first, ...more };
    const again = this.redraw(p, words);
    p.dataset.look = JSON.stringify(now);
    again();
  }

  /** Has some paragraphs look as they do once something around them is another. */
  turn(all: HTMLElement[], change: () => void) {
    const again = all.map((p) => this.redraw(p));
    change();
    for (const one of again) one();
  }

  /** How to draw a paragraph once it looks another way: letters that look as it does go on doing
   * that. */
  private redraw(p: HTMLElement, words?: WordRun[]) {
    if (isLocked(p)) return () => this.draw(p, this.said(p));
    const own = words ?? this.words(p);
    const was = lifted(this.of(p).look);
    return () => {
      const is = lifted(this.of(p).look);
      this.draw(
        p,
        own.map((run) =>
          run.kept
            ? run
            : { ...is, ...unsaid(run, was), ...(run.as === PLAIN && is) },
        ),
      );
    };
  }

  /** Its words. One that can't be typed in has those it was opened with. */
  private said(p: HTMLElement) {
    if (!isLocked(p)) return this.words(p);
    const { runs } = this.blocks.get(p.dataset.id!)!;
    return plainer(runs, saidOf(p)?.plain ?? []);
  }

  /** The style a paragraph has, by its name in the document. */
  styleOf(p: HTMLElement) {
    return this.style(this.of(p).style)?.id;
  }

  /** The style of a heading: how far down in the contents, from one. */
  heading(level: number) {
    const name = `heading ${level}`;
    const all = [...this.styles.values()];
    return all.find((style) => style.name.toLowerCase() === name)?.id;
  }

  /** Gives it another style. */
  restyle(p: HTMLElement, style: string) {
    if (this.styleOf(p) === style) return;
    const words = this.said(p);
    const keys = common(words);
    if (!isLocked(p)) return this.say(p, { style }, plainer(words, keys));
    // Its words aren't written anew: what goes of their look is said with the style.
    const plain = [...new Set([...(saidOf(p)?.plain ?? []), ...keys])];
    this.say(p, { style, ...(plain.length && { plain }) });
  }

  /** Puts it in a list. If there's nothing to it but its words, it has the style of what's in
   * lists, too, as in Word. */
  list(p: HTMLElement, { list, style }: Sample) {
    const now = this.of(p);
    const level = now.list ? now.level : 0;
    const usual = this.style();
    const cell = cellAround(p)?.dataset.under;
    const bare =
      now.style === undefined &&
      LAID.every((key) => now[key] === this.plain(usual?.id, cell)[key]);
    const listed = bare && style !== undefined && style !== usual?.id;
    this.say(p, { ...(listed && { style }), list: [list, level] });
  }

  /** How far in the style of a paragraph has it. */
  indents(p: HTMLElement) {
    const { style } = this.of(p);
    const { left, first } = this.plain(style, cellAround(p)?.dataset.under);
    return { left, first };
  }

  /** What's said of a paragraph that ends a list: it's text again, or what it was besides. */
  unlisted(p: HTMLElement): Dress {
    const style = this.style(this.of(p).style);
    const usual = this.style();
    const line = saidOf(p)?.line;
    if (usual && (style?.look.list || /^list\b/i.test(style?.name ?? "")))
      return { style: usual.id, ...(line && { line }) };
    return { list: null, ...this.indents(p) };
  }

  /** A new paragraph before or after another: like one there was, or with a look that's said. */
  make(
    beside: HTMLElement,
    where: "before" | "after",
    runs: WordRun[],
    { like, look }: { like?: string; look?: Dress },
  ): HTMLElement {
    const p = document.createElement("p");
    if (like) p.dataset.like = like;
    if (look) p.dataset.look = JSON.stringify(look);
    const { section } = beside.dataset;
    if (section) p.dataset.section = section;
    beside[where](p);
    this.draw(p, runs);
    return p;
  }

  /** How letters look where something was typed last, in each paragraph. */
  readonly near = new WeakMap<HTMLElement, WordRun>();
  /** A look that was set with nothing selected: what's typed there next will have it. */
  typing?: { p: HTMLElement; at: number; run: WordRun };

  /** Letters in a paragraph that don't say what they look like, or say it of others: a browser has
   * put them in a box of its own once those they took the place of were gone, or beside a link. */
  strays(p: HTMLElement): Node[] {
    const { look } = this.of(p);
    const [, drawn] = /\* ([\d.]+)pt/.exec(p.style.fontSize) ?? [];
    // Its lines may be drawn like its words, and not as it says itself; and some of what it says is
    // only seen of letters that are drawn so.
    const plain =
      Number(drawn) === (look.size ?? 11) &&
      p.style.fontFamily === familyOf(look.font) &&
      !Object.keys(lifted(look)).length;
    return wholeOf(p)
      .flatMap((piece) => [...piecesOf(piece)])
      .filter(({ node, text }) => {
        const around = node.parentElement!;
        if (text === "\n" || isKept(node)) return false;
        const named = around.closest<HTMLElement>("[data-run]");
        if (!named) return around.tagName !== "P" || !plain;
        return (
          isForeign(around, named) ||
          this.isTorn(p, named) ||
          this.isWide(p, named, text, around)
        );
      })
      .map(({ node }) => node);
  }

  /** Whether some letters are to be wider or narrower than they are, and were typed where they're
   * not drawn so: each word by itself is, and what's between them isn't. */
  private isWide(
    p: HTMLElement,
    named: HTMLElement,
    text: string,
    around: Element,
  ) {
    const word = around.closest(".word-wide");
    if (word) return /\s/.test(word.textContent!);
    return !!text.trim() && !!this.inked(p, nameOf(named)).wide;
  }

  /** Whether some of a box's look has been taken off it: what was typed over a selection can be put
   * at the start of what's after that, and a browser parts that then. */
  private isTorn(p: HTMLElement, box: HTMLElement) {
    const { color, size, font } = this.inked(p, nameOf(box));
    const { style } = box;
    return (
      (!!color && !style.color) ||
      (!!size && !style.fontSize) ||
      (!!font && !style.fontFamily)
    );
  }

  /** Has such letters look like those they took the place of, or like some beside them. */
  adopt(p: HTMLElement, strays: Node[]) {
    const { look } = this.of(p);
    const own = look.size ?? 11;
    const [, drawn] = /\* ([\d.]+)pt/.exec(p.style.fontSize) ?? [];
    const whole = getComputedStyle(p);
    const beside = [...p.querySelectorAll<HTMLElement>("[data-run]")]
      .filter((one) => !one.closest("a"))
      .map(nameOf);
    const near = this.near.get(p);
    const names = [...(near ? [near] : []), ...beside, { as: PLAIN }];
    for (const node of strays) {
      const around = node.parentElement!;
      const css = getComputedStyle(around);
      const size =
        (parseFloat(css.fontSize) / parseFloat(whole.fontSize)) * Number(drawn);
      const like = names.find((name) => {
        const run = this.inked(p, name);
        return (
          Math.abs((run.size ?? own) - size) < 0.2 &&
          rgb(run.color ?? look.color ?? whole.color) === css.color
        );
      });
      const box = document.createElement("span");
      const { as = PLAIN, set } = like ?? names[0]!;
      box.dataset.run = as;
      if (set) box.dataset.set = JSON.stringify(set);
      (node as ChildNode).replaceWith(box);
      box.append(node);
    }
  }

  /** Whether the lines of a paragraph are as the letters that are in it ask for: larger or smaller
   * ones may have come or gone, or others. */
  fits(p: HTMLElement) {
    const { size = 11, font } = this.of(p).look;
    const written = [...p.querySelectorAll<HTMLElement>("[data-run]")]
      .filter((one) => one.textContent!.trim())
      .map((one) => this.inked(p, nameOf(one)));
    const kept = [...p.querySelectorAll<HTMLElement>("[data-kept]")]
      .flatMap((one) => this.kit.kept.get(one.dataset.kept!)?.held ?? [])
      .filter((run) => run.text?.trim());
    const runs = [...written, ...kept].map((run) => ({ size, font, ...run }));
    const probe = document.createElement("p");
    probe.style.fontSize = letters(
      sizeOf(
        runs.map((run) => run.size),
        size,
      ),
    );
    const own = fontOf(
      runs.map((run) => run.font),
      font,
    );
    return (
      probe.style.fontSize === p.style.fontSize &&
      familyOf(own) === p.style.fontFamily
    );
  }

  /** What floats stays with its paragraph: a browser takes it out with the letters beside it. */
  hang(texts: HTMLElement[]) {
    for (const mark of this.kit.things.keys()) {
      const { of } = (mark as HTMLElement).dataset;
      if (!of || mark.isConnected) continue;
      const own = `p[data-id="${CSS.escape(of)}"]`;
      for (const text of texts) text.querySelector(own)?.prepend(mark);
    }
  }

  /* What's between them. */

  /** Once paragraphs have come, gone or changed: has each stand as it should beside those that
   * are there now, and counts the lists. When something was taken back they may be the same ones,
   * and still not stand so: that's `again`. Says whether anything was looked at. */
  settle(texts: HTMLElement[], again = false) {
    const all = texts.flatMap(blocksIn);
    const same =
      all.length === this.last.length &&
      all.every((one, at) => {
        const last = this.last[at]!;
        return one === last.one && (one.dataset.look ?? "") === last.look;
      });
    if (same && !again && !this.drawn) return false;
    this.drawn = false;
    this.last = all.map((one) => ({ one, look: one.dataset.look ?? "" }));
    const signs = new Signs(this);
    const groups = new Map<HTMLElement | null, HTMLElement[]>();
    for (const one of all) {
      const cell = cellAround(one);
      const group = groups.get(cell);
      if (group) group.push(one);
      else groups.set(cell, [one]);
      if (one.tagName === "P") this.count(one, signs);
    }
    for (const [cell, group] of groups) {
      const shapes = group.map((one) =>
        one.tagName === "P"
          ? this.of(one)
          : ({ type: "table", apart: !!one.dataset.frame } as const),
      );
      const { adds } = this.kit;
      const settled = among(shapes, { adds, cell: !!cell });
      group.forEach((one, at) => {
        const own = settled[at]!;
        const shape = shapes[at]!;
        const last = cell && at === group.length - 1;
        if ("apart" in shape) put(one, "margin-top", room(own.above));
        else this.stand(one, shape, own);
        if (cell) put(one, "margin-bottom", last ? under(own) : "");
      });
    }
    return true;
  }

  /** The number or the sign in front of a paragraph. */
  private count(p: HTMLElement, signs: Signs) {
    const shape = this.of(p);
    const { list, level } = shape;
    if (!list) return;
    const of = this.lists[list]?.of;
    const marker = signs.next(list, level);
    const known = of === undefined || this.counted.has(of);
    const now = known ? marker : shape.marker || marker;
    const own = { ...shape.sign };
    if (now !== shape.marker && !this.levelOf(shape)?.then) {
      const size = own.size ?? shape.look.size ?? 11;
      own.gap = gapOf(now, shape, size, this.model.tab ?? 36);
    }
    const { first, look: plain } = shape;
    const block = { marker: now, sign: own, first, look: plain };
    const { marker: written, look } = signed(block);
    const as = look.every(
      ([name, value]) => p.style.getPropertyValue(name) === value,
    );
    if (now ? !as || written !== p.dataset.marker : p.dataset.marker)
      sign(p, block);
    if (!now) delete p.dataset.marker;
  }

  private stand(p: HTMLElement, shape: Block, own: Among) {
    let over = own.above === own.before ? undefined : String(own.before);
    if (!isBox(shape, own) && p.dataset.box === undefined)
      put(p, "margin-top", room(own.above));
    else {
      const probe = document.createElement("p");
      indent(probe, shape, own, p.textContent!.length);
      for (const name of EDGES)
        put(p, name, probe.style.getPropertyValue(name));
      note(p, "box", probe.dataset.box);
      note(p, "whole", probe.dataset.whole);
      over = probe.dataset.over;
    }
    note(p, "over", over);
  }
}

/** A font as a browser writes it. */
function familyOf(font?: string) {
  const { style } = document.createElement("p");
  style.fontFamily = fontStack(font);
  return style.fontFamily;
}

/** A colour as a browser tells it. */
function rgb(colour: string) {
  const parts = /^#(..)(..)(..)$/.exec(colour)?.slice(1);
  return parts
    ? `rgb(${parts.map((part) => parseInt(part, 16)).join(", ")})`
    : colour;
}

const room = (above: number) => (above ? `${+above.toFixed(2)}pt` : "");

function put(one: HTMLElement, name: string, value: string) {
  if (one.style.getPropertyValue(name) === value) return;
  if (value) one.style.setProperty(name, value);
  else one.style.removeProperty(name);
}

function note({ dataset }: HTMLElement, name: string, value?: string) {
  if (value === dataset[name]) return;
  if (value === undefined) delete dataset[name];
  else dataset[name] = value;
}

/** How a paragraph looks where nothing says so. */
const BARE: Block = {
  ...{ heading: 0, align: "", before: 0, after: 0, line: 1, left: 0 },
  ...{ first: 0, marker: "", level: 0, look: { size: 11 } },
};
