import type { WordParagraph, WordThing } from "@/lib/files";
import {
  around,
  besideWords,
  fence,
  gapsIn,
  fixed,
  place,
  type Block,
  type On,
} from "./beside";
import { carve, clear, SHORT, stands, wordsTo, type Gap } from "./cut";
import {
  divide,
  LATE,
  NOTES,
  type Atom,
  type Hole,
  type Place,
  type Sheet,
} from "./divide";
import { furnish } from "./furnish";
import {
  joined,
  lineAt,
  linesOf,
  parted,
  selected,
  spot,
  topmost,
  type Lines,
} from "./lines";
import type { Pages } from "./pages";
import { Runs } from "./runs";
import { PT, settleTabs } from "./tabs";
import { drawn } from "./word";

/** Between two sheets. */
export const GAP = 16;
/** How often a text is laid until its pages stay as they are. */
const ROUNDS = 12;
/** How often what begins a page is put where it should be after that. */
const PASSES = 16;

/** What takes room on a line without being text. */
const DRAWN = "img, .word-thing, .word-math, .word-rule";

const create = (tag: string, name = "") => {
  const element = document.createElement(tag);
  if (name) element.className = name;
  return element;
};
const px = (value: number) => `${+value.toFixed(2)}px`;
const near = (a: number, b: number) => Math.abs(a - b) < 0.75;
const imagesIn = (box: Element) => [
  ...box.querySelectorAll<HTMLElement>("img"),
];
/** What's in something, to know whether that has changed. */
const heldIn = (box: Element) =>
  [
    box.querySelectorAll("p").length,
    ...imagesIn(box).map((one) => one.style.width),
    box.textContent,
  ].join(" ");
/** How high the pictures in something are, which make it higher without a letter more. */
const drawnIn = (box: Element) =>
  imagesIn(box).reduce((sum, one) => sum + one.offsetHeight, 0);
/** Whether there are several rows in one piece of a table. */
const several = (rows: Element) => rows.children.length > 1;

/** One page as it's laid: which section it's of, its number, and where its text goes. */
export type Leaf = {
  section: number;
  number: number;
  kind: "default" | "first" | "even";
  /** How far down the sheet is, how high it is, and how far its text is from both ends. */
  at: number;
  height: number;
  top: number;
  bottom: number;
  spare: number;
  notes: number[];
};

/** A row that begins a page: how far down it goes, and how far down the page before ended. */
type Push = { element: HTMLElement; to: number; from: number };

type Plan = {
  blocks: Block[];
  pushes: Push[];
  /** Where each piece of the text begins, and what follows all of it. */
  tops: number[];
  end?: number;
};

/** What hangs from a paragraph: a drawing, or paragraphs and tables put in a box of their own. */
type Hung = {
  mark: HTMLElement;
  thing: WordThing;
  boxes: HTMLElement[];
  /** A large first letter, this many lines high. */
  drop?: number;
};

type Measured = {
  atom: Atom;
  element: HTMLElement;
  /** What goes down when a page begins with it: a table, for its first row. */
  pushed: HTMLElement;
  /** What stands in the text before it and belongs to it: things in boxes of their own. */
  first?: HTMLElement;
  notes: { line: number; index: number }[];
  hung: Hung[];
  /** The rows of its table that are repeated. */
  heads?: HTMLElement[];
  /** Text in columns: how high they're made, when not as high as their words want. */
  tall?: number;
};

/** A piece of a row on one page, and what's between it and the rest on the next. */
type Cut = { index: number; piece: number; after: number };

/** The pages of one size, one after the other. The words are one text from the first to the last,
 * in pieces (runs.ts) with floats that keep them off what's between two pages. */
export class Flow {
  readonly element = create("div", "word-flow");
  readonly text = create("div", "word-page");
  /** What follows the text and isn't part of it. */
  readonly after = create("div", "word-after");
  leaves: Leaf[] = [];
  tall = 0;
  left = Infinity;
  right = Infinity;
  private runs = new Runs(this.text);
  private sheets = create("div", "word-sheets");
  private under = create("div", "word-layer");
  private heads = create("div", "word-layer");
  private over = create("div", "word-layer");
  private indexes: number[] = [];
  /** The stretches that no words are in, as they are now. */
  private bare: { top: number; end: number }[] = [];
  private pushes: Push[] = [];
  private signs: string[] = [];
  private boxes = new Map<Element, HTMLElement>();
  private cuts = new Map<HTMLElement, Cut[]>();
  private clipped = new Set<HTMLElement>();
  /** The page each thing was on from round to round, and the paragraphs that go to the next page
   * because of what hangs from them. */
  private homes = new Map<Element, number[]>();
  /** How high rows are in one piece, with so many letters and such pictures in them. */
  private usual = new WeakMap<
    Element,
    { height: number; letters: number; drawn: number }
  >();
  /** The rows that stay in one piece because of what was in them. */
  private stiff = new WeakMap<Element, string>();
  /** What columns held each time they were asked for room. */
  private asked = new WeakMap<Element, Map<string, number>>();
  /** What was in them, and in rows that go on on another page, when they were laid last. */
  private held = new WeakMap<Element, string>();
  /** The rows that have been put together again this time, to be parted anew. */
  private anew = new Set<Element>();
  private moved = new Set<Element>();
  private origin = 0;
  /** How far the first page's text is from the top of its sheet. */
  private lead = 0;

  constructor(
    private pages: Pages,
    readonly width: number,
    readonly height: number,
  ) {
    this.over.dataset.over = "";
    const aside = [this.sheets, this.under, this.heads, this.over];
    for (const layer of aside) layer.setAttribute("aria-hidden", "true");
    this.element.append(
      this.sheets,
      this.under,
      this.heads,
      this.text,
      this.after,
      this.over,
    );
  }

  /** How wide its text is. */
  get room() {
    return Math.max(24, this.width - this.left - this.right);
  }

  add(index: number, elements: HTMLElement[]) {
    const { sections } = this.pages;
    const { page, start, columns, ruled } = sections[index]!;
    this.indexes.push(index);
    this.left = Math.min(this.left, page.left * PT);
    this.right = Math.min(this.right, page.right * PT);
    if (sections.length > 1)
      for (const element of elements) element.dataset.section = String(index);
    const [first] = elements;
    const named = elements.find((element) => element.dataset.id)?.dataset.id;
    if (named) this.text.dataset.first ??= named;
    if (first && this.text.childNodes.length && start !== "continuous")
      first.dataset.begin =
        { oddPage: "odd", evenPage: "even" }[start ?? ""] ?? "page";
    if (!columns) return this.runs.add(elements);
    const box = create("div", "word-columns");
    box.dataset.section = String(index);
    if (named) box.dataset.first = named;
    if (first?.dataset.begin) box.dataset.begin = first.dataset.begin;
    box.style.columnCount = String(columns.length);
    box.style.columnGap = `${columns[0]![1]}pt`;
    if (ruled) box.dataset.ruled = "";
    // Only columns that something follows on their page are made equally long.
    if (sections[index + 1]?.start !== "continuous") box.dataset.fill = "";
    // Where Word last began a column.
    for (const element of elements.slice(1))
      if (element.firstElementChild?.classList.contains("word-turn"))
        element.dataset.turned = "";
    box.append(...elements);
    this.runs.add([box]);
  }

  private section(element: HTMLElement) {
    return Number(element.dataset.section ?? this.indexes[0]);
  }

  /** Makes its text as wide as its pages have room for. */
  widen() {
    const { style } = this.element;
    style.width = px(this.width);
    style.paddingInline = `${px(this.left)} ${px(this.right)}`;
    // What parts the words is as wide as the sheet: they may begin and end beyond the margins.
    style.setProperty("--reach-left", px(-this.left));
    style.setProperty("--reach-right", px(-this.right));
    for (const part of this.runs.elements()) {
      if (part.dataset.section === undefined) continue;
      // A section with wider margins than the rest.
      const { page } = this.pages.sections[this.section(part)]!;
      const left = page.left * PT - this.left;
      const right = page.right * PT - this.right;
      if (left > 0.5) part.style.setProperty("--in", px(left));
      if (right > 0.5) part.style.setProperty("--out", px(right));
    }
  }

  /** Lays its text on pages, and says which number the next one has. */
  lay(number: number) {
    this.homes.clear();
    this.moved.clear();
    this.anew.clear();
    this.runs.gather();
    this.unpush(this.pushes);
    this.shorten();
    // Where words changed, there may be room again.
    for (const box of this.text.querySelectorAll<HTMLElement>(
      ".word-columns",
    )) {
      this.loosen(box);
      if (this.held.get(box) === heldIn(box)) continue;
      this.asked.delete(box);
      const before = this.runs.before(box);
      if (before) this.asked.delete(before);
    }
    this.things();
    let sheets: Sheet[] = [];
    let atoms: Measured[] = [];
    let split = 0;
    const plans: string[] = [];
    for (let round = 0; round < ROUNDS; round++) {
      atoms = this.atoms();
      const leaves: Leaf[] = (this.leaves = []);
      const laid = divide(
        atoms.map((one) => one.atom),
        (at, section) => {
          const leaf = this.leaf(leaves, at, section, number);
          const height = leaf.height - leaf.top - leaf.bottom;
          return { height, spare: Math.min(height * LATE, leaf.spare) };
        },
        number,
      );
      sheets = laid.sheets;
      // Text in columns that's too long for its page goes on in columns on the next.
      const columns = this.columns(atoms, laid.places);
      if (columns === "moved" && split++ < 500) {
        round--;
        continue;
      }
      const cuts = this.stack(sheets, atoms);
      const down = this.sunk(sheets);
      const tops = this.begin(laid.places, atoms, down);
      const plan = this.plan(sheets, laid.places, atoms, down, tops);
      // Words beside something may be parted one way, and once they are, another. Then it's
      // always the same one of the two.
      const sign = signOf(plan, cuts);
      const known = plans.indexOf(sign);
      const cycle = known < 0 ? [] : plans.slice(known);
      plans.push(sign);
      const settled = !this.apply(plan, cuts);
      const chosen = cycle.length > 0 && cycle.every((one) => sign <= one);
      if ((settled || chosen) && columns !== "changed") break;
    }
    this.element.style.height = px(this.tall);
    const boxes = this.text.querySelectorAll(".word-columns");
    for (const box of [...boxes, ...this.cuts.keys()])
      this.held.set(box, heldIn(box));
    this.loose();
    this.repeat(sheets, atoms);
    this.clip(sheets, atoms);
    return (this.leaves.at(-1)?.number ?? number - 1) + 1;
  }

  /** One more page: its number and what's at its top and foot. */
  private leaf(
    leaves: Leaf[],
    at: number,
    section: number,
    first: number,
  ): Leaf {
    leaves.length = Math.min(leaves.length, at);
    const before = leaves[at - 1];
    const fresh = !before || before.section !== section;
    const { count, first: apart } = this.pages.sections[section]!;
    const number =
      fresh && count?.from ? count.from : before ? before.number + 1 : first;
    let kind: Leaf["kind"] = "default";
    if (fresh && apart) kind = "first";
    else if (this.pages.model.facing && number % 2 === 0) kind = "even";
    const { top, bottom, spare } = this.pages.part(section, kind);
    const { height } = this;
    const leaf: Leaf = {
      ...{ section, number, kind, at: 0, height, top, bottom, spare },
      notes: [],
    };
    leaves.push(leaf);
    return leaf;
  }

  /** Where a page's text begins, from where the first one's does. */
  private start = (leaf: Leaf) => leaf.at + leaf.top - this.lead;

  /** The page at a height in the text. */
  private leafAt(y: number) {
    const { leaves } = this;
    let at = leaves.length - 1;
    while (at > 0 && this.start(leaves[at]!) - 4 > y) at--;
    return leaves[at]!;
  }

  private on = (leaf: Leaf): On => ({
    page: this.pages.sections[leaf.section]!.page,
    number: leaf.number,
    height: leaf.height,
    top: leaf.top,
    bottom: leaf.bottom,
    shift: this.left,
  });

  /** Puts the sheets under each other, and says where rows go on on the next one. */
  private stack(sheets: Sheet[], atoms: Measured[]) {
    const { leaves } = this;
    let at = 0;
    const cuts = new Map<HTMLElement, Cut[]>();
    sheets.forEach((sheet, index) => {
      // A text without anything in it has a page too.
      const leaf =
        leaves[index] ?? this.leaf(leaves, index, this.indexes[0], 1);
      leaf.at = at;
      const notes = sheet.notes ? sheet.notes + NOTES : 0;
      // Something higher than a page makes the page higher.
      const over = sheet.used + notes - (this.height - leaf.top - leaf.bottom);
      leaf.height = this.height + (over > leaf.spare + 1 ? over : 0);
      at += leaf.height + GAP;
      const next = sheets[index + 1];
      leaf.notes = notesOn(atoms, sheet, next);
      const cut = next?.line ? atoms[next.atom] : undefined;
      if (!next || !cut?.atom.cut) return;
      // How much of the row is on this page, and what's between that and the rest.
      const again = sheet.atom === next.atom && sheet.line > 0;
      const from = again ? (cut.atom.head ?? 0) : sheet.offset;
      cuts.set(cut.element, [
        ...(cuts.get(cut.element) ?? []),
        {
          index,
          piece: sheet.used - from,
          after:
            leaf.height - leaf.top - sheet.used + GAP + (cut.atom.head ?? 0),
        },
      ]);
    });
    this.lead = leaves[0]?.top ?? 0;
    // Up to where the next page's text begins.
    for (const pieces of cuts.values())
      for (const one of pieces) one.after += leaves[one.index + 1]?.top ?? 0;
    this.tall = at - GAP;
    return cuts;
  }

  /* What stands in the text, measured. */

  private y = (top: number) => (top - this.origin) / this.pages.scale;

  /** Has heights counted from where the text begins now. */
  private look() {
    this.origin = this.text.getBoundingClientRect().top;
  }

  private atoms(): Measured[] {
    this.look();
    this.bare = this.runs.bare(this.y);
    const marks = new Map<Element, HTMLElement[]>();
    for (const mark of this.text.querySelectorAll<HTMLElement>(
      "[data-note], [data-turn], [data-break]:not([hidden]), .word-anchor",
    )) {
      const own = mark.closest(".word-rows, p");
      const outer =
        mark.closest(".word-columns") ??
        (own?.closest(".word-table") ? topmost(own, this.text) : own);
      if (outer) marks.set(outer, [...(marks.get(outer) ?? []), mark]);
    }
    const found: Measured[] = [];
    let begin: string | undefined;
    let framed: HTMLElement[] = [];
    const clean = this.pages.paper.dataset.clean !== undefined;
    for (const element of this.runs.elements()) {
      begin = element.dataset.begin ?? begin;
      if (clean && element.dataset.gone !== undefined) continue;
      if (element.dataset.frame && this.apart(element)) {
        framed.push(element);
        continue;
      }
      const { length } = found;
      const own = marks.get(element) ?? [];
      if (element.classList.contains("word-table"))
        this.rows(element, marks, found);
      else if (element.classList.contains("word-columns"))
        found.push(this.columned(element, own));
      else found.push(this.paragraph(element, own));
      const first = found[length];
      if (!first) continue;
      if (begin) first.atom.fresh = begin as Atom["fresh"];
      begin = undefined;
      first.first = framed[0];
      first.hung.unshift(...this.frames(framed, element));
      framed = [];
    }
    found.at(-1)?.hung.push(...this.frames(framed, null));
    for (const note of this.after.querySelectorAll<HTMLElement>(
      ":scope > .word-ends > .word-note",
    )) {
      const one = this.paragraph(note, []);
      one.atom.section = this.indexes.at(-1)!;
      found.push(one);
    }
    for (const one of found) {
      const hung = one.hung.filter(({ thing }) => thing.at?.wrap !== "none");
      if (!hung.length || one.element.classList.contains("word-columns"))
        continue;
      one.atom.holes = (sheet, top) =>
        hung.flatMap((each) => this.hole(each, this.leaves[sheet]!, top));
    }
    return found;
  }

  /** Whether something put in a box of its own stays in one: what's longer than a page goes in
   * the text, where it can go on on the next. */
  private apart(element: HTMLElement) {
    const { page } = this.pages.sections[this.section(element)]!;
    const room = this.height - (page.top + page.bottom) * PT;
    if (element.offsetHeight < room * 0.95) return true;
    this.unbox(element);
    return false;
  }

  private unbox(element: HTMLElement) {
    const { side_x, from_x, x = 0 } = JSON.parse(element.dataset.frame!);
    delete element.dataset.frame;
    if (side_x) element.dataset.align = side_x;
    else {
      const from = from_x === "page" ? x - this.left / PT : x;
      element.style.setProperty("--from", `${from.toFixed(2)}pt`);
    }
  }

  /** What's in boxes of its own before a paragraph, those that say the same in one. */
  private frames(elements: HTMLElement[], next: HTMLElement | null): Hung[] {
    const found: (Hung & { said: string })[] = [];
    for (const element of elements) element.style.minWidth = "";
    for (const element of elements) {
      const said = element.dataset.frame!;
      const frame = JSON.parse(said) as NonNullable<WordParagraph["frame"]>;
      const w = element.offsetWidth / PT;
      const h = element.offsetHeight / PT;
      const last = found.at(-1);
      if (last?.said === said && !frame.drop) {
        last.boxes.push(element);
        last.thing.w = Math.max(last.thing.w, w);
        last.thing.h += h;
        continue;
      }
      const at = {
        ...{ from_x: "column", from_y: "paragraph", wrap: "square" as const },
        ...frame,
        ...(frame.margin && { x: -w - 4 }),
      };
      const { drop } = frame;
      const thing = { w, h, shapes: [], at };
      if (drop && next) {
        const pitch = parseFloat(getComputedStyle(next).lineHeight) || 18;
        thing.h = Math.max(1, ((drop - 0.4) * pitch) / PT);
      }
      found.push({ mark: element, thing, boxes: [element], drop, said });
    }
    // Paragraphs that are in one box are as wide as the widest.
    for (const { boxes, thing } of found)
      if (boxes.length > 1)
        for (const box of boxes) box.style.minWidth = px(thing.w * PT);
    return found;
  }

  /** What a paragraph's things take of the page when it begins so far down. */
  private hole(hung: Hung, leaf: Leaf, top: number): Hole[] {
    const { block } = this.put(hung, leaf, top);
    if (!block) return [];
    const { side, end } = block;
    return [
      { top: block.top, end, part: side !== "all", fixed: fixed(hung.thing) },
    ];
  }

  /** Where something lies on its page, and what that takes of the room for words. */
  private put({ thing }: Hung, leaf: Leaf, top: number) {
    const spot = place(thing, this.on(leaf), top);
    const block = around(thing, spot, this.room);
    const stop = leaf.height - leaf.top - leaf.bottom;
    if (!block || block.top >= stop || block.end <= 0)
      return { ...spot, block: null };
    return {
      ...spot,
      block: {
        ...block,
        top: Math.max(0, block.top),
        end: Math.min(block.end, stop + 4),
      },
    };
  }

  private things_of(marks: HTMLElement[]): Hung[] {
    return marks.flatMap((mark) => {
      const thing = this.pages.kit.things.get(mark);
      const box = this.boxes.get(mark);
      return thing?.at && box ? [{ mark, thing, boxes: [box] }] : [];
    });
  }

  /** Text in columns: one box, as high as its words want, or as there's room for. */
  private columned(element: HTMLElement, marks: HTMLElement[]): Measured {
    const natural = element.offsetHeight;
    const measured: Measured = {
      atom: {
        height: natural,
        above: this.above(element),
        section: this.section(element),
        wide: true,
        columns: (room) => {
          const { fill, full } = element.dataset;
          delete measured.tall;
          if (fill === undefined && full === undefined && natural <= room)
            return natural;
          measured.tall = Math.max(64, Math.floor(room - 0.5));
          return measured.tall;
        },
      },
      element,
      pushed: element,
      notes: [],
      hung: this.things_of(marks),
    };
    this.note(measured, marks, () => 0);
    return measured;
  }

  /** The stretches without words that something stands across. */
  private across(top: number, bottom: number) {
    return this.bare.filter((one) => one.top < bottom && one.end > top);
  }

  private paragraph(element: HTMLElement, marks: HTMLElement[]): Measured {
    const rect = element.getBoundingClientRect();
    const [top, bottom] = [this.y(rect.top), this.y(rect.bottom)];
    const { dataset } = element;
    const keep = dataset.keep?.split(" ") ?? [];
    // One without words stands beside what has no room beside it, unless it's told not to.
    const bare = !element.textContent && !element.querySelector(DRAWN);
    if (bare) dataset.bare = "";
    else delete dataset.bare;
    const crossed = this.across(top, bottom);
    let read: Lines | undefined;
    const lines = () => (read ??= linesOf(element, this.y, crossed));
    const height = crossed.length
      ? lines().heights.reduce((sum, one) => sum + one, 0)
      : bottom - top;
    const one = dataset.whole !== undefined;
    const begins =
      keep.includes("fresh") ||
      !!element.querySelector("[data-break][hidden]") ||
      this.moved.has(element);
    const atom: Atom = {
      height,
      above: this.above(element),
      section: this.section(element),
      ...(dataset.over !== undefined && { over: Number(dataset.over) * PT }),
      ...(!one && { lines: () => lines().heights }),
      ...(keep.includes("keep") && { keep: true }),
      ...(keep.includes("whole") && { whole: true }),
      ...(keep.includes("alone") && { alone: true }),
      ...(begins && { fresh: "page" as const }),
      ...(bare && { solid: true }),
    };
    const measured: Measured = {
      atom,
      element,
      pushed: element,
      notes: [],
      hung: this.things_of(marks),
    };
    this.note(measured, marks, (mark) =>
      one ? 0 : lineAt(lines().tops, this.y(spot(mark).top)),
    );
    return measured;
  }

  /** What the marks in something say: a note hangs from it, a page of Word's began there, or
   * one ends. */
  private note(
    { atom, notes }: Measured,
    marks: HTMLElement[],
    lineOf: (mark: HTMLElement) => number,
  ) {
    for (const mark of marks) {
      const { note, turn, break: end } = mark.dataset;
      if (note === undefined && turn === undefined && end !== "page") continue;
      const line = lineOf(mark);
      if (note !== undefined) {
        notes.push({ line, index: Number(note) });
        const height = this.pages.noteHeight(Number(note));
        if (height) (atom.notes ??= []).push({ line, height });
      } else if (atom.columns) continue;
      else if (turn !== undefined) (atom.turns ??= []).push(line);
      else (atom.breaks ??= []).push(line);
    }
  }

  private rows(
    table: HTMLElement,
    marks: Map<Element, HTMLElement[]>,
    found: Measured[],
  ) {
    let above = this.above(table);
    let head = 0;
    let headers = true;
    const heads: HTMLElement[] = [];
    const first = table.querySelector(":scope > .word-rows");
    for (const rows of table.children as Iterable<HTMLElement>) {
      if (!rows.classList.contains("word-rows")) continue;
      const rect = rows.getBoundingClientRect();
      const [top, bottom] = [this.y(rect.top), this.y(rect.bottom)];
      const pieces = this.cuts.get(rows) ?? [];
      const cut = pieces.reduce((sum, one) => sum + one.after, 0);
      const height = bottom - top - cut;
      // Parted, one gets a little higher. If it's much, something in it doesn't fit on any page:
      // unless there's that much more in it than there was.
      const letters = rows.textContent!.length;
      const drawn = drawnIn(rows);
      const usual = this.usual.get(rows) ?? { height, letters, drawn };
      const more = Math.max(1, (letters + 1) / (usual.letters + 1));
      const most = usual.height * more + Math.max(0, drawn - usual.drawn);
      const stiff = this.stiff.get(rows);
      if (stiff !== undefined && stiff !== heldIn(rows)) {
        this.stiff.delete(rows);
        delete rows.dataset.whole;
      }
      if (!pieces.length) this.usual.set(rows, { height, letters, drawn });
      else if (height > most + pieces.length * this.height * 0.5) {
        rows.dataset.whole = "";
        this.stiff.set(rows, heldIn(rows));
      }
      headers &&= rows.dataset.header !== undefined;
      const atom: Atom = {
        ...{ height, above, section: this.section(table) },
        ...{ wide: true, solid: true },
      };
      const own = marks.get(rows) ?? [];
      const measured: Measured = {
        atom,
        element: rows,
        pushed: rows === first ? table : rows,
        notes: [],
        hung: [],
        heads,
      };
      above = 0;
      if (headers) {
        atom.keep = true;
        heads.push(rows);
        head += height;
      } else if (head && head < this.height / 3) atom.head = head;
      // One of more than a few lines goes on on the next page.
      if (rows.dataset.whole === undefined && height > SHORT) atom.cut = true;
      const at = (mark: HTMLElement) =>
        this.uncut(rows, this.y(spot(mark).top) - top);
      this.note(
        measured,
        own.filter(({ dataset }) => dataset.break === undefined),
        (mark) => (atom.cut ? at(mark) : 0),
      );
      // Word's page began with this row, not somewhere in it.
      if (own.some((mark) => mark.dataset.turn !== undefined && at(mark) < 16))
        atom.turns = [0];
      else delete atom.turns;
      found.push(measured);
    }
  }

  /** How far down something in a row is, without what's between two pages. */
  private uncut(rows: HTMLElement, y: number) {
    let left = y;
    let found = 0;
    for (const { piece, after } of this.cuts.get(rows) ?? []) {
      if (left <= piece) break;
      found += piece;
      left = Math.max(0, left - piece - after);
    }
    return found + left;
  }

  /* What parts the text. */

  /** How far down the text of pages stands that's in their middle or at their foot. */
  private sunk(sheets: Sheet[]) {
    return sheets.map(({ used }, index) => {
      const leaf = this.leaves[index]!;
      const { anchor } = this.pages.sections[leaf.section]!;
      const spare = leaf.height - leaf.top - leaf.bottom - used;
      if (!anchor || spare < 1) return 0;
      return anchor === "center" ? spare / 2 : spare;
    });
  }

  /** Has a piece of the text begin with the first thing that begins on each page, and says where
   * they all do. What follows the text begins at its `end`. */
  private begin(places: Place[], atoms: Measured[], down: number[]) {
    const tops: number[] = [];
    const starts = new Set<HTMLElement>();
    let end: number | undefined;
    let on = -1;
    atoms.forEach((one, at) => {
      const place = places[at];
      if (!place) return;
      const { sheet } = place;
      const top = () =>
        this.start(this.leaves[sheet]!) +
        down[sheet]! +
        place.top -
        this.above(one.pushed);
      if (this.after.contains(one.element)) end ??= top();
      else if (sheet !== on && this.runs.holds(one.pushed)) {
        on = sheet;
        starts.add(one.first ?? one.pushed);
        tops.push(top());
      }
    });
    this.runs.arrange(starts);
    return { tops, end };
  }

  /** What parts the text: the stretches it can't use, from one page to the next and beside what
   * floats, and what goes down to where the next page begins. */
  private plan(
    sheets: Sheet[],
    places: Place[],
    atoms: Measured[],
    down: number[],
    { tops, end }: { tops: number[]; end?: number },
  ) {
    const { leaves } = this;
    const blocks: Block[] = [];
    const pushes: Push[] = [];
    const rows: [number, number][] = [];
    sheets.forEach((_, index) => {
      const next = sheets[index + 1];
      const begin = next && atoms[next.atom];
      if (!next || next.blank || !begin) return;
      const { atom } = begin;
      // A page left empty is only passed over.
      let last = index;
      while (sheets[last]!.blank) last--;
      const sheet = sheets[last]!;
      const from = this.start(leaves[last]!) + down[last]! + sheet.used;
      const again = next.line ? atom.cut : next.atom > 0;
      const { under } = places[next.atom]!;
      const to =
        this.start(leaves[index + 1]!) +
        down[index + 1]! +
        (under !== undefined && !next.line
          ? under
          : (next.hard && !next.line ? (atom.over ?? atom.above) : 0) +
            (again ? (atom.head ?? 0) : 0));
      if (!next.line) {
        // A row of a table is put there itself. Else it has a piece of its own there.
        if (!this.runs.holds(begin.pushed))
          pushes.push({ element: begin.pushed, to, from });
        return;
      }
      // A row that goes on goes around the end by itself: here it would be sent away.
      if (atom.cut) {
        const again = sheet.atom === next.atom && sheet.line > 0;
        const top = from - sheet.used + (again ? 0 : sheet.offset);
        rows.push([top, to + atom.height - next.line]);
        return;
      }
      blocks.push({
        side: "all",
        top: from + Math.min(sheet.next / 2, 24),
        end: to,
        wide: this.room,
        gap: true,
      });
    });
    atoms.forEach((one, index) => {
      const at = places[index];
      const leaf = at && leaves[at.sheet];
      if (!leaf || !one.hung.length) return;
      if (one.element.classList.contains("word-columns")) return;
      const start = this.start(leaf) + down[at.sheet]!;
      for (const hung of one.hung) {
        if (hung.thing.at?.wrap === "none") continue;
        const { x, y, block } = this.put(hung, leaf, at.top);
        const from = tops[this.runs.of(hung.mark)] ?? 0;
        this.move(hung, x, y + down[at.sheet]!, leaf, from);
        if (!block) continue;
        if (block.side !== "all" && this.sends(hung, one.element, at.sheet))
          continue;
        blocks.push({
          ...block,
          top: start + block.top,
          end: start + block.end,
        });
      }
    });
    blocks.sort((one, other) => one.top - other.top);
    return {
      blocks: blocks.filter(
        ({ gap, top, end }) =>
          gap || !rows.some((row) => top < row[1] && end > row[0]),
      ),
      pushes,
      tops,
      end,
    };
  }

  /** Whether the words that something sends away take their paragraph along to the next page: it
   * goes there with it, and leaves these alone. */
  private sends(hung: Hung, element: HTMLElement, page: number) {
    const homes = this.homes.get(hung.mark) ?? [];
    this.homes.set(hung.mark, [...homes, page]);
    if ((homes.at(-1) ?? page) <= page || !homes.includes(page)) return false;
    this.moved.add(element);
    return true;
  }

  /** Puts something where it lies, from the top left of the page's text. What stands in the text
   * itself is in a piece of it, that begins at `from`. */
  private move(
    { mark, boxes }: Hung,
    x: number,
    y: number,
    leaf: Leaf,
    from: number,
  ) {
    if (!mark.dataset.frame) return this.lie(boxes[0]!, x, y, leaf);
    let top = this.start(leaf) + y - from;
    for (const box of boxes) {
      box.style.left = px(x);
      box.style.top = px(top);
      top += box.offsetHeight;
    }
  }

  /** The same for a drawing on its layer. Nothing of it is seen beyond its own sheet. */
  private lie(box: HTMLElement, x: number, y: number, leaf: Leaf) {
    const [left, top] = [x + this.left, y + leaf.top];
    box.style.left = px(left);
    box.style.top = px(top + leaf.at);
    const right = this.width - left - box.offsetWidth;
    const under = leaf.height - top - box.offsetHeight;
    const edges = [-top, -right, -under, -left].map(px).join(" ");
    box.style.clipPath = `inset(${edges})`;
  }

  /** Draws what floats, on the layer it lies on, or among the words of a cell or a column. */
  private things() {
    const { kit } = this.pages;
    const found = new Set<Element>();
    for (const mark of this.text.querySelectorAll<HTMLElement>(
      ".word-anchor",
    )) {
      const thing = kit.things.get(mark);
      if (!thing?.at) continue;
      const inside =
        mark.closest(".word-cell") ??
        (fixed(thing) ? null : mark.closest(".word-columns"));
      if (inside && thing.at.wrap !== "none") {
        besideWords(mark, thing, kit);
        continue;
      }
      found.add(mark);
      let box = this.boxes.get(mark);
      if (!box) {
        box = create("div", "word-thing");
        box.append(drawn(thing, kit));
        box.style.zIndex = String(thing.at.z ?? 0);
        this.boxes.set(mark, box);
        (thing.at.behind ? this.under : this.over).append(box);
      }
      // One as high as its words is only now known.
      const grown = box.querySelector<HTMLElement>("[data-fits]");
      if (grown) thing.h = grown.offsetHeight / PT;
    }
    for (const [mark, box] of this.boxes)
      if (!found.has(mark)) {
        box.remove();
        this.boxes.delete(mark);
      }
  }

  /** What floats without sending any words away goes where its paragraph ended up. */
  private loose() {
    this.look();
    const flow = this.element.getBoundingClientRect();
    const { scale, kit } = this.pages;
    for (const [mark, box] of this.boxes) {
      const thing = kit.things.get(mark)!;
      const columns = mark.closest(".word-columns");
      if (thing.at!.wrap !== "none" && !columns) continue;
      const p = mark.parentElement!;
      const cell = mark.closest(".word-cell")?.getBoundingClientRect();
      const [rect] = columns ? p.getClientRects() : [];
      const top = this.y((rect ?? p.getBoundingClientRect()).top);
      const leaf = this.leafAt(top);
      const inside = rect ?? cell;
      const pad = cell ? 7.2 : 0;
      const { x, y } = place(
        thing,
        this.on(leaf),
        top - this.start(leaf),
        inside && {
          left: (inside.left - flow.left) / scale - this.left + pad,
          width: inside.width / scale - 2 * pad,
        },
      );
      this.lie(box, x, y, leaf);
    }
  }

  /** Puts everything where the plan has it. Says whether that was anything new. */
  private apply(
    { blocks, pushes, tops, end }: Plan,
    cuts: Map<HTMLElement, Cut[]>,
  ) {
    const { style } = this.element;
    const lead = px(this.lead);
    if (style.paddingTop !== lead) style.paddingTop = lead;
    let fresh = this.runs.lay(tops, blocks, this);
    const high = end === undefined ? "" : px(end);
    if (this.text.style.height !== high) this.text.style.height = high;
    if (this.cut(cuts)) fresh = true;
    const same =
      pushes.length === this.pushes.length &&
      pushes.every(({ element, to, from }, at) => {
        const old = this.pushes[at]!;
        const as = near(to, old.to) && near(from, old.from);
        return as && element === old.element;
      });
    if (!same) {
      this.push(pushes);
      fresh = true;
    }
    return this.straighten() || fresh;
  }

  /** Rows that end before a page they went on on aren't parted there any more. */
  private shorten() {
    const { scale } = this.pages;
    const less = [...this.cuts].flatMap(([rows, pieces]) => {
      if (several(rows) && this.held.get(rows) !== heldIn(rows))
        return [{ rows, pieces, count: 0 }];
      const end = wordsTo(rows, scale);
      const count = gapsOf(pieces).filter(([top]) => top < end - 1).length;
      return count < pieces.length ? [{ rows, pieces, count }] : [];
    });
    for (const { rows, pieces, count } of less) {
      const left = pieces.slice(0, count);
      rows.dataset.cut = "";
      this.cuts.set(rows, left);
      carve(rows, gapsOf(left), scale);
    }
  }

  /** Parts rows that go on on the next page. Says whether any is parted elsewhere now. */
  private cut(cuts: Map<HTMLElement, Cut[]>) {
    let fresh = false;
    const parted: HTMLElement[] = [];
    const { scale } = this.pages;
    // Those that an undo has brought back are parted as they were then.
    for (const rows of this.text.querySelectorAll<HTMLElement>("[data-cut]"))
      if (!this.cuts.has(rows)) this.cuts.set(rows, []);
    for (const rows of [...this.cuts.keys()])
      if (!cuts.has(rows)) {
        fresh = true;
        carve(rows, [], scale);
        delete rows.dataset.cut;
        this.cuts.delete(rows);
      }
    for (const [rows, pieces] of cuts) {
      const gaps = gapsOf(pieces);
      // Where a table inside is matters too.
      const held = rows.querySelector(".word-table") && rows.textContent;
      const sign = [...gaps.flat().map(Math.round), held?.length].join(" ");
      const known = rows.dataset.cut === sign && this.cuts.has(rows);
      if (known && stands(rows, gaps, scale)) continue;
      fresh = true;
      // Several that are in one piece may have room for another one over the end of the page now,
      // but as they're parted the first is as high as if they hadn't.
      if (
        this.cuts.get(rows)?.length &&
        several(rows) &&
        !this.anew.has(rows)
      ) {
        this.anew.add(rows);
        this.cuts.set(rows, []);
        rows.dataset.cut = "";
        carve(rows, [], scale);
        continue;
      }
      rows.dataset.cut = sign;
      this.cuts.set(rows, pieces);
      carve(rows, gaps, scale);
      parted.push(rows);
    }
    for (const rows of parted) clear(rows, scale);
    return fresh;
  }

  /* Columns. */

  /** Makes columns as high as there's room for. What's too much goes to a box of its own on the
   * next page, and comes back when there's room again. */
  private columns(atoms: Measured[], places: Place[]) {
    let changed: "" | "changed" = "";
    for (const [index, one] of atoms.entries()) {
      const { element, tall, atom } = one;
      if (!atom.columns || tall === undefined) continue;
      if (element.style.height !== px(tall)) {
        element.style.height = px(tall);
        element.dataset.full = "";
        changed = "changed";
      }
      if (this.fenced(one, places[index]!)) changed = "changed";
      if (this.pour(element, tall, places[index]!)) return "moved";
    }
    return changed;
  }

  /** Fills columns, and those they go on in on the next pages. Says whether anything moved. */
  private pour(element: HTMLElement, tall: number, { sheet }: Place) {
    const { height, top, bottom } = this.leaves[sheet]!;
    let box = element;
    let high = tall;
    let moved = false;
    for (;;) {
      const did = this.shift(box, high);
      if (!did) break;
      moved = true;
      if (did === "back") continue;
      box = this.runs.after(box)!;
      high = Math.floor(height - top - bottom - 0.5);
      box.style.height = px(high);
      box.dataset.full = "";
    }
    if (moved) this.loosen(box);
    return moved;
  }

  /** Columns with nothing that goes on after them are no higher than their words want, unless
   * their section fills its page. */
  private loosen(box: HTMLElement) {
    const { full, fill } = box.dataset;
    if (full === undefined || fill !== undefined) return;
    if (this.runs.after(box)?.dataset.goes !== undefined) return;
    box.style.height = "";
    delete box.dataset.full;
  }

  /** Keeps the words in columns off what lies on their page. */
  private fenced({ element, hung, tall = 0 }: Measured, at: Place) {
    const things = hung.filter(({ thing }) => thing.at?.wrap !== "none");
    const known = element.querySelector<HTMLElement>(":scope > .word-gaps");
    if (!things.length && !known) return false;
    const leaf = this.leaves[at.sheet]!;
    const count = Number(element.style.columnCount) || 1;
    const gap = parseFloat(element.style.columnGap) * PT || 0;
    const box = element.getBoundingClientRect();
    const { scale } = this.pages;
    const wide = (box.width / scale - (count - 1) * gap) / count;
    const inset =
      (box.left - this.element.getBoundingClientRect().left) / scale;
    const blocks: Block[] = [];
    for (const { mark, thing } of things) {
      const [rect] = mark.parentElement!.getClientRects();
      const column = rect
        ? Math.round((rect.left - box.left) / scale / (wide + gap))
        : 0;
      const left = inset + column * (wide + gap);
      const { x, y } = place(thing, this.on(leaf), 0, { left, width: wide });
      for (let index = 0; index < count; index++) {
        const from = x - inset - index * (wide + gap);
        const block = around(thing, { x: from, y: y - at.top }, wide);
        if (!block) continue;
        const [top, end] = [Math.max(0, block.top), Math.min(tall, block.end)];
        // The columns are one long one that's cut into as many pieces.
        const before = index * tall;
        if (end - top > 1)
          blocks.push({ ...block, top: before + top, end: before + end });
      }
    }
    const host = gapsIn(element);
    const old = host.innerHTML;
    blocks.sort((one, other) => one.top - other.top);
    fence(host, blocks);
    return host.innerHTML !== old;
  }

  /** Moves words between columns and those they go on in on the next page. */
  private shift(element: HTMLElement, tall: number): "" | "sent" | "back" {
    const next = this.runs.after(element);
    const rest = next?.dataset.goes !== undefined ? next : null;
    const parts = inColumns(element);
    const box = element.getBoundingClientRect();
    const edge = box.right + this.pages.scale;
    const beyond = parts.findIndex((part) =>
      [...part.getClientRects()].some((rect) => rect.left > edge),
    );
    if (beyond >= 0) return this.send(element, rest, parts.slice(beyond), edge);
    if (!rest || !this.has(element, parts.at(-1), tall, rest)) return "";
    // As much as there's room for comes back: what's too much goes again.
    const own = selected(this.text);
    const [first] = inColumns(rest);
    const last = parts.at(-1);
    if (first?.dataset.rest !== undefined && last) rejoin(last, first);
    else if (first) element.append(first);
    if (!inColumns(rest).length) rest.remove();
    if (last) this.pages.tabs(last);
    own?.();
    return "back";
  }

  /** Sends what's beyond the last column on to the next page. A paragraph that begins before
   * that is parted. */
  private send(
    element: HTMLElement,
    rest: HTMLElement | null,
    parts: HTMLElement[],
    edge: number,
  ) {
    const own = selected(this.text);
    const [first] = parts as [HTMLElement];
    let moving = parts;
    if (first.getClientRects()[0]!.left <= edge) {
      const piece = first.tagName === "P" ? parted(first, edge) : null;
      moving = piece ? [piece, ...parts.slice(1)] : parts.slice(1);
      if (piece) {
        const key =
          first.dataset.rest || (first.dataset.parted ??= `${++parting}`);
        first.dataset.parted = key;
        const of = first.dataset.id || first.dataset.of;
        if (of) piece.dataset.of = of;
        for (const name of ["id", "marker", "parted", "turned", "above"])
          delete piece.dataset[name];
        piece.dataset.rest = key;
        piece.style.marginTop = "";
        piece.style.removeProperty("--first");
      }
    }
    if (!moving.length) {
      own?.();
      return "";
    }
    let to = rest;
    if (!to) {
      to = element.cloneNode(false) as HTMLElement;
      to.dataset.goes = "";
      for (const key of ["begin", "full", "above"]) delete to.dataset[key];
      to.style.height = to.style.marginTop = "";
      element.after(to);
    }
    // One that was parted there already goes on from the same paragraph.
    const [there] = inColumns(to);
    const last = moving.at(-1)!;
    const { rest: goes, parted: ends } = last.dataset;
    if (there && [goes, ends].includes(there.dataset.rest ?? "none")) {
      rejoin(last, there);
      to.prepend(...moving);
    } else if (there) there.before(...moving);
    else to.append(...moving);
    // What goes on somewhere else has its tabs elsewhere on their lines.
    for (const one of [first, moving[0]!, last]) this.pages.tabs(one);
    own?.();
    return "sent";
  }

  /** Whether columns have room for a line more of what goes on on the next page. Asked once for
   * the same words: where Word leaves a line alone on neither side, there's always some. */
  private has(
    element: HTMLElement,
    last: HTMLElement | undefined,
    tall: number,
    rest: HTMLElement,
  ) {
    const [first] = inColumns(rest);
    if (!first || !last) return true;
    const held = [element, rest].map(
      (one) => `${one.textContent!.length}/${one.childElementCount}`,
    );
    // What lies in them may have moved meanwhile.
    const gaps = element.querySelector(":scope > .word-gaps")?.innerHTML;
    const sign = [tall, ...held, gaps].join();
    const goes =
      first.dataset.rest && first.dataset.rest === last.dataset.parted;
    // What comes after a paragraph may bring something along that sends it all away again. Then
    // the end of that paragraph can still come back by itself.
    const asked = this.asked.get(element) ?? new Map<string, number>();
    const times = asked.get(sign) ?? 0;
    if (times > (goes ? 1 : 0)) return false;
    this.asked.set(element, asked.set(sign, times + 1));
    const { scale } = this.pages;
    const box = element.getBoundingClientRect();
    const end = [...last.getClientRects()].at(-1)!;
    const columns = Number(element.style.columnCount) || 1;
    const column = ((end.left + 2 - box.left) * columns) / box.width;
    if (column < columns - 1) return true;
    const line = parseFloat(getComputedStyle(first).lineHeight) || 18;
    // Two lines at least, and of three none is left alone. Of a paragraph that began here, one, and
    // of one that may be parted anywhere.
    const count = Math.round(first.offsetHeight / line) || 1;
    const some = first.dataset.keep?.includes("alone") ? 1 : count;
    const least = goes
      ? (some < 3 ? some : 1) * line
      : (some < 2 ? 1 : count < 4 ? count : 2) * line + this.above(first);
    // Letters may be a little higher or lower than their line.
    return (box.bottom - end.bottom) / scale > least - line / 3;
  }

  /* What begins a page. */

  /** The room over something, as the document has it. */
  private above(element: HTMLElement) {
    const { above } = element.dataset;
    if (above !== undefined) return Number(above);
    return parseFloat(element.style.marginTop) * PT || 0;
  }

  /** What doesn't begin a page has its own room above it again: also what the browser made of
   * something that does. */
  private unpush(pushes: Push[]) {
    const now = new Set(pushes.map((one) => one.element));
    for (const root of [this.text, this.after])
      for (const element of root.querySelectorAll<HTMLElement>("[data-above]"))
        if (!now.has(element)) {
          const above = Number(element.dataset.above) / PT;
          element.style.marginTop = above ? `${+above.toFixed(2)}pt` : "";
          delete element.dataset.above;
        }
  }

  private push(pushes: Push[]) {
    this.unpush(pushes);
    for (const { element, to, from } of pushes) {
      element.dataset.above = String(this.above(element));
      element.style.marginTop = px(to - from);
    }
    this.pushes = pushes;
  }

  /** A row's height is only known so well: one that begins a page is put there exactly, so that
   * what's missing doesn't grow from page to page. Says whether anything was off by much. */
  private straighten() {
    if (!this.pushes.length) return false;
    let moved = false;
    for (let pass = 0; pass < PASSES; pass++) {
      this.look();
      const off = this.pushes.map(
        ({ element, to }) => this.y(element.getBoundingClientRect().top) - to,
      );
      let far = false;
      // How far the one before has gone back: this one goes along, when it's in the same piece.
      let along = 0;
      let last = NaN;
      for (const [at, { element }] of this.pushes.entries()) {
        const run = this.runs.of(element);
        if (run !== last) along = 0;
        last = run;
        const more = off[at]! - along;
        if (Math.abs(more) < 0.3) continue;
        along += more;
        const { style } = element;
        style.marginTop = px(parseFloat(style.marginTop) - more);
        // What comes after is parted elsewhere then: it's looked at anew.
        far = Math.abs(more) > 4;
        if (far) break;
      }
      moved ||= far;
      if (!far) break;
    }
    return moved;
  }

  /* What's drawn once the text lies. */

  /** Rows that head their table stand over the rest of it on every page. */
  private repeat(sheets: Sheet[], atoms: Measured[]) {
    const { heads } = this;
    let at = 0;
    sheets.forEach((sheet, index) => {
      const begin = atoms[sheet.atom];
      if (!index || sheet.blank || !begin?.atom.head || !begin.heads) return;
      if (sheet.line && !begin.atom.cut) return;
      const table = begin.element.closest<HTMLElement>(".word-table")!;
      const copy = table.cloneNode(false) as HTMLElement;
      copy.append(...begin.heads.map((rows) => rows.cloneNode(true)));
      for (const one of copy.querySelectorAll<HTMLElement>("p")) {
        one.classList.add("word-par");
        delete one.dataset.id;
      }
      copy.style.marginTop = "0";
      const box = create("div", "word-again");
      box.append(copy);
      box.style.left = px(this.left);
      box.style.width = px(this.room);
      box.style.top = px(this.start(this.leaves[index]!) + this.lead);
      const old = heads.children[at++];
      if (!old) heads.append(box);
      else if (old.outerHTML !== box.outerHTML) old.replaceWith(box);
    });
    while (heads.childNodes.length > at) heads.lastChild!.remove();
  }

  /** What has a ground or lines of its own and goes on on the next page isn't drawn between. */
  private clip(sheets: Sheet[], atoms: Measured[]) {
    const holes = new Map<HTMLElement, [number, number][]>();
    for (const [rows, pieces] of this.cuts)
      holes.set(
        rows,
        gapsOf(pieces).map(([from, to]) => [from + 1, to - 1]),
      );
    this.look();
    sheets.forEach((sheet, index) => {
      const next = sheets[index + 1];
      const one = next?.line ? atoms[next.atom] : undefined;
      if (!one || one.atom.cut || one.element.dataset.box === undefined) return;
      const top = this.y(one.element.getBoundingClientRect().top);
      const [leaf, then] = [this.leaves[index]!, this.leaves[index + 1]!];
      const from = this.start(leaf) + sheet.used - top;
      const to = this.start(then) - top;
      const known = holes.get(one.element) ?? [];
      holes.set(one.element, [...known, [from, to]]);
    });
    for (const element of this.clipped)
      if (!holes.has(element)) element.style.clipPath = "";
    for (const [element, found] of holes) {
      const [left, right] = ["-400px", "calc(100% + 400px)"];
      const box = (from: string, to: string) =>
        `${left} ${from},${right} ${from},${right} ${to},${left} ${to},${left} ${from}`;
      const outer = box("-40px", "calc(100% + 40px)");
      const inner = found.map(([from, to]) => box(px(from), px(to)));
      element.style.clipPath = `polygon(evenodd,${[outer, ...inner].join()})`;
    }
    this.clipped = new Set(holes.keys());
  }

  /** Draws the sheets, with what's at the top and the foot of each. */
  dress(total: number) {
    const { sheets, leaves } = this;
    while (sheets.childNodes.length > leaves.length) sheets.lastChild!.remove();
    this.signs.length = Math.min(this.signs.length, leaves.length);
    const fresh: HTMLElement[] = [];
    leaves.forEach((leaf, at) => {
      const known = sheets.children[at] as HTMLElement | undefined;
      const sheet = known ?? sheets.appendChild(create("div", "word-sheet"));
      sheet.style.top = px(leaf.at);
      sheet.style.height = px(leaf.height);
      const { section, kind, number, notes, height } = leaf;
      const sign = [section, kind, number, notes, total, height].join(" ");
      if (this.signs[at] === sign) return;
      this.signs[at] = sign;
      const inside = leaves.filter((one) => one.section === section).length;
      sheet.replaceChildren(...furnish(this.pages, leaf, { total, inside }));
      fresh.push(sheet);
    });
    for (const sheet of fresh)
      settleTabs(sheet, (this.pages.model.tab ?? 36) * PT, this.pages.scale);
    const foot = this.after.childNodes.length ? this.tall : 0;
    this.text.style.minHeight = foot
      ? ""
      : px(this.tall - this.lead - (leaves.at(-1)?.bottom ?? 0));
  }

  /** Has it all drawn again around the text. */
  forget() {
    this.signs = [];
    this.asked = new WeakMap();
    this.usual = new WeakMap();
    this.whole();
  }

  /** The text has been put back as it was some time ago, and is laid as it was then: what's
   * known of how it lies is brought in line with that. */
  again() {
    this.push([]);
    for (const rows of this.text.querySelectorAll<HTMLElement>("[data-cut]"))
      this.cuts.set(rows, []);
    this.cut(new Map());
    for (const element of this.text.querySelectorAll<HTMLElement>(
      "[style*=clip-path]",
    ))
      this.clipped.add(element);
    this.asked = new WeakMap();
    this.held = new WeakMap();
  }

  /** Puts together what pages part, so that all of it can be measured as it is by itself. */
  private whole() {
    this.runs.gather();
    this.runs.flat();
    this.push([]);
    this.cut(new Map());
  }

  /** Back to one text without pages. */
  flat() {
    const { element, text } = this;
    for (const one of [element, text]) one.removeAttribute("style");
    for (const layer of [this.sheets, this.under, this.over])
      layer.replaceChildren();
    this.whole();
    this.heads.replaceChildren();
    this.boxes.clear();
    this.signs = [];
    this.bare = [];
    this.leaves = [];
    this.clip([], []);
    // What went on in columns on the next page comes back.
    const own = selected(text);
    for (const box of text.querySelectorAll<HTMLElement>(".word-columns")) {
      box.querySelector(":scope > .word-gaps")?.remove();
      const before = this.runs.before(box);
      if (box.dataset.goes === undefined || !before) {
        box.style.height = "";
        delete box.dataset.full;
        continue;
      }
      const last = inColumns(before).at(-1);
      const [first, ...rest] = inColumns(box);
      if (first?.dataset.rest !== undefined && last) rejoin(last, first);
      else if (first) before.append(first);
      before.append(...rest);
      box.remove();
    }
    own?.();
  }
}

/** What a plan says, to know it again. */
const signOf = ({ blocks, pushes, tops }: Plan, cuts: Map<Element, Cut[]>) =>
  [
    ...tops,
    ...blocks.flatMap(({ side, top, end }) => [side, top, end]),
    ...pushes.flatMap(({ from, to }) => [from, to]),
    ...[...cuts.values()].flat().flatMap(({ piece, after }) => [piece, after]),
  ]
    .map((one) => (typeof one === "number" ? Math.round(one) : one))
    .join(" ");

let parting = 0;

/** Puts what goes on from a paragraph back in it. */
function rejoin(one: HTMLElement, rest: HTMLElement) {
  joined(one, rest);
  const { parted: further } = rest.dataset;
  if (further) one.dataset.parted = further;
  else delete one.dataset.parted;
  rest.remove();
}

/** What's in a box of columns, without what keeps its words off something. */
const inColumns = (box: HTMLElement) =>
  ([...box.children] as HTMLElement[]).filter(
    (one) => !one.classList.contains("word-gaps"),
  );

/** Where the pieces of a row end and go on, from its top. */
function gapsOf(pieces: Cut[]): Gap[] {
  let y = 0;
  return pieces.map(({ piece, after }) => {
    const from = y + piece;
    y = from + after;
    return [from, y];
  });
}

/** The notes at the foot of a page: those of the lines from its start to where the next begins. */
function notesOn(atoms: Measured[], sheet: Sheet, next?: Sheet) {
  const last = next ? next.atom + (next.line ? 1 : 0) : atoms.length;
  return atoms.slice(sheet.atom, last).flatMap((one, offset) =>
    one.notes
      .filter(({ line }) => {
        const begun = offset > 0 || line >= sheet.line;
        return (
          begun &&
          (!next || sheet.atom + offset < next.atom || line < next.line)
        );
      })
      .map(({ index }) => index),
  );
}
