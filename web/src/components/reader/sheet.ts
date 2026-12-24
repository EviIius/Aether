import type {
  Cell,
  CellLine,
  CellLook,
  CellMore,
  PlainLetters,
  Sheet,
} from "@/lib/files";
import { fontStack } from "./paragraphs";

/* Where everything on a sheet goes, worked out from what the server read of it
   (sheet_model.py): sizes, grounds, lines and words of the cells in view. Drawing is
   SheetCells.tsx. */

/** Height of the row with the columns' letters, and width of the row numbers. */
export const TOP = 24;
export const SIDE = 44;
/** Room beside the words of a cell: to the left, and to the right, where the grid runs. */
const LEFT = 3;
const RIGHT = 4;
const NUMBER = /^[-+$€£(]*[\d.,]+[%)]*$/;

export type Box = { left: number; top: number; width: number; height: number };
type Span = [number, number, number, number];

export function letters(index: number) {
  let out = "";
  let n = index + 1;
  while (n) {
    const rest = (n - 1) % 26;
    out = String.fromCharCode(65 + rest) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

/** Offsets of each row or column, from their sizes, for finding what's on screen. */
export function offsets(count: number, size: (index: number) => number) {
  const out = new Float64Array(count + 1);
  for (let i = 0; i < count; i++) out[i + 1] = out[i] + size(i);
  return out;
}

/** The row or column at a place; one that's hidden is never it. */
export function find(edges: Float64Array, at: number) {
  let low = 0;
  let high = edges.length - 2;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (edges[mid] <= at) low = mid;
    else high = mid - 1;
  }
  return Math.max(0, low);
}

/** How wide words are, in a font as CSS writes it. */
export type Measure = (text: string, font: string) => number;

let pen: CanvasRenderingContext2D | null | undefined;
const widths = new Map<string, number>();

export const measured: Measure = (text, font) => {
  const key = `${font}|${text}`;
  const known = widths.get(key);
  if (known !== undefined) return known;
  if (pen === undefined)
    pen =
      typeof document === "undefined"
        ? null
        : document.createElement("canvas").getContext("2d");
  if (widths.size > 30_000) widths.clear();
  let width = text.length * 7;
  if (pen) {
    pen.font = font;
    width = pen.measureText(text).width;
  }
  widths.set(key, width);
  return width;
};

/** Forget the widths taken before a font was there. */
export const forget = () => widths.clear();

/** A sheet's cells by their places. It stays the same whatever the zoom. */
export type Grid = {
  sheet: Sheet;
  styles: CellLook[];
  plain: PlainLetters;
  measure: Measure;
  rows: number;
  cols: number;
  /** The cells of each row, from left to right. */
  lines: Map<number, Cell[]>;
  cells: Map<string, Cell>;
  /** Cells of merged ones, each with its span. */
  inside: Map<string, Span>;
  /** Pixels of the rows and columns at full size. */
  heights: Float64Array;
  widths: Float64Array;
};

/** A grid as large as it's looked at. */
export type Plan = Grid & { zoom: number; xs: Float64Array; ys: Float64Array };

export function gridOf(
  sheet: Sheet,
  styles: CellLook[],
  plain: PlainLetters = { font: "Calibri", size: 11 },
  measure: Measure = measured,
): Grid {
  // Room to go on, but not where the file does.
  const rows = sheet.more?.rows ? sheet.rows : Math.max(sheet.rows + 30, 80);
  const cols = sheet.more?.cols ? sheet.cols : Math.max(sheet.cols + 6, 26);
  const lines = new Map<number, Cell[]>();
  const cells = new Map<string, Cell>();
  for (const cell of sheet.cells) {
    cells.set(`${cell[0]}:${cell[1]}`, cell);
    const line = lines.get(cell[0]);
    if (line) line.push(cell);
    else lines.set(cell[0], [cell]);
  }
  for (const line of lines.values()) line.sort((a, b) => a[1] - b[1]);
  const inside = new Map<string, Span>();
  for (const span of sheet.merged) {
    if (inside.size > 200_000) break;
    for (let r = span[0]; r <= Math.min(span[2], rows); r++)
      for (let c = span[1]; c <= Math.min(span[3], cols); c++)
        inside.set(`${r}:${c}`, span);
  }
  const font = `${(plain.size * 4) / 3}px ${fontStack(plain.font)}`;
  /** Without widths of its own, as a CSV is, a column is as wide as what's in it. */
  const natural = (c: number) => {
    let wide = 72;
    for (let r = 0; r < Math.min(rows, 200); r++) {
      const text = cells.get(`${r}:${c}`)?.[2];
      if (text) wide = Math.max(wide, measure(text, font) + 18);
    }
    return Math.min(Math.round(wide), 320);
  };
  const grid: Grid = {
    sheet,
    styles,
    plain,
    measure,
    rows,
    cols,
    lines,
    cells,
    inside,
    heights: Float64Array.from(
      { length: rows },
      (_, r) => sheet.heights[r] ?? sheet.row ?? 26,
    ),
    widths: Float64Array.from(
      { length: cols },
      (_, c) => sheet.widths[c] ?? sheet.col ?? natural(c),
    ),
  };
  for (const r of (sheet.fitted ?? []).slice(0, 3000))
    grid.heights[r] = Math.max(grid.heights[r], heightOf(grid, r));
  return grid;
}

export const planned = (grid: Grid, zoom = 1): Plan => ({
  ...grid,
  zoom,
  xs: offsets(grid.cols, (c) => grid.widths[c] * zoom),
  ys: offsets(grid.rows, (r) => grid.heights[r] * zoom),
});

/** One line of letters of so many points takes so many pixels, as Excel counts it. */
export const lineHeight = (size: number) => Math.round((size * 5) / 3 + 1.5);

/** How high a row has to be for the words that break in its cells. */
function heightOf(grid: Grid, r: number) {
  let high = 0;
  for (const cell of grid.lines.get(r) ?? []) {
    const look = grid.styles[cell[4]] ?? {};
    if (!look.wrap || !cell[2] || grid.inside.has(`${r}:${cell[1]}`)) continue;
    const room = grid.widths[cell[1]] - LEFT - RIGHT;
    const font = fontOf(grid, look);
    const lines = broken(cell[2], room, (text) => grid.measure(text, font));
    high = Math.max(high, lines * lineHeight(look.size ?? grid.plain.size));
  }
  return high;
}

/** Into how many lines words break in so much room. */
export function broken(
  text: string,
  room: number,
  width: (text: string) => number,
) {
  let lines = 0;
  for (const paragraph of text.split("\n")) {
    lines++;
    let used = 0;
    for (const word of paragraph.split(/(?<=[\s-])/)) {
      const wide = width(word);
      if (used && used + width(word.trimEnd()) > room) {
        lines++;
        used = 0;
      }
      if (wide > room && !used) {
        // A word wider than its cell breaks anywhere.
        lines += Math.ceil(wide / Math.max(room, 1)) - 1;
        used = wide % Math.max(room, 1);
      } else used += wide;
    }
  }
  return lines;
}

export function fontOf({ plain }: Grid, look: CellLook, zoom = 1) {
  const size = ((look.size ?? plain.size) * 4 * zoom) / 3;
  const small = look.script ? 0.65 : 1;
  const weight = (look.i ? "italic " : "") + (look.b ? "700 " : "");
  return `${weight}${+(size * small).toFixed(2)}px ${fontStack(look.font ?? plain.font)}`;
}

/** The style of a cell, also of one that isn't in the file: its row's or its column's. */
export function lookAt(grid: Grid, r: number, c: number): CellLook {
  const { sheet, styles, cells } = grid;
  const style =
    cells.get(`${r}:${c}`)?.[4] ??
    sheet.row_styles?.[r] ??
    sheet.col_styles?.[c];
  return (style !== undefined && styles[style]) || {};
}

/** Where a cell is, or the merged one it's in. */
export function boxOf(plan: Plan, r: number, c: number): Box {
  const [r1, c1, r2, c2] = plan.inside.get(`${r}:${c}`) ?? [r, c, r, c];
  return spanned(plan, r1, c1, r2, c2);
}

function spanned(plan: Plan, r1: number, c1: number, r2: number, c2: number) {
  const { xs, ys, rows, cols } = plan;
  const left = xs[c1];
  const top = ys[r1];
  return {
    left,
    top,
    width: xs[Math.min(c2 + 1, cols)] - left,
    height: ys[Math.min(r2 + 1, rows)] - top,
  };
}

// Grounds and lines

export type Ground = Box & { fill: string };
export type Lines = Box & { border: NonNullable<CellLook["border"]> };

const WIDTHS: Record<string, number> = {
  medium: 2,
  mediumDashed: 2,
  mediumDashDot: 2,
  mediumDashDotDot: 2,
  slantDashDot: 2,
  thick: 3,
  double: 3,
};
export const lineWidth = (line?: CellLine) =>
  line ? (WIDTHS[line[0]] ?? 1) : 0;
/** So far before a cell's edge a line of its begins: thin ones take the grid's place. */
const before = (line?: CellLine) => (lineWidth(line) > 1 ? 2 : 1);

export function lineStyle(kind: string) {
  if (kind === "double") return "double";
  if (kind === "dotted" || kind === "hair") return "dotted";
  return /dash/i.test(kind) ? "dashed" : "solid";
}

/** The grounds of a row's cells in view, neighbours of one colour as one. */
export function grounds(plan: Plan, r: number, c1: number, c2: number) {
  const out: Ground[] = [];
  const { xs, ys, cells, inside } = plan;
  const height = ys[r + 1] - ys[r];
  if (!height) return out;
  for (let c = c1; c <= c2; c++) {
    if (xs[c + 1] === xs[c] || inside.has(`${r}:${c}`)) continue;
    const fill = cells.get(`${r}:${c}`)?.[6]?.fill ?? lookAt(plan, r, c).fill;
    if (!fill) continue;
    const last = out.at(-1);
    const width = xs[c + 1] - xs[c];
    if (
      last?.fill === fill &&
      !fill.includes("(") &&
      last.left + last.width === xs[c]
    )
      last.width += width;
    else out.push({ left: xs[c], top: ys[r], width, height, fill });
  }
  return out;
}

/** The lines around a box. Neighbours' lines fall on each other. */
function lined(box: Box, border: Lines["border"]): Lines {
  const [l, r, t, b] = [border.l, border.r, border.t, border.b];
  const left = box.left - before(l);
  const top = box.top - before(t);
  const right = box.left + box.width - before(r) + (r ? lineWidth(r) : 1);
  const bottom = box.top + box.height - before(b) + (b ? lineWidth(b) : 1);
  return { left, top, width: right - left, height: bottom - top, border };
}

export function borders(plan: Plan, r: number, c1: number, c2: number) {
  const out: Lines[] = [];
  const { xs, ys, inside } = plan;
  if (ys[r + 1] === ys[r]) return out;
  for (let c = c1; c <= c2; c++) {
    if (xs[c + 1] === xs[c] || inside.has(`${r}:${c}`)) continue;
    const border = lookAt(plan, r, c).border;
    if (border) out.push(lined(boxOf(plan, r, c), border));
  }
  return out;
}

/** A merged cell's ground and lines: the lines of the cells at its edges. */
export function mergedLook(plan: Plan, [r1, c1, r2, c2]: Span) {
  const box = spanned(plan, r1, c1, r2, c2);
  const look = lookAt(plan, r1, c1);
  const fill = plan.cells.get(`${r1}:${c1}`)?.[6]?.fill ?? look.fill;
  const border = {
    ...look.border,
    r: lookAt(plan, r1, c2).border?.r,
    b: lookAt(plan, r2, c1).border?.b,
  };
  const has = border.l || border.t || border.r || border.b;
  return { box, fill, lines: has ? lined(box, border) : null };
}

// Words

export type Written = {
  c: number;
  box: Box;
  look: CellLook;
  align: "left" | "center" | "right" | "justify";
  /** Its words; with a gap in the middle they're two, one at each side. */
  text: string;
  gap?: [string, string];
  more: CellMore;
  /** So much smaller, to fit. */
  squeeze?: number;
  /** The room the words take when they run over into empty cells. */
  over?: { left: number; width: number };
  formula?: boolean;
};

/** What a formula's result or a value is, for where it stands. */
function kindOf(cell: Cell) {
  const result = cell[5] === "f" || cell[5] === "shared" ? "n" : cell[5];
  return cell[6]?.as ?? result;
}

export function alignOf(cell: Cell | undefined, look: CellLook) {
  if (look.align && look.align !== "across") return look.align;
  if (look.align) return "center";
  const kind = cell ? kindOf(cell) : "s";
  return kind === "n"
    ? "right"
    : kind === "b" || kind === "e"
      ? "center"
      : "left";
}

/** A number for its cell: a little smaller when it's hardly too wide, then with fewer decimals
 * when it has no format of its own, otherwise as many # as fit. */
export function fitted(
  text: string,
  room: number,
  width: (text: string) => number,
  general: boolean,
): { text: string; squeeze?: number } {
  const wide = width(text);
  if (wide <= room) return { text };
  if (general && /^-?\d+\.\d+$/.test(text)) {
    const places = text.length - text.indexOf(".") - 1;
    for (let n = places - 1; n >= 0; n--) {
      const shorter = Number(text).toFixed(n);
      if (width(shorter) <= room) return { text: shorter };
    }
  }
  // The letters here may be a little wider than those the column was made for.
  if (room / wide > 0.85) return { text, squeeze: room / wide };
  if (general && /^-?\d[\d.]*(E[+-]\d+)?$/.test(text)) {
    for (let n = 4; n >= 0; n--) {
      const [digits, power] = Number(text).toExponential(n).split("e");
      const few = digits.includes(".") ? digits.replace(/\.?0+$/, "") : digits;
      const shorter = `${few}E${power[0]}${power.slice(1).padStart(2, "0")}`;
      if (width(shorter) <= room) return { text: shorter };
    }
  }
  const many = Math.floor(room / Math.max(1, width("#")));
  return { text: "#".repeat(Math.max(1, many)) };
}

/** What's written in one cell, and in how much room. `next` and `last` are the cells with words
 * to its right and its left. */
export function written(
  plan: Plan,
  cell: Cell,
  edit?: string,
  next?: Cell,
  last?: Cell,
): Written | null {
  const { zoom, xs, plain, styles } = plan;
  const [r, c, shown, typed] = cell;
  const look = styles[cell[4]] ?? {};
  const more: CellMore = edit === undefined ? (cell[6] ?? {}) : {};
  let box = boxOf(plan, r, c);
  if (!box.width || !box.height) return null;
  if (look.align === "across") box = across(plan, r, c, next, box);
  // A result nobody has yet: the formula shows in its place.
  const formula = edit === undefined ? !!more.open : edit.startsWith("=");
  let text = more.bare ? "" : (edit ?? (formula ? typed : shown));
  if (!text && !more.bar && !more.icon) return null;
  const numeric =
    edit === undefined ? kindOf(cell) === "n" && !formula : NUMBER.test(text);
  const said = look.align && look.align !== "across" ? look.align : undefined;
  const align =
    edit === undefined && !formula
      ? alignOf(cell, look)
      : (said ?? (numeric ? "right" : "left"));
  if (!look.wrap) text = text.replace(/\n/g, "");
  const out: Written = { c, box, look, align, text, more, formula };
  if (look.wrap || look.turn || !text) return out;
  const font = fontOf(plan, look);
  const width = (words: string) => plan.measure(words, font) * zoom;
  const icon = more.icon ? (look.size ?? plain.size) * 1.6 : 0;
  const side = (LEFT + RIGHT + (look.indent ?? 0) * 9 + icon) * zoom;
  const room = box.width - side + 2 * zoom;
  const laid = edit === undefined && more.t?.replace(/\n/g, "");
  if (laid) {
    const [head, tail] = laid.split("\t");
    if (tail !== undefined) {
      if (width(head) + width(tail) <= room) out.gap = [head, tail];
      else if (numeric) Object.assign(out, fitted(shown, room, width, false));
      return out;
    }
    out.text = laid;
  }
  if (numeric && edit === undefined) {
    Object.assign(out, fitted(out.text, room, width, !look.fixed));
    return out;
  }
  // Words with looks of their own are as wide as those make them.
  const whole = more.runs
    ? more.runs.reduce(
        (sum, [words, own]) =>
          sum + plan.measure(words, fontOf(plan, { ...look, ...own })) * zoom,
        0,
      )
    : width(out.text);
  if (look.shrink) {
    if (whole > room) out.squeeze = room / whole;
    return out;
  }
  const wide = whole + side;
  if (wide <= box.width || align === "justify" || plan.inside.has(`${r}:${c}`))
    return out;
  // Words run over into the empty cells beside them.
  const extra = wide - box.width;
  const right = box.left + box.width;
  const toLeft = align === "right" ? extra : align === "center" ? extra / 2 : 0;
  const toRight = align === "left" ? extra : align === "center" ? extra / 2 : 0;
  const start = last ? Math.min(xs[last[1] + 1], box.left) : 0;
  const end = next ? Math.max(xs[next[1]], right) : xs[plan.cols];
  const from = Math.max(box.left - toLeft, start);
  const to = Math.min(right + toRight, end);
  if (from < box.left || to > right)
    out.over = { left: from, width: to - from };
  return out;
}

/** Centred across the cells that say so and have no words of their own. */
function across(
  plan: Plan,
  r: number,
  c: number,
  next: Cell | undefined,
  box: Box,
) {
  let last = c;
  const stop = next?.[1] ?? plan.cols;
  while (last + 1 < stop && lookAt(plan, r, last + 1).align === "across")
    last++;
  return { ...box, width: plan.xs[last + 1] - box.left };
}

const says = (cell: Cell) => cell[2] !== "" || cell[3] !== "";

/** The words of a row's cells in view, and of those beside the view that run into it. */
export function wordsOf(
  plan: Plan,
  r: number,
  c1: number,
  c2: number,
  edits?: Map<number, string>,
): Written[] {
  const out: Written[] = [];
  let line = plan.lines.get(r) ?? [];
  if (edits?.size) {
    const there = new Set(line.map((cell) => cell[1]));
    const fresh: Cell[] = [...edits.keys()]
      .filter((c) => !there.has(c))
      .map((c) => [r, c, "", "", emptyStyle(plan, r, c), "s"]);
    line = [...line, ...fresh].sort((a, b) => a[1] - b[1]);
  }
  const full = (cell?: Cell) =>
    !!cell && (edits?.has(cell[1]) ? edits.get(cell[1]) !== "" : says(cell));
  let last: Cell | undefined;
  for (let n = 0; n < line.length; n++) {
    const cell = line[n];
    const c = cell[1];
    if (!full(cell) && !cell[6]) continue;
    // Only the nearest one on each side of the view can run into it.
    if (c > c2 && last && last[1] > c2) break;
    let k = n + 1;
    while (k < line.length && !full(line[k])) k++;
    const next = line[k];
    const seen = c >= c1 && c <= c2;
    const near = seen || c > c2 || (next?.[1] ?? Infinity) > c1;
    if (near && !plan.inside.has(`${r}:${c}`)) {
      const one = written(plan, cell, edits?.get(c), next, last);
      if (one && (seen || one.over)) out.push(one);
    }
    if (full(cell)) last = cell;
  }
  return out;
}

const emptyStyle = ({ sheet }: Grid, r: number, c: number) =>
  sheet.row_styles?.[r] ?? sheet.col_styles?.[c] ?? -1;
