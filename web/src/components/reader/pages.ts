import type { WordModel, WordSection } from "@/lib/files";
import { stand, unstand } from "./beside";
import { Flow, GAP, type Leaf } from "./flow";
import { forgetLines } from "./lines";
import { counted, says } from "./lists";
import { cellAround, Looks } from "./looks";
import { roomIn } from "./tables";
import { PT, settleTabs, unsettleTabs } from "./tabs";
import { drawBlocks, drawInside, type Kit } from "./word";

/** A Word document on its pages. Its text stays one flow that can be typed into from the first
 * page to the last: what parts it are floats that lie beside it, outside what's typed, as wide
 * as the page and as high as from the foot of one page's text to the top of the next. Lines go
 * around them as they'd go around a picture. The sheets, with what's at their top and foot, lie
 * under the text, and what floats over it lies above.
 *
 * Laying it out is a matter of a few rounds (flow.ts): the paragraphs are measured where they
 * stand, put on pages (divide.ts), and moved there, which may make some of them longer. */

const create = (tag: string, name = "") => {
  const element = document.createElement(tag);
  if (name) element.className = name;
  return element;
};
const px = (value: number) => `${+value.toFixed(2)}px`;
/** Room for a line, in points. */
const LINE = 24;
/** So much of a screen a picture can have that's smaller than that on its page (word.css). */
const LARGE = 0.6;

type Part = {
  head: HTMLElement;
  foot: HTMLElement;
  top: number;
  bottom: number;
  /** How much of the lower margin has nothing in it. */
  spare: number;
};

export class Pages {
  readonly paper = create("div", "word-paper");
  /** How large the whole is at full size, and how many pages there are. */
  width = 0;
  height = 0;
  count = 0;
  /** How much of its size it's shown at. */
  scale = 1;
  /** Without pages, as wide as the screen. */
  reflow = false;
  /** How it was laid last. */
  private laid: "pages" | "text" | "" = "";
  readonly kit: Kit;
  /** What its paragraphs look like while they're typed into. */
  readonly looks: Looks;
  readonly sections: WordSection[];
  private flows: Flow[] = [];
  private parts = new Map<string, Part>();
  private noted: HTMLElement[] = [];
  private noteHeights: number[] = [];
  private measure = create("div", "word-measure");

  constructor(
    readonly model: WordModel,
    picture: (part: string) => string,
  ) {
    const { adds, people } = model;
    this.kit = {
      picture,
      things: new Map(),
      kept: new Map(),
      grids: new Map(),
      adds,
      people,
    };
    this.looks = new Looks(model, this.kit);
    this.sections = model.sections ?? [
      { to: model.blocks.length, page: model.page },
    ];
    this.draw();
  }

  /** How wide the text is where something stands, in points. */
  roomAt(one: HTMLElement) {
    const { page, columns } = this.sections[Number(one.dataset.section ?? 0)]!;
    return columns?.[0]?.[0] ?? page.width - page.left - page.right;
  }

  /** How wide a table can be where it stands, in points. */
  roomOf(table: HTMLElement) {
    const cell = cellAround(table);
    const from = parseFloat(table.style.getPropertyValue("--from")) || 0;
    return ((cell && roomIn(cell)) || this.roomAt(table)) - from;
  }

  /** How wide and how high something can be among the words of a paragraph, in points. */
  roomFor(p: HTMLElement): [number, number] {
    const { page } = this.sections[Number(p.dataset.section ?? 0)]!;
    const cell = cellAround(p);
    const { left, right = 0 } = this.looks.of(p);
    const own = Math.max(0, left) + Math.max(0, right);
    const wide = ((cell && roomIn(cell)) || this.roomAt(p)) - own;
    // Under it there's still the lower part of its line.
    const high = page.height - page.top - page.bottom - LINE;
    return [Math.max(LINE, wide), Math.max(LINE, high)];
  }

  /** The parts of the text that can be typed into: one, unless some pages have another size. */
  get texts() {
    return this.flows.map((flow) => flow.text);
  }

  private draw() {
    this.kit.grid = this.sections[0]!.grid;
    const elements = drawBlocks(this.model.blocks, this.kit);
    let from = 0;
    this.sections.forEach((section, index) => {
      const { width, height } = section.page;
      let flow = this.flows.at(-1);
      if (!flow || flow.width !== width * PT || flow.height !== height * PT) {
        flow = new Flow(this, width * PT, height * PT);
        this.flows.push(flow);
      }
      flow.add(index, elements.slice(from, section.to));
      from = section.to;
    });
    if (this.model.ground)
      this.paper.style.setProperty("--paper", this.model.ground);
    this.measure.setAttribute("aria-hidden", "true");
    this.width = Math.max(...this.flows.map((flow) => flow.width));
    this.paper.append(...this.flows.map((flow) => flow.element), this.measure);
  }

  /** Has everything measured again: its letters look or are others now. */
  forget() {
    unsettleTabs();
    forgetLines();
    this.parts.clear();
    this.noted = [];
    this.noteHeights = [];
    for (const flow of this.flows) flow.forget();
  }

  /** After it's in the page, and whenever its words or its size have changed. */
  lay() {
    const now = this.reflow ? "text" : "pages";
    this.paper.toggleAttribute("data-reflow", this.reflow);
    if (this.laid && this.laid !== now) {
      this.unroll();
      this.forget();
    }
    this.laid = now;
    if (this.reflow) return this.flat();
    this.paper.style.width = px(this.width);
    for (const flow of this.flows) flow.widen();
    this.settle();
    this.readNotes();
    let number = 1;
    let height = 0;
    let count = 0;
    for (const flow of this.flows) {
      flow.element.style.top = px(height);
      flow.element.style.left = px((this.width - flow.width) / 2);
      number = flow.lay(number);
      height += flow.tall + GAP;
      count += flow.leaves.length;
    }
    this.height = height - GAP;
    this.count = count;
    this.paper.style.height = px(this.height);
    for (const flow of this.flows) flow.dress(count);
  }

  /** Words have been typed, or something was done `again`: its paragraphs look as they should where
   * they stand now, and its notes are numbered as their signs come. Says whether anything may have
   * come or gone. */
  reconcile(again = false) {
    this.looks.hang(this.texts);
    if (!this.looks.settle(this.texts, again)) return false;
    const { notes = [], counting } = this.model;
    const counts = { foot: 0, end: 0 };
    for (const mark of this.texts.flatMap((text) => [
      ...text.querySelectorAll<HTMLElement>("[data-note]"),
    ])) {
      const index = Number(mark.dataset.note);
      const note = notes[index];
      if (!note?.mark) continue; // One that has a sign of its own.
      const kind = note.end ? "end" : "foot";
      const sign = counted(++counts[kind], counting?.[kind]);
      const own = this.noted[index]?.querySelector("[data-noted]");
      for (const one of own ? [mark, own] : [mark])
        if (one.textContent !== sign) says(one, sign);
    }
    return true;
  }

  /** Its words have been put back as they were some time ago: maybe the other way, too. */
  again() {
    if (!this.reflow) this.unroll();
    for (const flow of this.flows) flow.again();
  }

  /** Takes from the text what only stands in it on a phone. */
  private unroll() {
    for (const mark of this.kit.things.keys()) unstand(mark);
    for (const thing of this.among()) thing.style.zoom = "";
    for (const box of this.paper.querySelectorAll(".word-scroll"))
      box.replaceWith(...box.childNodes);
  }

  /** On a phone: one text as wide as the screen, with what floats standing in it. */
  private flat() {
    this.paper.style.width = this.paper.style.height = "";
    for (const flow of this.flows) flow.flat();
    this.boxed();
    const width = this.flows[0]!.text.clientWidth;
    const { page } = this.sections[0]!;
    const text = page.width - page.left - page.right;
    this.paper.style.setProperty("--text-wide", String(text));
    for (const [mark, thing] of this.kit.things)
      stand(mark, thing, this.kit, width);
    for (const thing of this.among()) {
      thing.style.zoom = "";
      const wide = thing.offsetWidth;
      // Beside the others it's as large as on a page, as far as something can be seen in it.
      const share = Math.max(LARGE, wide / PT / text);
      const most =
        width * (thing.closest(".word-cell") ? 1 : Math.min(1, share));
      if (wide > most) thing.style.zoom = String(most / wide);
    }
    if (!this.noted.length && this.model.notes?.length) this.readNotes(false);
    this.tabs(this.paper, 1);
  }

  /** Tables are moved sideways by themselves, and a caret in one stays there. */
  private boxed() {
    const tables = this.paper.querySelectorAll(
      ":is(.word-run, .word-columns) > .word-table",
    );
    if (!tables.length) return;
    const selection = getSelection()!;
    const { anchorNode: from, focusNode: to } = selection;
    const [start, end] = [selection.anchorOffset, selection.focusOffset];
    for (const table of tables) {
      const box = create("div", "word-scroll");
      table.replaceWith(box);
      box.append(table);
    }
    if (from && to && this.paper.contains(from) && this.paper.contains(to))
      selection.setBaseAndExtent(from, start, to, end);
  }

  /** Drawings that stand among the words. */
  private among() {
    const all = this.paper.querySelectorAll<HTMLElement>(
      ".word-page .word-thing",
    );
    return [...all].filter((one) => !one.closest(".word-anchor"));
  }

  /** Makes the tabs in something as wide as they should be. */
  tabs(root: ParentNode, scale = this.scale) {
    settleTabs(root, (this.model.tab ?? 36) * PT, scale, !this.reflow);
  }

  /** Tables that say nothing of their columns take them from their words, and tabs go to their
   * stops. */
  private settle() {
    for (const table of this.paper.querySelectorAll<HTMLElement>(
      ".word-table[data-auto]",
    )) {
      const rows = [...table.querySelectorAll<HTMLElement>(":scope > * > tr")];
      const most = Math.max(0, ...rows.map((row) => row.children.length));
      const widest = rows.find((row) => row.children.length === most);
      const widths = [...(widest?.children ?? [])].map((cell) =>
        Math.ceil(cell.getBoundingClientRect().width / this.scale),
      );
      if (!widths.length || widths.includes(0)) continue;
      const whole = widths.reduce((sum, width) => sum + width, 0);
      table.style.setProperty("--columns", widths.map(px).join(" "));
      table.style.setProperty("--wide", px(whole));
      delete table.dataset.auto;
    }
    this.tabs(this.paper);
  }

  /** The notes, drawn once and measured, to know what they take of a page's foot. Those for the
   * end of the document go on after its last words. */
  private readNotes(measured = true) {
    const { notes = [] } = this.model;
    if (!notes.length) return;
    if (this.noted.length && measured === !!this.noteHeights.length) return;
    this.noted = notes.map((note) => {
      const box = create("div", "word-note");
      box.append(...drawInside(note.blocks, this.kit));
      return box;
    });
    const last = this.flows.at(-1)!;
    const ends = create("div", "word-ends");
    if (measured) {
      this.measure.style.width = px(this.flows[0]!.room);
      this.measure.replaceChildren(...this.noted);
      this.tabs(this.measure);
      this.noteHeights = this.noted.map(
        (box) => box.getBoundingClientRect().height / this.scale,
      );
    }
    ends.append(...this.noted.filter((_, at) => !measured || notes[at]!.end));
    last.after.replaceChildren(...(ends.childNodes.length ? [ends] : []));
  }

  noteHeight(index: number) {
    return this.model.notes?.[index]?.end ? 0 : (this.noteHeights[index] ?? 0);
  }

  noteBox(index: number) {
    return this.noted[index]!.cloneNode(true) as HTMLElement;
  }

  /** The header and footer of a kind of page, and how far down its text begins with them. */
  part(section: number, kind: Leaf["kind"]): Part {
    const { page, head = {}, foot = {} } = this.sections[section]!;
    const key = [section, kind].join(" ");
    const known = this.parts.get(key);
    if (known) return known;
    const width = (page.width - page.left - page.right) * PT;
    const [top, bottom] = [head, foot].map((names, at) => {
      const name = names[kind] ?? (kind === "even" ? names.default : "");
      const box = create("div", at ? "word-foot" : "word-head");
      box.style.left = px(page.left * PT);
      box.style.width = px(width);
      const blocks = name ? this.model.parts?.[name] : undefined;
      if (blocks) box.append(...drawInside(blocks, this.kit));
      box.querySelectorAll<HTMLElement>(":scope > [data-frame]").forEach(aside);
      return box;
    });
    this.measure.style.width = px(this.flows[0]!.width);
    this.measure.replaceChildren(top!, bottom!);
    this.tabs(this.measure);
    const high = (box: HTMLElement) =>
      box.childNodes.length
        ? box.getBoundingClientRect().height / this.scale
        : 0;
    const [above, below] = [high(top!), high(bottom!)];
    const start = (page.header ?? 36) * PT;
    const end = (page.footer ?? 36) * PT;
    top!.style.top = px(start);
    bottom!.style.bottom = px(end);
    const part = {
      head: top!,
      foot: bottom!,
      // The text begins under a header that's higher than the margin.
      top: Math.max(page.top * PT, above ? start + above : 0),
      bottom: Math.max(page.bottom * PT, below ? end + below : 0),
      spare: Math.max(0, page.bottom * PT - (below ? end + below + 4 : 24)),
    };
    this.parts.set(key, part);
    return part;
  }

  /** The page at a height, counted from one. */
  at(y: number) {
    let before = 0;
    let found = 1;
    for (const flow of this.flows) {
      const top = parseFloat(flow.element.style.top) || 0;
      flow.leaves.forEach((leaf, index) => {
        if (top + leaf.at <= y) found = before + index + 1;
      });
      before += flow.leaves.length;
    }
    return found;
  }

  /** How far down a page begins. */
  top(number: number) {
    let left = number - 1;
    for (const flow of this.flows) {
      const leaf = flow.leaves[left];
      if (leaf) return (parseFloat(flow.element.style.top) || 0) + leaf.at;
      left -= flow.leaves.length;
    }
    return 0;
  }
}

/** In a header or a footer what's in a box of its own, like the number of the page, stands at
 * one side of it or in the middle. */
function aside(box: HTMLElement) {
  const { side_x, x = 0, y = 0 } = JSON.parse(box.dataset.frame!);
  const { style } = box;
  if (side_x === "center") {
    style.left = "50%";
    style.transform = "translateX(-50%)";
  } else if (side_x === "right" || side_x === "outside") style.right = "0";
  else style.left = `${x}pt`;
  if (y) style.marginTop = `${y}pt`;
}
