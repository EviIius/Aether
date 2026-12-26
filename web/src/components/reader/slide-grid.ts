import type { SlideGrid, SlideShape } from "@/lib/files";
import {
  chosenOf,
  isAll,
  spotsOf,
  wider,
  withColumn,
  withoutColumns,
  withoutRows,
  withRow,
  type Box,
  type Cells,
  type Making,
  type Row,
} from "./cells";
import { REACH, type Edge } from "./columns";
import { isLocked } from "./paragraphs";
import { besideIn, emptied, holding } from "./shape";
import {
  boxOf,
  dressCell,
  drawNew,
  setGrid,
  shapeOf,
  stand,
  typable,
} from "./slide";
import type { SlideLooks } from "./slide-looks";

/** The rows and columns of a table on a slide. Each says which one of the opened deck it is
 * (`data-is`) or is like (`data-like`) and how large it is, and so does each cell: "2.0" is the
 * first one of the third row. All of it is on the page, so that an undo brings it back. What's new
 * looks like what it's beside at once, and once the server has said so, as the table's style has it
 * (`data-asks` until then): that has a look for the first row, say, or for every second one. */

/** How high a row of a new table is, in points: as PowerPoint has it. */
export const HIGH = 29.2;
/** So many rows and columns are all that the server makes (slide_grid.py). */
const MOST = { rows: 500, columns: 75 };

type Picture = (part: string) => string;

const tableIn = (thing: HTMLElement) =>
  thing.querySelector<HTMLTableElement>(":scope > .slide-grid");
const colsIn = (table: Element) => [
  ...table.querySelectorAll<HTMLElement>(":scope > colgroup > col"),
];
const sizeOf = ({ dataset }: HTMLElement) => Number(dataset.size);
const sum = (all: number[]) => all.reduce((whole, one) => whole + one, 0);

/* What's said of it. */

const placed = ({ dataset: { is, like } }: HTMLElement) =>
  is !== undefined
    ? { is: Number(is) }
    : like !== undefined
      ? { like: Number(like) }
      : {};
/** So little of a point is nothing that a file says. */
const exact = (size: number) => +size.toFixed(4);

function read(table: HTMLTableElement): SlideGrid {
  return {
    cols: colsIn(table).map((col) => ({
      ...placed(col),
      w: exact(sizeOf(col)),
    })),
    rows: [...table.rows].map((row) => ({
      ...placed(row),
      h: exact(sizeOf(row)),
      cells: [...row.cells].map((box) => {
        const { is, cell = "", like } = box.dataset;
        return {
          ...(is ? { is } : { id: cell, ...(like && { like }) }),
          ...(box.colSpan > 1 && { span: box.colSpan }),
          ...(box.rowSpan > 1 && { down: box.rowSpan }),
        };
      }),
    })),
  };
}

/** Whether some sizes are the same shares of a whole. */
const alike = (some: number[], others: number[]) =>
  some.length === others.length &&
  some.every((one, at) => {
    const share = others[at]! / (sum(others) || 1);
    return Math.abs(one / (sum(some) || 1) - share) < 1e-4;
  });

/** Whether a table is as it was opened. How large it is by itself isn't said here. */
function isAs({ cols, rows }: SlideGrid, was: SlideShape) {
  const { cols: widths = [], rows: lines = [] } = was;
  const stays = (some: { is?: number }[]) =>
    some.every(({ is }, at) => is === at);
  return (
    alike(
      cols.map(({ w }) => w),
      widths,
    ) &&
    alike(
      rows.map(({ h }) => h),
      lines.map(({ h }) => h),
    ) &&
    stays(cols) &&
    stays(rows) &&
    rows.every(({ cells }, r) => {
      const own = lines[r]!.cells;
      return (
        cells.length === own.length &&
        cells.every(
          ({ is, span = 1, down = 1 }, c) =>
            is?.startsWith(`${r}.`) &&
            span === (own[c]!.span ?? 1) &&
            down === (own[c]!.down ?? 1),
        )
      );
    })
  );
}

/** How a table's rows and columns are to stand, if that's another way than when the deck was
 * opened: always, for one that isn't like any there was. */
export function gridOf(thing: HTMLElement): SlideGrid | undefined {
  const table = tableIn(thing);
  if (!table) return;
  const grid = read(table);
  const { thing: name = "", like } = thing.dataset;
  const fresh = name.startsWith("+") && !like;
  return fresh || !isAs(grid, shapeOf(thing)!) ? grid : undefined;
}

/** What a table has to be the same in for what was said of its look to be right. */
export function signOf(thing: HTMLElement) {
  const { rows } = read(tableIn(thing)!);
  return JSON.stringify(rows.map(({ cells }) => cells));
}

/* What's done to it. */

/** Says what a new one is like: what the other one is, or is like itself. */
function like(one: HTMLElement, { dataset }: HTMLElement) {
  const name = dataset.is ?? dataset.like;
  if (name !== undefined) one.dataset.like = name;
}

function lineLike(row: Row): Row {
  const line = document.createElement("tr");
  like(line, row);
  line.dataset.size = row.dataset.size;
  return line;
}

/** A new cell that looks like another one. */
function another(box: Box, name: string): Box {
  const cell = box.cloneNode() as Box;
  delete cell.dataset.is;
  like(cell, box);
  cell.dataset.cell = name;
  for (const over of ["rowspan", "colspan"]) cell.removeAttribute(over);
  typable(cell, "");
  return cell;
}

const isTyped = (box: HTMLElement) => box.contentEditable === "true";

/** Says where each cell is, for somebody who can't see that. */
function label(table: HTMLTableElement) {
  [...table.rows].forEach((row, r) =>
    [...row.cells].forEach((box, c) => {
      const says = `Row ${r + 1}, cell ${c + 1}`;
      if (isTyped(box)) box.setAttribute("aria-label", says);
    }),
  );
}

/** Has a table be as large as its columns and rows are. */
function settle(thing: HTMLElement, cols: number[]) {
  const table = tableIn(thing)!;
  const rows = [...table.rows].map(sizeOf);
  setGrid(table, cols, rows);
  const { x, y, turn } = boxOf(thing);
  stand(thing, { ...{ x, y, w: sum(cols), h: sum(rows) }, rotate: turn });
  label(table);
}

/** Whether there can't be any more rows or columns. */
export function isFull(cell: Box, what: Cells) {
  const table = cell.closest<HTMLTableElement>(".slide-grid")!;
  if (what === "above" || what === "below")
    return table.rows.length >= MOST.rows;
  const more = what === "left" || what === "right";
  return more && colsIn(table).length >= MOST.columns;
}

const chosenIn = (cell: Box) => {
  const table = cell.closest<HTMLTableElement>(".slide-grid")!;
  return chosenOf(table, [...table.rows], (box) => box === cell)!;
};

/** Whether nothing would be left of the table. */
export const isWhole = (cell: Box, what: Cells) =>
  what === "table" ||
  ((what === "rows" || what === "columns") && isAll(chosenIn(cell), what));

/** What's needed for new cells: how words look, what something new is called, and the slide. */
type Kit = { looks: SlideLooks; named: () => string; slide: string };

/** Does something to the row or the column that a cell is in, or to those if it's over several.
 * `most` is how wide the table can get by it. Says where the caret goes. */
export function change(
  cell: Box,
  what: Exclude<Cells, "table">,
  { most, ...kit }: Kit & { most: number },
): Box | undefined {
  const chosen = chosenIn(cell);
  const table = chosen.table as HTMLTableElement;
  const thing = table.parentElement!;
  const cols = colsIn(table);
  const widths = cols.map(sizeOf);
  const make: Making = {
    row: lineLike,
    cell: (box) => another(box, kit.named()),
  };
  let next: Box | undefined;
  if (what === "rows" || what === "columns") {
    if (what === "rows") withoutRows(chosen);
    else withoutColumns(chosen);
    const gone = what === "columns" ? chosen.columns : [];
    for (const at of gone) cols[at]!.remove();
    settle(
      thing,
      widths.filter((_, at) => !gone.includes(at)),
    );
    const [row, column] = [chosen.rows[0]!, chosen.columns[0]!];
    const left = spotsOf([...table.rows]).filter(({ box }) => isTyped(box));
    const down = Math.min(row, table.rows.length - 1);
    const over = left.filter((spot) => spot.row <= down);
    next = (
      over.find(
        (spot) =>
          spot.row + spot.down > down && spot.column + spot.span > column,
      ) ??
      over.at(-1) ??
      left[0]
    )?.box;
  } else {
    let made: [Box, Box][];
    if (what === "above" || what === "below") {
      const { lines: all, at, cells } = withRow(chosen, what === "below", make);
      const [line, after] = [all[at]!, all[at + 1]];
      if (after) after.before(line);
      else all[at - 1]!.after(line);
      made = cells;
      write(made, kit);
      settle(thing, widths);
    } else {
      const { at, own, cells } = withColumn(chosen, what === "right", make);
      const col = document.createElement("col");
      like(col, cols[own]!);
      if (cols[at]) cols[at].before(col);
      else cols.at(-1)!.after(col);
      made = cells;
      write(made, kit);
      settle(thing, wider(widths, at, own, most));
    }
    next = made[0]?.[0] ?? cell;
  }
  table.dataset.asks = "";
  return next;
}

/** Puts a line into each new cell that looks like the first one of the cell it's like. */
function write(cells: [Box, Box][], { looks, slide }: Kit) {
  // All are read before any is drawn.
  const lines = cells.map(([box, like]) => {
    const p = document.createElement("p");
    const first = like.querySelector("p");
    if (!first) {
      // Some programs leave cells without any.
      const name = box.dataset.cell!;
      looks.fresh(name, slide);
      box.dataset.first = p.dataset.like = name;
      return { box, p, runs: [] };
    }
    const { id, like: from, look } = first.dataset;
    if (id ?? from) p.dataset.like = id ?? from;
    if (look) p.dataset.look = look;
    const words = isLocked(first) ? [] : looks.words(first);
    return { box, p, runs: emptied(besideIn(words, 0)) };
  });
  for (const { box, p, runs } of lines) {
    box.append(p);
    looks.draw(p, runs);
  }
}

/** Makes a table so many times as wide and as high. */
export function stretch(thing: HTMLElement, across: number, down: number) {
  const table = tableIn(thing)!;
  setGrid(
    table,
    colsIn(table).map((col) => sizeOf(col) * across),
    [...table.rows].map((row) => sizeOf(row) * down),
  );
}

/** The line between two columns that's near a place on the screen. The table's own edges are what
 * it's pulled by itself. */
export function edgeAt(target: Element, x: number): Edge | null {
  const cell = target.closest<Box>(".slide-cell");
  const table = cell?.closest<HTMLTableElement>(".slide-grid");
  const thing = table?.closest<HTMLElement>("[data-thing]");
  if (!cell || !table || !thing || thing.dataset.still !== undefined)
    return null;
  const { left, right } = cell.getBoundingClientRect();
  const after = Math.abs(right - x) <= REACH;
  if (!after && Math.abs(x - left) > REACH) return null;
  const spot = spotsOf([...table.rows]).find(({ box }) => box === cell)!;
  const at = after ? spot.column + spot.span : spot.column;
  if (!at || at >= colsIn(table).length) return null;
  const { top, bottom } = table.getBoundingClientRect();
  return { table, at, x: after ? right : left, top, bottom };
}
export const widthsIn = (table: HTMLElement) => colsIn(table).map(sizeOf);

/** Makes the columns of a table so wide. */
export const widen = (table: HTMLElement, widths: number[]) =>
  setGrid(
    table as HTMLTableElement,
    widths,
    [...(table as HTMLTableElement).rows].map(sizeOf),
  );

/** Has a table look as the server says that it does. */
export function dress(
  thing: HTMLElement,
  { rows = [] }: SlideShape,
  looks: SlideLooks,
  picture: Picture,
) {
  const table = tableIn(thing)!;
  [...table.rows].forEach((row, r) =>
    [...row.cells].forEach((box, c) => {
      const cell = rows[r]?.cells[c];
      if (!cell) return;
      dressCell(box, cell, picture);
      holding(box, () => looks.rebase(box, cell.base ?? {}));
    }),
  );
  delete table.dataset.asks;
}

/* New ones. */

/** How a new table stands: so many rows and columns, all as large as each other. */
export const gridFor = (
  [down, across]: [number, number],
  width: number,
  named: () => string,
): SlideGrid => ({
  cols: Array.from({ length: across }, () => ({ w: width / across })),
  rows: Array.from({ length: down }, () => ({
    h: HIGH,
    cells: Array.from({ length: across }, () => ({ id: named() })),
  })),
});

/** A new table, as the server says that it looks, with a line to type on in each cell. */
export function newTable(
  name: string,
  slide: string,
  { cols, rows }: SlideGrid,
  shape: SlideShape,
  looks: SlideLooks,
  picture: Picture,
) {
  const names = rows.map(({ cells }) => cells.map(({ id = "" }) => id));
  const thing = drawNew(
    name,
    {
      ...shape,
      cols: cols.map(({ w }) => w),
      rows: names.map((row, r) => ({
        h: rows[r]!.h,
        cells: row.map((id, c) => {
          const cell = shape.rows![r]!.cells[c]!;
          return { ...cell, paragraphs: [looks.fresh(id, slide, cell.base)] };
        }),
      })),
    },
    picture,
  );
  const table = tableIn(thing)!;
  // Nothing of it was there before.
  for (const one of table.querySelectorAll<HTMLElement>("[data-is]"))
    delete one.dataset.is;
  [...table.rows].forEach((row, r) =>
    [...row.cells].forEach((box, c) => {
      const id = names[r]![c]!;
      box.dataset.cell = box.dataset.first = id;
      box.querySelector("p")!.dataset.like = id;
    }),
  );
  label(table);
  return thing;
}
