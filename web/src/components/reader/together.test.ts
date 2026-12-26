import { describe, expect, it } from "vitest";
import { edgesOf, type Box } from "./boxes";
import { around, goes, inRow, isIn, spread, taken } from "./together";

const box = (x: number, y: number, w: number, h: number, turn = 0): Box => ({
  ...{ x, y, w, h, turn },
});
const moved = (boxes: Box[], steps: (readonly [number, number])[]) =>
  boxes.map((one, at) => ({
    ...one,
    x: one.x + steps[at]![0],
    y: one.y + steps[at]![1],
  }));

const row = [box(100, 60, 80, 40), box(220, 90, 40, 80), box(400, 50, 120, 60)];

describe("several things as one", () => {
  it("are as large as all of them, turned ones too", () => {
    expect(around(row)).toEqual(box(100, 50, 420, 120));
    expect(around([box(100, 100, 80, 40, 90), box(0, 0, 10, 10)])).toEqual({
      ...{
        x: 0,
        y: 0,
        w: expect.closeTo(160),
        h: expect.closeTo(160),
        turn: 0,
      },
    });
  });

  it("get larger from one corner, and stay as they are to each other", () => {
    const from = around(row);
    const to = { ...from, w: 840, h: 240 };
    expect(row.map((one) => taken(one, from, to))).toEqual([
      box(100, 70, 160, 80),
      box(340, 130, 80, 160),
      box(700, 50, 240, 120),
    ]);
    expect(goes([100, 50], from, to)).toEqual([100, 50]);
    expect(goes([520, 170], from, to)).toEqual([940, 290]);
    const turned = taken(box(200, 90, 60, 20, 30), from, to);
    expect(turned).toEqual({ ...box(300, 130, 120, 40, 30) });
  });

  it("go along where one of them has no height, or neither has any", () => {
    const line = [box(100, 80, 200, 0)];
    const from = around(line);
    expect(taken(line[0]!, from, { ...from, x: 130, y: 60 })).toEqual(
      box(130, 60, 200, 0),
    );
    const none = box(10, 10, 0, 0);
    expect(taken(none, none, { ...none, x: 40 })).toEqual(box(40, 10, 0, 0));
  });
});

describe("in line", () => {
  it("stand with one side, or with their middles", () => {
    const left = moved(row, inRow(row, "x", 0));
    expect(left.map(({ x }) => x)).toEqual([100, 100, 100]);
    expect(left.map(({ y }) => y)).toEqual([60, 90, 50]);
    const right = moved(row, inRow(row, "x", 2));
    expect(right.map(({ x, w }) => x + w)).toEqual([520, 520, 520]);
    const middle = moved(row, inRow(row, "y", 1));
    expect(middle.map(({ y, h }) => y + h / 2)).toEqual([110, 110, 110]);
  });

  it("stand where the slide is, by itself or with others", () => {
    const slide = box(0, 0, 960, 540);
    const [step] = inRow([row[0]!], "x", 1, slide);
    expect(step).toEqual([340, 0]);
    const low = moved(row, inRow(row, "y", 2, slide));
    expect(low.map(({ y, h }) => y + h)).toEqual([540, 540, 540]);
  });

  it("count a turned one as it's seen", () => {
    const all = [box(0, 0, 100, 20), box(50, 100, 80, 20, 90)];
    const [, other] = moved(all, inRow(all, "x", 0));
    expect(edgesOf(other!).x[0]).toBeCloseTo(0);
  });
});

describe("as far from each other", () => {
  it("have the same gaps, and the first and the last stay", () => {
    const all = moved(row, spread(row, "x"));
    expect(all.map(({ x }) => x)).toEqual([100, 270, 400]);
    const gaps = [all[1]!.x - (all[0]!.x + 80), all[2]!.x - (all[1]!.x + 40)];
    expect(gaps[0]).toBeCloseTo(gaps[1]!);
  });

  it("stay in the order they're in, whichever was chosen first", () => {
    const [a, b, c] = row as [Box, Box, Box];
    const steps = spread([c, a, b], "x");
    expect(moved([c, a, b], steps).map(({ x }) => x)).toEqual([400, 100, 270]);
  });

  it("lie over each other by as much where there's no room", () => {
    const all = [box(0, 0, 60, 10), box(10, 0, 60, 10), box(40, 0, 60, 10)];
    expect(moved(all, spread(all, "x")).map(({ x }) => x)).toEqual([0, 20, 40]);
  });
});

it("a frame takes what's in it altogether", () => {
  const net = { x: [90, 270], y: [40, 200] } as const;
  expect(row.map((one) => isIn(one, net))).toEqual([true, true, false]);
  expect(isIn(box(95, 100, 80, 20), net)).toBe(true);
  expect(isIn(box(95, 100, 180, 20), net)).toBe(false);
});
