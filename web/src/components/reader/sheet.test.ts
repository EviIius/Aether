import { describe, expect, it } from "vitest";
import type { Cell, CellLook, Sheet } from "@/lib/files";
import {
  borders,
  broken,
  find,
  fitted,
  gridOf,
  grounds,
  letters,
  mergedLook,
  offsets,
  planned,
  wordsOf,
} from "./sheet";

// Every letter is seven pixels wide here, whatever the font.
const wide = (text: string) => text.length * 7;

function sheet(cells: Cell[], more: Partial<Sheet> = {}): Sheet {
  return {
    index: 0,
    name: "Plan",
    hidden: false,
    rows: Math.max(0, ...cells.map(([r]) => r + 1)),
    cols: Math.max(0, ...cells.map(([, c]) => c + 1)),
    cells,
    row: 20,
    col: 64,
    widths: {},
    heights: {},
    merged: [],
    frozen: [0, 0],
    truncated: false,
    ...more,
  };
}

const plan = (
  cells: Cell[],
  more: Partial<Sheet> = {},
  styles: CellLook[] = [{}],
  zoom = 1,
) => planned(gridOf(sheet(cells, more), styles, undefined, wide), zoom);

const words = (text: string, r = 0, c = 0, style = 0): Cell => [
  r,
  c,
  text,
  text,
  style,
  "s",
];
const amount = (text: string, r = 0, c = 0, style = 0): Cell => [
  r,
  c,
  text,
  text,
  style,
  "n",
];

describe("places on a sheet", () => {
  it("names columns as Excel does", () => {
    expect([0, 25, 26, 701, 702].map(letters)).toEqual([
      "A",
      "Z",
      "AA",
      "ZZ",
      "AAA",
    ]);
  });

  it("finds what's at a place, and never a hidden row", () => {
    const edges = offsets(5, (n) => (n === 1 || n === 2 ? 0 : 20));
    expect([0, 19, 20, 39, 40, 500].map((at) => find(edges, at))).toEqual([
      0, 0, 3, 3, 4, 4,
    ]);
  });

  it("has room to go on, but not where the file does", () => {
    const cells = [words("last", 99, 2)];
    expect(plan(cells).rows).toBe(130);
    expect(plan(cells, { more: { rows: 5000 } }).rows).toBe(100);
  });

  it("is as large as it's looked at", () => {
    const { xs, ys } = plan([], { widths: { 0: 100 } }, [{}], 1.5);
    expect([xs[1], xs[2], ys[1]]).toEqual([150, 246, 30]);
  });

  it("makes a row as high as the words that break in it", () => {
    expect(broken("one two three", 50, wide)).toBe(2);
    expect(broken("a\nb", 50, wide)).toBe(2);
    const look = { wrap: true };
    const { ys } = plan(
      [words("sort the seeds and sow them", 0, 0, 1)],
      { fitted: [0] },
      [{}, look],
    );
    expect(ys[1]).toBeGreaterThanOrEqual(80);
  });
});

describe("words in cells", () => {
  const only = (cells: Cell[], styles?: CellLook[], more?: Partial<Sheet>) =>
    wordsOf(plan(cells, more, styles), 0, 0, 9, new Map())[0];

  it("run over into empty cells, up to the next one with something", () => {
    const long = words("a text of thirty letters or so", 0, 0);
    expect(only([long]).over).toEqual({ left: 0, width: 217 });
    expect(only([long, words("x", 0, 2)]).over).toEqual({
      left: 0,
      width: 128,
    });
    expect(only([long, words("x", 0, 1)]).over).toBeUndefined();
    // Set to break, they stay.
    const breaks: Cell = [0, 0, "a longer text", "a longer text", 1, "s"];
    expect(only([breaks], [{}, { wrap: true }]).over).toBeUndefined();
  });

  it("are as wide as looks of their own make them", () => {
    const size = (text: string, font: string) =>
      text.length * (font.includes("40px") ? 20 : 7);
    const runs: [string, CellLook][] = [
      ["small ", {}],
      ["and large", { size: 30 }],
    ];
    const cell: Cell = [0, 0, "small and large", "", 0, "s", { runs }];
    const grid = gridOf(sheet([cell]), [{}], undefined, size);
    const [one] = wordsOf(planned(grid), 0, 0, 9, new Map());
    expect(one.over?.width).toBe(6 * 7 + 9 * 20 + 7);
  });

  it("keep the side their kind has", () => {
    expect(only([words("left")]).align).toBe("left");
    expect(only([amount("12")]).align).toBe("right");
    expect(only([[0, 0, "TRUE", "TRUE", 0, "b"]]).align).toBe("center");
    // What a formula gave decides, not that it's one.
    const late: Cell = [0, 0, "late", '=IF(A1,"late")', 0, "f", { as: "s" }];
    expect(only([late]).align).toBe("left");
  });

  it("show a formula only while nobody has its result", () => {
    const formula = (more?: Cell[6]): Cell => [0, 0, "", "=A2", 0, "f", more];
    expect(only([formula({ open: true })])).toMatchObject({
      text: "=A2",
      formula: true,
    });
    expect(only([formula()])).toBeUndefined();
  });

  it("leave the room an account's format has", () => {
    const cell: Cell = [0, 0, " $5.00 ", "5", 0, "n", { t: " $\t5.00 " }];
    expect(only([cell], [{ fixed: true }]).gap).toEqual([" $", "5.00 "]);
  });
});

describe("numbers that don't fit", () => {
  it("lose places, then go by powers of ten, then are only marks", () => {
    expect(fitted("0.333333333", 42, wide, true)).toEqual({ text: "0.3333" });
    expect(fitted("123456789", 49, wide, true)).toEqual({ text: "1.2E+08" });
    expect(fitted("123456789", 14, wide, true)).toEqual({ text: "##" });
  });

  it("never lose what their own format says", () => {
    expect(fitted("$1,234.50", 28, wide, false)).toEqual({ text: "####" });
    expect(fitted("$1,234.50", 60, wide, false)).toEqual({
      text: "$1,234.50",
      squeeze: 60 / 63,
    });
  });
});

describe("grounds and lines", () => {
  const styles: CellLook[] = [
    {},
    { fill: "#DDEEFF", border: { b: ["medium", "#000000"] } },
  ];

  it("joins neighbours of one colour", () => {
    const row = [0, 1, 3].map((c) => words("x", 0, c, 1));
    const found = grounds(plan(row, {}, styles), 0, 0, 9);
    expect(found.map(({ left, width }) => [left, width])).toEqual([
      [0, 128],
      [192, 64],
    ]);
  });

  it("colours whole rows and columns, also where nothing is", () => {
    const found = grounds(
      plan([], { row_styles: { 0: 1 }, col_styles: { 2: 1 } }, styles),
      0,
      0,
      3,
    );
    expect(found).toHaveLength(1);
    const below = grounds(plan([], { col_styles: { 2: 1 } }, styles), 5, 0, 3);
    expect(below.map((one) => one.left)).toEqual([128]);
  });

  it("puts a thick line over the edge", () => {
    const [line] = borders(plan([words("x", 0, 0, 1)], {}, styles), 0, 0, 3);
    expect(line.top + line.height).toBe(20);
    expect(line.border.b).toEqual(["medium", "#000000"]);
  });

  it("gives a merged cell the lines of the cells at its edges", () => {
    const span: [number, number, number, number] = [0, 0, 1, 1];
    const cells = [words("whole"), words("", 1, 0, 1)];
    const { box, lines } = mergedLook(
      plan(cells, { merged: [span] }, styles),
      span,
    );
    expect([box.width, box.height]).toEqual([128, 40]);
    expect(lines?.border.b).toEqual(["medium", "#000000"]);
  });
});
