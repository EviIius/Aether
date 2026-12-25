import type { CellFrame, TableOp, WordRow, WordTable } from "@/lib/files";
import { isNew } from "./changes";
import { drawInside, stroke, type Kit } from "./word";

/** The tables of a Word document as the page shows them, and what's done to their rows and
 * columns. A row and a cell have their own names on the page ("t3.0.1", or "+7" for a new one,
 * which is like another), and all of their look, so that an undo brings it back with them. */

/** How wide cells are at least where there are no pages. */
const NARROW = 80;
/** Rows joined by cells over several of them stay together, up to so many. */
const JOINED = 14;

type Row = HTMLTableRowElement;
type Box = HTMLTableCellElement;

const pt = (value: number) => `${+value.toFixed(2)}pt`;

/* Drawing. */

export function drawTable(
  block: WordTable,
  above: number,
  kit: Kit,
): HTMLElement {
  const table = document.createElement("table");
  table.className = "word-table";
  const { id } = block;
  if (id) table.dataset.table = id;
  if (block.fixed) table.dataset.fixed = "";
  if (above) table.style.marginTop = pt(above);
  if (block.at) table.dataset.frame = JSON.stringify(block.at);
  if (block.align) table.dataset.align = block.align;
  else if (block.left) table.style.setProperty("--from", pt(block.left));
  const lines = block.rows.map((row, at) =>
    drawRow(row, id ? `${id}.${at}` : "", kit),
  );
  layRows(table, lines);
  widen(table, block.widths);
  if (id) kit.grids.set(id, JSON.stringify(rowsOf(table)));
  return table;
}

/** The cells of a table, by their names. What only goes on from the cell above isn't one. */
export const cellsOf = ({ id, rows }: WordTable) =>
  rows.flatMap((row, at) =>
    row.cells.flatMap((cell, column) =>
      cell.merged ? [] : [{ name: id && `${id}.${at}.${column}`, cell }],
    ),
  );

/** A row, with the cells that begin in it. */
function drawRow(row: WordRow, name: string, kit: Kit): Row {
  const line = document.createElement("tr");
  const { dataset } = line;
  if (name) dataset.row = name;
  if (row.height) {
    dataset.high = String(row.height);
    line.style.height = pt(row.height);
  }
  if (row.exact) dataset.exact = "";
  if (row.whole) dataset.whole = "";
  if (row.header) dataset.head = "";
  if (row.from) dataset.from = String(row.from);
  row.cells.forEach((cell, at) => {
    if (cell.merged) return;
    const box = document.createElement(row.header ? "th" : "td");
    box.className = "word-cell";
    if (name) box.dataset.cell = `${name}.${at}`;
    if (cell.span > 1) box.colSpan = cell.span;
    if (cell.down && cell.down > 1) box.rowSpan = cell.down;
    if (row.exact) box.dataset.exact = "";
    dress(box, cell);
    const first = cell.blocks.find((block) => block.type === "p");
    if (first?.id) box.dataset.first = first.id;
    box.append(...drawInside(cell.blocks, kit, true));
    line.append(box);
  });
  return line;
}

/** The look of a cell, whatever is in it. */
export function dress(box: HTMLElement, cell: CellFrame) {
  const { style, dataset } = box;
  style.background = cell.fill ?? "";
  const [left, top, right, bottom] = cell.insets ?? [5.4, 0, 5.4, 0];
  style.padding = [top!, right!, bottom!, left!].map(pt).join(" ");
  for (const side of ["top", "right", "bottom", "left"] as const) {
    const line = cell.lines?.[side];
    if (line) {
      style.setProperty(`--line-${side}`, stroke(line));
      style.setProperty(`--out-${side}`, pt(-Math.max(line.w, 0.5) / 2));
    } else {
      style.removeProperty(`--line-${side}`);
      style.removeProperty(`--out-${side}`);
    }
  }
  if (cell.anchor) dataset.anchor = cell.anchor;
  else delete dataset.anchor;
  if (cell.under === undefined) delete dataset.under;
  else dataset.under = String(cell.under);
  style.writingMode = !cell.turned
    ? ""
    : cell.turned < 0
      ? "sideways-lr"
      : "vertical-rl";
}

/** How wide the columns of a table are, in points: 0 where that's as their words want. */
export const widthsOf = (table: HTMLElement) =>
  table.style
    .getPropertyValue("--columns")
    .split(" ")
    .map((one) => parseFloat(one) * (one.endsWith("px") ? 0.75 : 1) || 0);

/** Makes the columns of a table so wide. Without any widths, they're as their words want. `said`
 * is for when that's another than the file has. */
export function widen(table: HTMLElement, asked: number[], said = false) {
  // A file has them in twentieths of a point: words would be parted elsewhere otherwise.
  const widths = said ? asked.map((one) => Math.round(one * 20) / 20) : asked;
  const whole = widths.reduce((sum, width) => sum + width, 0);
  table.querySelector(":scope > colgroup")?.remove();
  if (!whole) {
    table.dataset.auto = "";
    return spread(table);
  }
  delete table.dataset.auto;
  if (said) table.dataset.widths = widths.join(" ");
  table.style.setProperty("--columns", widths.map(pt).join(" "));
  table.style.setProperty("--wide", pt(whole));
  const columns = document.createElement("colgroup");
  for (const width of widths) {
    const column = document.createElement("col");
    column.style.width = `${(width / whole) * 100}%`;
    columns.append(column);
  }
  table.prepend(columns);
  spread(table);
}

/** As text, on a phone, a table is wider than the screen if that's too little for so many cells. */
function spread(table: HTMLElement) {
  const most = Math.max(0, ...linesOf(table).map((row) => row.cells.length));
  if (most > 3 && table.dataset.auto === undefined)
    table.style.setProperty("--least", `${most * NARROW}px`);
  else table.style.removeProperty("--least");
}

/** A cell, where it is in the table, and how many columns and rows it's over. */
export type Spot = {
  box: Box;
  row: number;
  column: number;
  span: number;
  down: number;
};

export const linesOf = (table: HTMLElement) => [
  ...table.querySelectorAll<Row>(":scope > .word-rows > tr"),
];

export function spotsOf(lines: Row[]): Spot[] {
  /** The row that each column is taken up to by a cell from above. */
  const until: number[] = [];
  return lines.flatMap((line, row) => {
    let column = Number(line.dataset.from ?? 0);
    return ([...line.children] as Box[]).map((box) => {
      while ((until[column] ?? 0) > row) column++;
      const { colSpan: span, rowSpan: down } = box;
      const spot = { box, row, column, span, down };
      until.length = Math.max(until.length, column + span);
      until.fill(row + down, column, column + span);
      column += span;
      return spot;
    });
  });
}

/** How wide the words of a cell can be, in points: 0 where its table is as wide as they want. */
export function roomIn(cell: HTMLElement) {
  const table = cell.closest<HTMLElement>(".word-table")!;
  const spot = spotsOf(linesOf(table)).find(({ box }) => box === cell);
  if (!spot) return 0;
  const { column, span } = spot;
  const whole = widthsOf(table)
    .slice(column, column + span)
    .reduce((sum, width) => sum + width, 0);
  const { paddingLeft, paddingRight } = cell.style;
  const inset = [paddingLeft, paddingRight].map((one) => parseFloat(one) || 0);
  return Math.max(0, whole - inset[0]! - inset[1]!);
}

/** Puts rows into pieces that a page end can come between: those with a cell over several of them
 * are in one. Each is a grid of its own on pages, with the same columns; on a phone it's a table
 * like any on the web. */
export function layRows(table: HTMLElement, lines: Row[]) {
  const spots = spotsOf(lines);
  const rows = lines.map((_, at) => spots.filter(({ row }) => row === at));
  const pieces: number[][] = [];
  let until = 0;
  rows.forEach((cells, at) => {
    const last = pieces.at(-1);
    if (last && at < until && last.length < JOINED) last.push(at);
    else pieces.push([at]);
    for (const { down } of cells) until = Math.max(until, at + down);
  });
  const bodies = pieces.map((piece) => {
    const held = piece.map((at) => lines[at]!);
    const own = held[0]!.parentElement;
    const same =
      own?.classList.contains("word-rows") &&
      own.children.length === held.length &&
      held.every((line, at) => own.children[at] === line);
    const body = same ? own! : document.createElement("tbody");
    if (!same) {
      body.className = "word-rows";
      body.append(...held);
      // Where a page ended in one of them, it may not any more.
      for (const cut of body.querySelectorAll(".word-cut")) cut.remove();
    }
    const highs = held.map(({ dataset: { high, exact } }) =>
      !high
        ? "auto"
        : exact === undefined
          ? `minmax(${pt(Number(high))}, auto)`
          : pt(Number(high)),
    );
    if (highs.some((high) => high !== "auto"))
      body.style.setProperty("--rows", highs.join(" "));
    else body.style.removeProperty("--rows");
    for (const [name, said] of [
      ["whole", "whole"],
      ["header", "head"],
    ] as const)
      if (held.some(({ dataset }) => dataset[said] !== undefined))
        body.dataset[name] = "";
      else delete body.dataset[name];
    piece.forEach((row, at) => {
      for (const { box, column, span, down } of rows[row]!) {
        box.style.gridColumn = `${column + 1} / span ${span}`;
        box.style.gridRow = `${at + 1} / span ${Math.min(down, piece.length - at)}`;
      }
    });
    return body;
  });
  for (const old of [...table.children])
    if (old.tagName !== "COLGROUP" && !bodies.includes(old as HTMLElement))
      old.remove();
  bodies.forEach((body, at) => {
    const before = at ? bodies[at - 1]! : table.querySelector("colgroup");
    const there = before ? before.nextElementSibling : table.firstElementChild;
    if (there === body) return;
    if (before) before.after(body);
    else table.prepend(body);
  });
  spread(table);
  seam(spots);
}

/** What cells have of those beside them. Between two that are coloured, no paper shines through
 * where they meet; and a line that both have is drawn by one of them, or it would be as wide as
 * two. */
function seam(spots: Spot[]) {
  const at = (row: number, column: number) => `${row} ${column}`;
  const over = (from: number, many: number) =>
    Array.from({ length: many }, (_, more) => from + more);
  const owner = new Map<string, Box>();
  for (const { box, row, column, span, down } of spots)
    for (const one of over(row, down))
      for (const other of over(column, span)) owner.set(at(one, other), box);
  const line = (box: Box | undefined, side: string) =>
    box?.style.getPropertyValue(`--line-${side}`);
  for (const { box, row, column, span, down } of spots) {
    const { style, dataset } = box;
    const { background } = style;
    const beside = [
      owner.get(at(row, column + span))?.style.background && "0.7px 0",
      owner.get(at(row + down, column))?.style.background && "0 0.7px",
    ].filter(Boolean);
    style.boxShadow = background
      ? beside.map((where) => `${where} ${background}`).join(", ")
      : "";
    const [left, top] = [line(box, "left"), line(box, "top")];
    const met = [
      left &&
        over(row, down).every(
          (one) => line(owner.get(at(one, column - 1)), "right") === left,
        ) &&
        "left",
      top &&
        over(column, span).every(
          (one) => line(owner.get(at(row - 1, one)), "bottom") === top,
        ) &&
        "top",
    ].filter(Boolean);
    if (met.length) dataset.met = met.join(" ");
    else delete dataset.met;
  }
}

/* Reading back. */

/** The rows of a table as they stand, by their names, and the cells that begin in each. */
export const rowsOf = (table: HTMLElement): TableOp["rows"] =>
  linesOf(table).map((line) => {
    const { row, like } = line.dataset;
    const cells = [...line.cells].map((box) => {
      const { cell = "", like } = box.dataset;
      return {
        ...(isNew(cell) ? { id: cell, ...(like && { like }) } : { is: cell }),
        ...(box.colSpan > 1 && { span: box.colSpan }),
        ...(box.rowSpan > 1 && { down: box.rowSpan }),
      };
    });
    return { ...(row ? { is: row } : like ? { like } : {}), cells };
  });

/** How a table is to stand, if that's another way than when the document was opened. */
export function laid(table: HTMLElement, { grids }: Kit) {
  const { table: id = "", like, widths, fixed } = table.dataset;
  const rows = rowsOf(table);
  if (
    fixed !== undefined ||
    (!widths && JSON.stringify(rows) === grids.get(id))
  )
    return null;
  return {
    id,
    ...(like && { like }),
    ...(widths && { widths: widths.split(" ").map(Number) }),
    rows,
  };
}
