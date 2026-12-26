import { describe, expect, it } from "vitest";
import { among, isAll, wider, type Chosen } from "./cells";

describe("the widths of columns with one more", () => {
  it("stay together as wide as they were", () => {
    expect(wider([100, 100], 1, 0)).toEqual([
      expect.closeTo(66.67, 2),
      expect.closeTo(66.67, 2),
      expect.closeTo(66.67, 2),
    ]);
    expect(wider([50, 150], 2, 1)).toEqual([
      expect.closeTo(28.57, 2),
      expect.closeTo(85.71, 2),
      expect.closeTo(85.71, 2),
    ]);
  });

  it("get wider by it as long as there's room", () => {
    expect(wider([100, 60], 0, 0, 400)).toEqual([100, 100, 60]);
    const some = wider([100, 60], 1, 1, 200);
    expect(some.reduce((sum, one) => sum + one)).toBeCloseTo(200);
    expect(some[0]! / some[1]!).toBeCloseTo(100 / 60);
    // It's wider than it could get already.
    expect(wider([100, 100], 1, 0, 50)[0]).toBeCloseTo(66.67, 2);
  });
});

describe("rows and columns", () => {
  const chosen = (rows: number[], columns: number[]) =>
    ({ lines: [{}, {}], rows, columns, across: 3 }) as unknown as Chosen;

  it("are put among the others", () => {
    expect(among(["a", "b"], 1, "c")).toEqual(["a", "c", "b"]);
    expect(among(["a"], 1, "c")).toEqual(["a", "c"]);
  });

  it("may be all there is", () => {
    expect(isAll(chosen([0, 1], [0]), "rows")).toBe(true);
    expect(isAll(chosen([1], [0]), "rows")).toBe(false);
    expect(isAll(chosen([0], [0, 1, 2]), "columns")).toBe(true);
    expect(isAll(chosen([0], [0, 2]), "columns")).toBe(false);
  });
});
