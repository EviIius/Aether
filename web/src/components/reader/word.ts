import type {
  Look,
  WordBlock,
  WordCell,
  WordLine,
  WordParagraph,
  WordRow,
  WordRun,
  WordTable,
  WordThing,
} from "@/lib/files";
import { fontStack, lineOf } from "./fonts";
import { drawMath } from "./equations";
import { drawRuns, lastLine, type Inks } from "./paragraphs";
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
};

/** Paragraphs that look like boxes and are longer than this go over page ends like others. */
const LONG = 900;
/** How wide cells are at least where there are no pages. */
const NARROW = 80;
/** Rows joined by cells over several of them stay together, up to so many. */
const JOINED = 14;

const pt = (value: number) => `${+value.toFixed(2)}pt`;
/** The same for the size of letters, which can be made larger where there are no pages. */
const letters = (size: number) => `calc(var(--letters, 1) * ${pt(size)})`;

const create = (tag: string, name = "") => {
  const element = document.createElement(tag);
  if (name) element.className = name;
  return element;
};

/** What stands one under another. The room between two paragraphs is the larger of what the one
 * wants under it and the other over it, or both, in documents of an older kind. */
export function drawBlocks(blocks: WordBlock[], kit: Kit): HTMLElement[] {
  let after = 0;
  return blocks.map((block) => {
    if (block.type === "table") {
      const table = drawTable(block, block.at ? 0 : after, kit);
      if (!block.at) after = 0;
      return table;
    }
    const { before } = block;
    const above = kit.adds ? after + before : Math.max(after, before);
    if (!block.frame) after = block.after;
    const p = drawParagraph(block, above, kit);
    if (above !== before) p.dataset.over = String(before);
    return p;
  });
}

/** In a box of their own the room under the last one counts too. */
export function drawInside(blocks: WordBlock[], kit: Kit): HTMLElement[] {
  const drawn = drawBlocks(blocks, kit);
  const last = blocks.at(-1);
  if (last?.type === "p" && last.after)
    drawn.at(-1)!.style.marginBottom = pt(last.after);
  return drawn;
}

/* Paragraphs. */

function drawParagraph(
  block: WordParagraph,
  above: number,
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
  indent(p, block, above);
  if (block.marker) sign(p, block);
  p.append(drawRuns(block.runs, kit.picture, 1, inks));
  lastLine(p, block.runs);
  // As the page numbers in a list of contents, beyond where its words end.
  if (block.tabs?.at(-1)?.[1] === "right") setApart(p);
  if (turns) p.querySelector<HTMLElement>("[data-break]")!.hidden = true;
  for (const thing of block.things ?? []) {
    const mark = create("span", "word-anchor");
    mark.contentEditable = "false";
    kit.things.set(mark, thing);
    p.prepend(mark);
  }
  if (block.frame) {
    dataset.frame = JSON.stringify(block.frame);
    if (block.frame.w) style.width = pt(block.frame.w);
  }
  return p;
}

/** The letters of a paragraph and the height of its lines, and what a run does that's unlike
 * them. A line is as high as the largest letters on it: where all are smaller than the
 * paragraph's own, those don't count. */
function write(p: HTMLElement, block: WordParagraph, kit: Kit): Inks {
  const { style } = p;
  const { look } = block;
  const own = look.size ?? 11;
  const sizes = block.runs
    .filter((run) => run.text && run.text.trim())
    .map((run) => run.size ?? own);
  const size = sizes.length ? Math.min(...sizes, own) : own;
  style.fontSize = letters(size);
  if (look.font) style.fontFamily = fontStack(look.font);
  if (look.color) style.color = look.color;
  if (look.b) style.fontWeight = "700";
  if (look.i) style.fontStyle = "italic";
  if (look.caps === "all") style.textTransform = "uppercase";
  if (look.caps === "small") style.fontVariantCaps = "small-caps";
  if (look.spacing) style.letterSpacing = pt(look.spacing);
  const high = (run: Look) => {
    let natural = lineOf(run.font ?? look.font);
    const least = block.leading ?? 0;
    const points = run.size ?? own;
    if (kit.grid && !block.free && !block.exact)
      natural =
        (Math.ceil((points * natural) / kit.grid - 0.01) * kit.grid) / points;
    natural *= block.line;
    return block.exact || points * natural < least
      ? letters(least)
      : String(+natural.toFixed(4));
  };
  style.lineHeight = high({ size });
  const inks: Inks = {
    other: (run) => other(run, kit, inks),
    dress: (span, run) => {
      if (size !== own || run.size !== undefined)
        span.style.fontSize = letters(run.size ?? own);
      const plain = run.font === undefined && !block.leading;
      if (!plain && !block.exact) span.style.lineHeight = high(run);
      if (run.remark === undefined) return;
      span.classList.add("word-remark");
      span.dataset.remark = String(run.remark);
    },
  };
  return inks;
}

/** Some of a paragraph's runs, as it has them. */
export function drawAgain(
  runs: WordRun[],
  block: WordParagraph | undefined,
  kit: Kit,
): DocumentFragment {
  const inks = block && write(create("p"), block, kit);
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
  if (run.field || run.note !== undefined || run.stop) {
    // As its letters look, with a name to find it by.
    const { field, note, stop, leader, ...plain } = run;
    const box = create("span");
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
  drawThing(thing, kit.picture, (blocks) => drawInside(blocks, kit));

/** Where a paragraph stands between the margins. One with a ground or a border is a box: its
 * lines are outside the words, by the room it asks for. */
function indent(p: HTMLElement, block: WordParagraph, above: number) {
  const { style } = p;
  const { lines = {}, fill, left, first, right = 0 } = block;
  const sides = ["top", "right", "bottom", "left"] as const;
  const boxed = fill || sides.some((side) => lines[side]);
  if (first) style.setProperty("--first", pt(first));
  if (!boxed) {
    // Words may begin and end beyond the margins too.
    if (left) style.setProperty(left > 0 ? "--left" : "--start", pt(left));
    if (right) style.setProperty(right > 0 ? "--right" : "--end", pt(right));
    if (above) style.marginTop = pt(above);
    return;
  }
  p.dataset.box = "";
  const words = block.runs.reduce(
    (sum, run) => sum + (run.text ?? "").length,
    0,
  );
  if (words <= LONG && !block.alone) p.dataset.whole = "";
  const inward = Math.min(0, first);
  const reach = (line?: WordLine) => (line ? line.w + (line.space ?? 0) : 0);
  if (inward) style.setProperty("--left", pt(-inward));
  const start = left + inward - reach(lines.left);
  const end = right - reach(lines.right);
  if (start) style.setProperty("--start", pt(start));
  if (end) style.setProperty("--end", pt(end));
  for (const side of sides) {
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
  if (block.joined) style.paddingTop = pt(above + (lines.top?.space ?? 0));
  else style.marginTop = pt(above);
}

/** A border as a page writes it. */
export function stroke({ w, color, style = "solid" }: WordLine) {
  // Two lines need room for the one between them.
  const wide = style === "double" ? Math.max(w, 2.25) : Math.max(w, 0.5);
  return `${pt(wide)} ${style} ${color}`;
}

/** The sign of a list, in front of its words. */
function sign(
  p: HTMLElement,
  { marker, sign: look = {}, first }: WordParagraph,
) {
  const { style, dataset } = p;
  dataset.marker = marker;
  const gap = look.gap ?? Math.max(0, -first);
  for (const [name, value] of [
    ["gap", gap && pt(gap)],
    ["color", look.color],
    ["size", look.size && letters(look.size)],
    ["font", look.font && fontStack(look.font)],
    ["weight", look.b !== undefined && (look.b ? "700" : "400")],
    ["style", look.i !== undefined && (look.i ? "italic" : "normal")],
    ["caps", look.caps === "all" && "uppercase"],
  ] as const)
    // Said each time: a text box in this paragraph may hold one with a sign of its own.
    style.setProperty(`--mark-${name}`, value || "initial");
  if (look.gap === 0) dataset.marker = `${marker} `;
  if (!look.side) return;
  // It ends where others begin, or stands around that.
  dataset.side = look.side;
  dataset.marker = `\u200e${marker}\u200e`;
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
  if (cell.turned)
    style.writingMode = cell.turned < 0 ? "sideways-lr" : "vertical-rl";
  if (row.exact) dataset.exact = "";
  const first = cell.blocks.find((block) => block.type === "p");
  if (first?.id) dataset.first = first.id;
  box.append(...drawInside(cell.blocks, kit));
  return box;
}
