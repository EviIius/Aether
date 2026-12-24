import type {
  Dress,
  Look,
  WordBlock,
  WordLevel,
  WordModel,
  WordParagraph,
  WordRun,
  WordStyle,
} from "@/lib/files";
import { fontStack } from "./fonts";
import { gapOf, Signs } from "./lists";
import { among, type Among } from "./neighbours";
import { lengthOf, piecesOf, PLAIN, readRuns, saidOf } from "./paragraphs";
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

export class Looks {
  private blocks = new Map<string, WordParagraph>();
  private styles: Map<string | undefined, WordStyle>;
  private made = new Map<string, Said>();
  /** The patterns whose numbers are counted here as they are in the file. */
  private counted = new Set<string>();
  /** The paragraphs and tables as they followed each other when they were settled last. */
  private last: { one: HTMLElement; look: string }[] = [];

  constructor(
    readonly model: WordModel,
    readonly kit: Kit,
  ) {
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
    const signs = new Signs(model);
    const wrong = new Set<string>();
    const visit = (blocks: WordBlock[]) => {
      for (const block of blocks)
        if (block.type === "p") {
          this.blocks.set(block.id, block);
          const { list, level, marker } = block;
          const of = list && model.lists?.[list]?.of;
          if (!list || of === undefined) continue;
          this.counted.add(of);
          // Some count with others that aren't here: in a header, or in a text box.
          if (signs.next(list, level) !== marker) wrong.add(of);
        } else
          for (const row of block.rows)
            for (const cell of row.cells) if (!cell.merged) visit(cell.blocks);
    };
    visit(model.blocks);
    for (const of of wrong) this.counted.delete(of);
  }

  /* What a paragraph looks like. */

  /** As it now stands. */
  of(p: HTMLElement): Said {
    const { id, like, look = "" } = p.dataset;
    const base = this.blocks.get(id ?? like ?? "");
    if (base && !look) return base;
    const cell = cellAround(p)?.dataset.under ?? "";
    const key = [base?.id, look, cell].join("|");
    const known = this.made.get(key);
    if (known) return known;
    const made = this.compose(base, look ? JSON.parse(look) : {}, cell);
    this.made.set(key, made);
    return made;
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
    const table = cell && this.model.unders?.[Number(cell)];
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
    const held = list && this.model.lists?.[list];
    return (held && this.model.levels?.[held.is]?.[level]) || null;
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

  /** The words of a paragraph with all of their look, as the document would have them: what's as
   * bold as its paragraph says nothing of that. */
  words(p: HTMLElement): WordRun[] {
    const [first, ...rest] = wholeOf(p);
    const { look } = this.of(first!);
    return readRuns(first!, rest).map(({ b, i, ...run }) => {
      const from: WordRun =
        run.as === PLAIN ? lifted(look) : (this.named(run.as) ?? {});
      const { text: _, ...own } = from;
      for (const key of ["b", "i", "u", "s"] as const) delete own[key];
      if (!run.u) {
        delete own.under;
        delete own.under_color;
      }
      if (!run.rid && !run.anchor)
        for (const key of ["link", "rid", "anchor"] as const) delete own[key];
      return {
        ...own,
        ...run,
        ...(!!b !== !!look.b && { b: !!b }),
        ...(!!i !== !!look.i && { i: !!i }),
      };
    });
  }

  /** Draws a paragraph anew, as it looks now and with these words. What hangs from it stays. */
  draw(p: HTMLElement, runs: WordRun[]) {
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
    // It's as high as they'll be.
    const { size = shape.look.size, font = shape.look.font } = line ?? {};
    const look = { ...shape.look, size, font };
    const block = { ...shape, type, id, locked, look, runs: line ? [] : runs };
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
  say(p: HTMLElement, more: Dress) {
    const words = this.words(p);
    const { align, left, first, ...old } = saidOf(p) ?? {};
    // Another style leaves nothing of the rest but its side, and a list has indents of its own.
    const now: Dress =
      more.style !== undefined
        ? { align, ...more }
        : more.list !== undefined
          ? { ...old, align, ...more }
          : { ...old, align, left, first, ...more };
    p.dataset.look = JSON.stringify(now);
    this.draw(p, words);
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
    if (usual && (style?.look.list || /^list\b/i.test(style?.name ?? "")))
      return { style: usual.id };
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

  /** How letters look where something is just being typed, and in which paragraph. */
  near?: { p: HTMLElement; run?: WordRun };

  /** Letters in a paragraph that don't say what they look like: a browser has put them in a box
   * of its own once those they took the place of were gone, or beside a link. */
  strays(p: HTMLElement): Node[] {
    const { size = 11, font } = this.of(p).look;
    const [, drawn] = /\* ([\d.]+)pt/.exec(p.style.fontSize) ?? [];
    // Its lines may be drawn like its words, and not as it says itself.
    const plain =
      Number(drawn) === size && p.style.fontFamily === familyOf(font);
    return wholeOf(p)
      .flatMap((piece) => [...piecesOf(piece)])
      .filter(({ node, text }) => {
        const around = node.parentElement!;
        if (text === "\n" || around.closest("[data-run]")) return false;
        return around.tagName !== "P" || !plain;
      })
      .map(({ node }) => node);
  }

  /** Has such letters look like those they took the place of, or like some beside them. */
  adopt(p: HTMLElement, strays: Node[]) {
    const { look } = this.of(p);
    const own = look.size ?? 11;
    const [, drawn] = /\* ([\d.]+)pt/.exec(p.style.fontSize) ?? [];
    const whole = getComputedStyle(p);
    const beside = [...p.querySelectorAll<HTMLElement>("[data-run]")]
      .filter((one) => !one.closest("a"))
      .map((one) => one.dataset.run);
    const near = this.near?.p === p ? this.near.run?.as : undefined;
    const names = [near, ...beside, PLAIN].filter((name) => !!name);
    for (const node of strays) {
      const around = node.parentElement!;
      const css = getComputedStyle(around);
      const size =
        (parseFloat(css.fontSize) / parseFloat(whole.fontSize)) * Number(drawn);
      const like = names.find((name) => {
        const run = name === PLAIN ? {} : this.named(name);
        return (
          run &&
          Math.abs((run.size ?? own) - size) < 0.2 &&
          rgb(run.color ?? look.color ?? whole.color) === css.color
        );
      });
      const box = document.createElement("span");
      box.dataset.run = like ?? names[0];
      (node as ChildNode).replaceWith(box);
      box.append(node);
    }
  }

  /** Whether the lines of a paragraph are as the letters that are in it ask for: larger or smaller
   * ones may have come or gone, or others. */
  fits(p: HTMLElement) {
    const { size = 11, font } = this.of(p).look;
    const runs = [...p.querySelectorAll<HTMLElement>("[data-run]")]
      .filter((one) => one.textContent!.trim())
      .map((one) => ({ size, font, ...this.named(one.dataset.run) }));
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
    if (same && !again) return false;
    this.last = all.map((one) => ({ one, look: one.dataset.look ?? "" }));
    const signs = new Signs(this.model);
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
    const of = this.model.lists?.[list]?.of;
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
