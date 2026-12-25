import type {
  Look,
  WordBlock,
  WordCell,
  WordLine,
  WordParagraph,
  WordRow,
  WordRun,
  WordShape,
  WordTable,
  WordThing,
} from "@/lib/files";
import { fontStack, lineOf } from "./fonts";
import { drawMath } from "./equations";
import { among, type Among } from "./neighbours";
import { drawRuns, lastLine, lengthOf, PLAIN, type Inks } from "./paragraphs";
import { drawThing } from "./slide";
import { setApart } from "./tabs";

/** A Word document as the page shows it, from what the server read of it (word_model.py):
 * paragraphs and tables with their whole look. Where its pages end is worked out afterwards
 * (pages.ts), so everything here stands in one flow, whatever page it lands on. */

export type Kit = {
  picture: (part: string) => string;
  /** Floating things by the element that marks where they belong. */
  things: Map<Element, WordThing>;
  /** How far apart the lines of its pages are, where they're ruled. */
  grid?: number;
  /** The room under a paragraph and that over the next both count. */
  adds?: boolean;
  /** Who commented or changed something. */
  people?: string[];
  /** What's kept as it is among the words, by its name. */
  kept: Map<string, WordRun>;
};

/** Paragraphs that look like boxes and are longer than this go over page ends like others. */
const LONG = 900;
/** How wide cells are at least where there are no pages. */
const NARROW = 80;
/** Rows joined by cells over several of them stay together, up to so many. */
const JOINED = 14;

/** A paragraph's look, whatever its words. */
export type Block = WordShape & Pick<WordParagraph, "sign">;

const pt = (value: number) => `${+value.toFixed(2)}pt`;
/** The same for the size of letters, which can be made larger where there are no pages. */
export const letters = (size: number) =>
  `calc(var(--letters, 1) * ${pt(size)})`;

const create = (tag: string, name = "") => {
  const element = document.createElement(tag);
  if (name) element.className = name;
  return element;
};

/** What stands one under another. In a box of their own (`inside`), the room under the last one
 * counts too. */
export function drawBlocks(
  blocks: WordBlock[],
  kit: Kit,
  { inside, cell }: { inside?: boolean; cell?: boolean } = {},
): HTMLElement[] {
  const settled = among(
    blocks.map((block) =>
      block.type === "table" ? { type: "table", apart: !!block.at } : block,
    ),
    { adds: kit.adds, cell },
  );
  return blocks.map((block, at) => {
    const own = settled[at]!;
    if (block.type === "table") return drawTable(block, own.above, kit);
    const p = drawParagraph(block, own, kit);
    if (inside && at === blocks.length - 1) p.style.marginBottom = under(own);
    return p;
  });
}

export const under = ({ after }: Among) => (after ? pt(after) : "");

export const drawInside = (blocks: WordBlock[], kit: Kit, cell = false) =>
  drawBlocks(blocks, kit, { inside: true, cell });

/* Paragraphs. */

export function drawParagraph(
  block: WordParagraph,
  own: Among,
  kit: Kit,
): HTMLElement {
  // Only those of the document itself are `p`: they're what is read back.
  const p = create(block.id ? "p" : "div", block.id ? "" : "word-par");
  const { style, dataset } = p;
  if (block.id) dataset.id = block.id;
  if (block.heading) dataset.heading = String(block.heading);
  if (block.locked && block.id) {
    p.contentEditable = "false";
    dataset.locked = "yes";
    p.title = "Aether can't change this part: edit it in Word.";
  }
  if (block.gone) dataset.gone = "";
  if (block.rtl) p.dir = "rtl";
  if (block.align) style.textAlign = block.align;
  // One that starts with a page break begins the next page, sign and all. One that has nothing
  // else ends the page it's on.
  const words = block.runs.map((run) => run.text ?? "").join("");
  const turns = /^\f+[^\f]/.test(words);
  const keep = (["keep", "whole", "fresh", "alone"] as const).filter(
    (name) => block[name],
  );
  if (keep.length) dataset.keep = keep.join(" ");
  if (block.tabs)
    dataset.tabs = block.tabs.map((tab) => tab.join(" ")).join("|");
  const inks = write(p, block, kit);
  indent(p, block, own, words.length);
  if (block.marker) sign(p, block);
  p.append(drawRuns(block.runs, kit.picture, 1, inks));
  const above = lifted(block.look);
  if (words || block.locked || !Object.keys(above).length)
    lastLine(p, block.runs);
  else p.append(emptyLine({ ...above, as: PLAIN }, inks, kit));
  // As the page numbers in a list of contents, beyond where its words end.
  if (block.tabs?.at(-1)?.[1] === "right") setApart(p);
  if (turns) p.querySelector<HTMLElement>("[data-break]")!.hidden = true;
  for (const thing of block.things ?? []) {
    const mark = create("span", "word-anchor");
    mark.contentEditable = "false";
    // Whichever paragraph it's in later, it's known where it was.
    if (block.id) mark.dataset.of = block.id;
    kit.things.set(mark, thing);
    p.prepend(mark);
  }
  if (block.frame) {
    dataset.frame = JSON.stringify(block.frame);
    if (block.frame.w) style.width = pt(block.frame.w);
  }
  return p;
}

/** Of how a paragraph's letters look, what a page can only say of the letters themselves. */
export const lifted = ({ va, hl, raised, u, s }: Look): Look =>
  Object.fromEntries(
    Object.entries({ va, hl, raised, u, s }).filter(([, value]) => value),
  );

/** A line that has no words yet: what's typed there will look like this. */
export function emptyLine(run: WordRun, inks: Inks, kit: Kit) {
  const line = drawRuns([{ ...run, text: "x" }], kit.picture, 1, inks);
  const walk = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
  (walk.nextNode() as Text).replaceWith(document.createElement("br"));
  return line;
}

/** How small the letters of a paragraph are for the height of its lines, among all sizes there are
 * in it. */
export const sizeOf = (sizes: number[], own: number) => Math.min(...sizes, own);

/** The font of a paragraph's lines, among those there are in it: its own only counts where some
 * of its letters have it. */
export const fontOf = (fonts: (string | undefined)[], own?: string) =>
  fonts.every((font) => font === fonts[0]) ? (fonts[0] ?? own) : own;

/** The letters of a paragraph and the height of its lines, and what a run does that's unlike
 * them. A line is as high as the letters on it: where all are smaller than the paragraph's own,
 * or of another font, those don't count. */
function write(p: HTMLElement, block: WordParagraph, kit: Kit): Inks {
  const { style } = p;
  const { look } = block;
  const own = look.size ?? 11;
  const words = flat(block.runs).filter((run) => run.text?.trim());
  const size = sizeOf(
    words.map((run) => run.size ?? own),
    own,
  );
  const font = fontOf(
    words.map((run) => run.font ?? look.font),
    look.font,
  );
  style.fontSize = letters(size);
  if (font) style.fontFamily = fontStack(font);
  if (look.color) style.color = look.color;
  if (look.b) style.fontWeight = "700";
  if (look.i) style.fontStyle = "italic";
  if (look.caps === "all") style.textTransform = "uppercase";
  if (look.caps === "small") style.fontVariantCaps = "small-caps";
  if (look.spacing) style.letterSpacing = pt(look.spacing);
  const grid = block.free || block.exact ? 0 : kit.grid;
  const high = (run: Look) => {
    let natural = lineOf(run.font ?? look.font);
    const least = block.leading ?? 0;
    const points = run.size ?? own;
    if (grid)
      natural = (Math.ceil((points * natural) / grid - 0.01) * grid) / points;
    natural *= block.line;
    return block.exact || points * natural < least
      ? letters(least)
      : String(+natural.toFixed(4));
  };
  style.lineHeight = high({ size, font });
  let at = 0;
  const held: Inks = {
    other: (run) => other(run, kit, held),
    dress: (span, run) => {
      if (size !== own || run.size !== undefined)
        span.style.fontSize = letters(run.size ?? own);
      if (font !== look.font && run.font === undefined)
        span.style.fontFamily = fontStack(look.font);
      const plain =
        run.font === undefined &&
        !block.leading &&
        !(grid && (run.size ?? own) !== size);
      // Lines of a height that's said are never higher, whatever is on them.
      if (block.exact) span.style.lineHeight = "0";
      else if (!plain) span.style.lineHeight = high(run);
      if (run.remark === undefined) return;
      span.classList.add("word-remark");
      span.dataset.remark = String(run.remark);
    },
  };
  const inks: Inks = {
    other: (run) => {
      if (!run.kept) return other(run, kit, inks);
      at++;
      const box = create("span", "word-kept");
      box.contentEditable = "false";
      box.dataset.kept = run.kept;
      box.append(drawRuns(run.held ?? [], kit.picture, 1, held));
      return box;
    },
    dress: (span, run) => {
      // Which letters of the opened document it looks like, wherever its words go.
      const name = run.as ?? (block.id && !block.locked && `${block.id}:${at}`);
      if (name) span.dataset.run = name;
      if (run.set) span.dataset.set = JSON.stringify(run.set);
      at += lengthOf(run.text ?? "");
      held.dress(span, run);
    },
  };
  return inks;
}

/** Some runs with what's seen of what's kept among them. */
export const flat = (runs: WordRun[]) =>
  runs.flatMap((run) => run.held ?? [run]);

/** What a paragraph has to say to each of its runs. */
export const inksOf = (block: WordParagraph, kit: Kit) =>
  write(create("p"), block, kit);

/** Some of a paragraph's runs, as it has them. */
export function drawAgain(
  runs: WordRun[],
  block: WordParagraph | undefined,
  kit: Kit,
): DocumentFragment {
  const inks = block && inksOf(block, kit);
  return drawRuns(runs, kit.picture, 1, inks);
}

/** What stands among the words without being any. */
function other(run: WordRun, kit: Kit, inks: Inks): Node | null {
  if (run.turn) {
    const mark = create("span", "word-turn");
    mark.dataset.turn = "";
    return mark;
  }
  if (run.rule) {
    const line = create("span", "word-rule");
    const { h, color, w, share = 1 } = run.rule;
    line.contentEditable = "false";
    line.style.height = pt(h);
    line.style.width = w ? pt(w) : `${share * 100}%`;
    line.style.background = color;
    return line;
  }
  if (run.thing) {
    const box = create("span", "word-thing");
    box.contentEditable = "false";
    box.style.width = pt(run.thing.w);
    box.style.height = pt(run.thing.h);
    box.append(drawn(run.thing, kit));
    return box;
  }
  if (run.math) {
    const box = create("span", "word-math");
    box.contentEditable = "false";
    if (run.block) {
      box.dataset.block = "";
      box.style.textAlign = run.block;
    }
    const drawn = drawMath(run.math) as Element;
    if (run.block) drawn.setAttribute("display", "block");
    box.append(drawn);
    return box;
  }
  if (run.remark !== undefined && run.text === undefined) {
    // A comment about no words in particular.
    const mark = create("span", "word-remark word-aside");
    mark.contentEditable = "false";
    mark.dataset.remark = String(run.remark);
    return mark;
  }
  if (run.field || run.note !== undefined || run.noted || run.stop) {
    // As its letters look, with a name to find it by.
    const { field, note, noted, stop, leader, ...plain } = run;
    const box = create("span");
    if (noted) box.dataset.noted = "";
    if (field) box.dataset.field = field;
    if (note !== undefined) box.dataset.note = String(note);
    if (stop) {
      box.dataset.stop = stop;
      if (leader) box.dataset.leader = leader;
    }
    box.append(drawRuns([plain], kit.picture, 1, inks));
    return box;
  }
  if (run.new || run.gone) {
    const { new: fresh, gone: _, by, when, ...plain } = run;
    const box = create(fresh ? "ins" : "del", "word-tracked");
    if (by !== undefined) box.dataset.by = String(by % INKS);
    const who = by === undefined ? "" : (kit.people?.[by] ?? "");
    const what = fresh ? "Added" : "Removed";
    box.title = [who ? `${what} by ${who}` : what, day(when)]
      .filter(Boolean)
      .join(", ");
    box.append(drawRuns([plain], kit.picture, 1, inks));
    return box;
  }
  return null;
}

/** Those who changed or said something have so many colours between them. */
export const INKS = 6;

/** The day something was said or changed. Word gives the time where that was. */
export function day(when?: string) {
  const date = new Date(when ?? "");
  if (isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    ...{ month: "short", day: "numeric", year: "numeric", timeZone: "UTC" },
  } as Intl.DateTimeFormatOptions);
}

/** The shapes of something floating or standing in the text. */
export const drawn = (thing: WordThing, kit: Kit) =>
  drawThing(thing, kit.picture, (blocks) => drawInside(blocks, kit, true));

const SIDES = ["top", "right", "bottom", "left"] as const;

/** Whether a paragraph has a ground or a border. */
export const isBox = ({ fill }: Block, { lines }: Among) =>
  !!fill || SIDES.some((side) => lines[side]);

/** Where a paragraph stands between the margins, and how far from what's above it. One with a
 * ground or a border is a box: its lines are outside the words, by the room it asks for. */
export function indent(
  p: HTMLElement,
  block: Block,
  own: Among,
  length: number,
) {
  const { style } = p;
  const { above, before, joined, lines } = own;
  const { fill, left, first, right = 0 } = block;
  if (above !== before) p.dataset.over = String(before);
  if (first) style.setProperty("--first", pt(first));
  if (!isBox(block, own)) {
    // Words may begin and end beyond the margins too.
    if (left) style.setProperty(left > 0 ? "--left" : "--start", pt(left));
    if (right) style.setProperty(right > 0 ? "--right" : "--end", pt(right));
    if (above) style.marginTop = pt(above);
    return;
  }
  p.dataset.box = "";
  if (length <= LONG && !block.alone) p.dataset.whole = "";
  const inward = Math.min(0, first);
  const reach = (line?: WordLine) => (line ? line.w + (line.space ?? 0) : 0);
  if (inward) style.setProperty("--left", pt(-inward));
  const start = left + inward - reach(lines.left);
  const end = right - reach(lines.right);
  if (start) style.setProperty("--start", pt(start));
  if (end) style.setProperty("--end", pt(end));
  for (const side of SIDES) {
    const line = lines[side];
    if (!line) continue;
    style.setProperty(`border-${side}`, stroke(line));
    if (!line.space) continue;
    const across = side === "left" || side === "right";
    style.setProperty(
      across ? `--in-${side}` : `padding-${side}`,
      pt(line.space),
    );
  }
  if (fill) style.background = fill;
  if (!above) return;
  // The box goes on over the room between two that are one.
  if (joined) style.paddingTop = pt(above + (lines.top?.space ?? 0));
  else style.marginTop = pt(above);
}

/** A border as a page writes it. */
export function stroke({ w, color, style = "solid" }: WordLine) {
  // Two lines need room for the one between them.
  const wide = style === "double" ? Math.max(w, 2.25) : Math.max(w, 0.5);
  return `${pt(wide)} ${style} ${color}`;
}

/** The sign of a list, in front of its words: what it says, the side it ends at, and its look. The
 * words may all have another font or size than their paragraph says, and it has that. */
export function signed({
  marker,
  sign: look = {},
  first,
  look: { size, font },
}: Pick<Block, "marker" | "sign" | "first" | "look">) {
  const gap = look.gap ?? Math.max(0, -first);
  const { side } = look;
  const text = look.gap === 0 ? `${marker} ` : marker;
  return {
    // It ends where others begin, or stands around that.
    marker: side ? `\u200e${marker}\u200e` : text,
    side,
    look: [
      ["--mark-gap", gap && pt(gap)],
      ["--mark-color", look.color],
      ["--mark-size", letters(look.size ?? size ?? 11)],
      ["--mark-font", fontStack(look.font ?? font)],
      ["--mark-weight", look.b !== undefined && (look.b ? "700" : "400")],
      ["--mark-style", look.i !== undefined && (look.i ? "italic" : "normal")],
      ["--mark-caps", look.caps === "all" && "uppercase"],
    ].map(
      // Said each time: a text box in this paragraph may hold one with a sign of its own.
      ([name, value]) => [name as string, value || "initial"] as const,
    ),
  };
}

export function sign(p: HTMLElement, block: Parameters<typeof signed>[0]) {
  const { marker, side, look } = signed(block);
  p.dataset.marker = marker;
  if (side) p.dataset.side = side;
  else delete p.dataset.side;
  for (const [name, value] of look) p.style.setProperty(name, value);
}

/* Tables. */

/** A table's rows in pieces that a page end can come between. Each is a grid of its own on
 * pages, with the same columns; on a phone it's a table like any on the web. */
function drawTable(block: WordTable, above: number, kit: Kit): HTMLElement {
  const table = create("table", "word-table");
  const { widths } = block;
  if (above) table.style.marginTop = pt(above);
  if (block.at) table.dataset.frame = JSON.stringify(block.at);
  if (block.align) table.dataset.align = block.align;
  else if (block.left) table.style.setProperty("--from", pt(block.left));
  const whole = widths.reduce((sum, width) => sum + width, 0);
  if (whole > 0) {
    table.style.setProperty("--columns", widths.map(pt).join(" "));
    table.style.setProperty("--wide", pt(whole));
    // As text, on a phone: wider than the screen, if that's too little for so many cells.
    const most = Math.max(...block.rows.map((row) => row.cells.length));
    if (most > 3) table.style.setProperty("--least", `${most * NARROW}px`);
    const columns = document.createElement("colgroup");
    for (const width of widths) {
      const column = document.createElement("col");
      column.style.width = `${(width / whole) * 100}%`;
      columns.append(column);
    }
    table.append(columns);
  } else table.dataset.auto = "";
  const grounds = groundsOf(block.rows);
  let from = 0;
  for (const rows of pieces(block.rows)) {
    table.append(drawRows(rows, grounds.slice(from), kit));
    from += rows.length;
  }
  return table;
}

/** The colour behind each place of a table, by its row and its column. */
const groundsOf = (rows: WordRow[]) =>
  rows.map((row) => {
    const found: string[] = [];
    let column = row.from ?? 0;
    for (const { span, fill } of row.cells) {
      found.length = Math.max(found.length, column + span);
      found.fill(fill, column, column + span);
      column += span;
    }
    return found;
  });

/** The rows that belong together: those with a cell over several of them. */
function pieces(rows: WordRow[]): WordRow[][] {
  const found: WordRow[][] = [];
  let until = 0;
  rows.forEach((row, at) => {
    if (at < until && found.at(-1)!.length < JOINED) found.at(-1)!.push(row);
    else found.push([row]);
    for (const cell of row.cells)
      if (!cell.merged) until = Math.max(until, at + (cell.down ?? 1));
  });
  return found;
}

function drawRows(rows: WordRow[], grounds: string[][], kit: Kit): HTMLElement {
  const body = create("tbody", "word-rows");
  if (rows.some((row) => row.height))
    body.style.setProperty(
      "--rows",
      rows
        .map(({ height, exact }) =>
          !height ? "auto" : exact ? pt(height) : `minmax(${pt(height)}, auto)`,
        )
        .join(" "),
    );
  if (rows.some((row) => row.whole)) body.dataset.whole = "";
  if (rows.some((row) => row.header)) body.dataset.header = "";
  rows.forEach((row, at) => {
    const line = document.createElement("tr");
    if (row.height) line.style.height = pt(row.height);
    let column = row.from ?? 0;
    for (const cell of row.cells) {
      if (!cell.merged) {
        const down = Math.min(cell.down ?? 1, rows.length - at);
        const box = drawCell(cell, row, { column, at, down }, kit);
        // Between two that are coloured, no paper shines through where they meet.
        const beside = [
          grounds[at]![column + cell.span] && "0.7px 0",
          grounds[at + down]?.[column] && "0 0.7px",
        ].filter(Boolean);
        if (cell.fill && beside.length)
          box.style.boxShadow = beside
            .map((where) => `${where} ${cell.fill}`)
            .join(", ");
        line.append(box);
      }
      column += cell.span;
    }
    body.append(line);
  });
  return body;
}

function drawCell(
  cell: WordCell,
  row: WordRow,
  { column, at, down }: { column: number; at: number; down: number },
  kit: Kit,
) {
  const box = document.createElement(row.header ? "th" : "td");
  box.className = "word-cell";
  if (cell.span > 1) box.colSpan = cell.span;
  if (down > 1) box.rowSpan = down;
  const { style, dataset } = box;
  style.gridColumn = `${column + 1} / span ${cell.span}`;
  style.gridRow = `${at + 1} / span ${down}`;
  if (cell.fill) style.background = cell.fill;
  const [left, top, right, bottom] = cell.insets ?? [5.4, 0, 5.4, 0];
  style.padding = [top!, right!, bottom!, left!].map(pt).join(" ");
  for (const side of ["top", "right", "bottom", "left"] as const) {
    const line = cell.lines?.[side];
    if (!line) continue;
    style.setProperty(`--line-${side}`, stroke(line));
    style.setProperty(`--out-${side}`, pt(-Math.max(line.w, 0.5) / 2));
  }
  if (cell.anchor) dataset.anchor = cell.anchor;
  if (cell.under !== undefined) dataset.under = String(cell.under);
  if (cell.turned)
    style.writingMode = cell.turned < 0 ? "sideways-lr" : "vertical-rl";
  if (row.exact) dataset.exact = "";
  const first = cell.blocks.find((block) => block.type === "p");
  if (first?.id) dataset.first = first.id;
  box.append(...drawInside(cell.blocks, kit, true));
  return box;
}
