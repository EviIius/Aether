import { describe, expect, it } from "vitest";
import { placeAt, seamAt, type Slot } from "./sorting";

/** So many in as many columns, each 100 by 60 and 10 apart. */
const laid = (count: number, columns: number): Slot[] =>
  Array.from({ length: count }, (_, at) => ({
    x: (at % columns) * 110,
    y: Math.floor(at / columns) * 70,
    ...{ w: 100, h: 60 },
  }));

describe("where one goes in a list", () => {
  it("in a column it's in another's place once its middle is past that", () => {
    const slots = laid(4, 1);
    expect(placeAt(slots, 1, [0, 69])).toBe(1);
    expect(placeAt(slots, 1, [0, 71])).toBe(2);
    expect(placeAt(slots, 1, [500, 900])).toBe(3);
    expect(placeAt(slots, 1, [0, -71])).toBe(0);
  });
  it("in rows it goes beside the one it's held over", () => {
    const slots = laid(5, 2);
    // Over the second one, on its left and on its right.
    expect(placeAt(slots, 4, [90, -140])).toBe(1);
    expect(placeAt(slots, 4, [130, -140])).toBe(2);
    expect(placeAt(slots, 0, [0, 500])).toBe(4);
    expect(placeAt(slots, 3, [-300, -300])).toBe(0);
  });
  it("shows a line between the two it would come between", () => {
    const slots = laid(3, 1);
    expect(seamAt(slots, 0, 0, [0, 3])).toBeNull();
    expect(seamAt(slots, 0, 1, [0, 80])).toEqual({
      x: 0,
      y: 135,
      w: 100,
      h: 0,
    });
    expect(seamAt(slots, 0, 2, [0, 200])).toEqual({
      ...{ x: 0, y: 205, w: 100, h: 0 },
    });
  });
  it("and in rows at the end of the one it's held in, not the next one's start", () => {
    const slots = laid(6, 2);
    const right = placeAt(slots, 5, [30, -140]);
    expect(right).toBe(2);
    expect(seamAt(slots, 5, right, [30, -140])).toEqual({
      ...{ x: 215, y: 0, w: 0, h: 60 },
    });
    expect(seamAt(slots, 5, 2, [-110, -70])).toEqual({
      ...{ x: -5, y: 70, w: 0, h: 60 },
    });
  });
});
