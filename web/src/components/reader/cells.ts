/** Rows and columns put into any table on the page, or taken out of it: in a document (grid.ts) and
 * on a slide (slide-grid.ts). A cell that goes on over several of them goes on being that. */

export type Row = HTMLTableRowElement;
export type Box = HTMLTableCellElement;
/** A cell, where it is in the table, and how many columns and rows it's over. */
export type Spot = {
  box: Box;
  row: number;
  column: number;
  span: number;
  down: number;
};

/** Where the cells of some rows are, those of the whole table. */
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

/** A table, and which of its rows and columns are selected. */
export type Chosen = {
  table: HTMLElement;
  lines: Row[];
  spots: Spot[];
  rows: number[];
  columns: number[];
  /** How many columns it has. */
  across: number;
};

/** What there is to do to the rows and columns of a table. */
export type Cells =
  "above" | "below" | "left" | "right" | "rows" | "columns" | "table";

/** What's new looks like what it's beside. */
export type Making = {
  row: (like: Row) => Row;
  cell: (like: Box, head: boolean) => Box;
};

/** The rows and columns that some of its cells are in. */
export function chosenOf(
  table: HTMLElement,
  lines: Row[],
  isHeld: (box: Box) => boolean,
): Chosen | null {
  const spots = spotsOf(lines);
  const held = spots.filter(({ box }) => isHeld(box));
  if (!held.length) return null;
  const places = (start: "row" | "column", size: "down" | "span") => [
    ...new Set(
      held.flatMap((spot) =>
        Array.from({ length: spot[size] }, (_, at) => spot[start] + at),
      ),
    ),
  ];
  const rows = places("row", "down").filter((at) => at < lines.length);
  const across = Math.max(...spots.map(({ column, span }) => column + span));
  const columns = places("column", "span");
  return { table, lines, spots, rows, columns, across };
}

/** Something more among others. */
export const among = <T>(all: T[], at: number, one: T) => [
  ...all.slice(0, at),
  one,
  ...all.slice(at),
];

/** A row above what's selected, or below it. After the first one it's like the second: that may be
 * a heading. Says which rows there are now, and which cells are new, each with what it's like. */
export function withRow(
  { lines, spots, rows }: Chosen,
  below: boolean,
  make: Making,
) {
  const own = below ? Math.max(...rows) : Math.min(...rows);
  const at = below ? own + 1 : own;
  const like = below && !own && lines[1] ? 1 : own;
  const line = make.row(lines[like]!);
  const cells: [Box, Box][] = [];
  const beside = spots
    .filter(({ row, down }) => row <= like && row + down > like)
    .sort((one, other) => one.column - other.column);
  for (const { box, row, span, down } of beside) {
    // One that goes on over both sides takes the new row in.
    if (row < at && row + down > at) {
      box.rowSpan = down + 1;
      continue;
    }
    const cell = make.cell(box, false);
    cell.colSpan = span;
    line.append(cell);
    cells.push([cell, box]);
  }
  return { lines: among(lines, at, line), at, cells };
}

/** A column left of what's selected, or right of it. Says where it is, which one it's like, and
 * which cells are new. */
export function withColumn(
  { lines, spots, columns }: Chosen,
  right: boolean,
  make: Making,
) {
  const own = right ? Math.max(...columns) : Math.min(...columns);
  const at = right ? own + 1 : own;
  const cells: [Box, Box][] = [];
  const through = new Set<Spot>();
  lines.forEach((line, row) => {
    const here = spots.filter(
      (spot) => spot.row <= row && spot.row + spot.down > row,
    );
    const over = (from: number) =>
      here.find(({ column, span }) => column <= from && column + span > from);
    const wide = here.find(
      ({ column, span }) => column < at && column + span > at,
    );
    const like = over(own);
    if (wide) through.add(wide);
    else if (like) {
      const cell = make.cell(like.box, line.dataset.head !== undefined);
      const next = here
        .filter((spot) => spot.row === row && spot.column >= at)
        .sort((one, other) => one.column - other.column)[0];
      if (next) next.box.before(cell);
      else line.append(cell);
      cells.push([cell, like.box]);
    }
  });
  for (const { box, span } of through) box.colSpan = span + 1;
  return { at, own, cells };
}

/** The widths of columns with one more, as wide as another. All together they stay as wide as they
 * were, or get wider up to `most`. */
export function wider(widths: number[], at: number, own: number, most = 0) {
  const whole = widths.reduce((sum, width) => sum + width, 0);
  const wide = widths[own] ?? whole / widths.length;
  const room = Math.max(whole, Math.min(most, whole + wide));
  return among(widths, at, wide).map(
    (width) => (width * room) / (whole + wide),
  );
}

/** Takes rows out, and says which are left. A cell that goes on in others stays with those. */
export function withoutRows({ lines, spots, rows }: Chosen): Row[] {
  const gone = new Set(rows);
  const left = lines.filter((_, at) => !gone.has(at));
  for (const { box, row, column, down } of spots) {
    const over = Array.from({ length: down }, (_, at) => row + at);
    const stay = over.filter((at) => !gone.has(at));
    if (!stay.length || stay.length === down) continue;
    box.rowSpan = stay.length;
    const [first] = stay as [number];
    if (first === row) continue;
    const next = spots.find(
      (spot) => spot.row === first && spot.column > column,
    );
    if (next) next.box.before(box);
    else lines[first]!.append(box);
  }
  for (const at of gone) lines[at]!.remove();
  return left;
}

/** Takes columns out. */
export function withoutColumns({ spots, columns }: Chosen) {
  const gone = new Set(columns);
  for (const { box, column, span } of spots) {
    const over = Array.from({ length: span }, (_, at) => column + at);
    const left = over.filter((at) => !gone.has(at)).length;
    if (left) box.colSpan = left;
    else box.remove();
  }
}

/** Whether nothing of a table would be left. */
export const isAll = (
  { lines, rows, columns, across }: Chosen,
  kind: "rows" | "columns",
) => (kind === "rows" ? rows.length >= lines.length : columns.length >= across);
