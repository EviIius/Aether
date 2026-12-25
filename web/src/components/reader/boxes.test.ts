import { describe, expect, it } from "vitest";
import {
  between,
  carried,
  edgesOf,
  endsOf,
  inLine,
  LEAST,
  pointerFor,
  pulled,
  turnedTo,
  type Box,
} from "./boxes";

const box: Box = { x: 100, y: 50, w: 200, h: 100, turn: 0 };

describe("something on a slide that's pulled", () => {
  it("grows on the side it's pulled by, and stays where it was on the other", () => {
    expect(pulled(box, [1, 0], [30, 99])).toEqual({ ...box, w: 230 });
    expect(pulled(box, [-1, 0], [30, 0])).toEqual({ ...box, x: 130, w: 170 });
    expect(pulled(box, [0, -1], [5, -20])).toEqual({ ...box, y: 30, h: 120 });
    expect(pulled(box, [1, 1], [10, 20])).toEqual({ ...box, w: 210, h: 120 });
  });

  it("keeps its shape when asked to", () => {
    expect(pulled(box, [1, 1], [20, 10], { keep: true })).toEqual({
      ...{ x: 100, y: 50, turn: 0 },
      ...{ w: 220, h: 110 },
    });
    const small = pulled(box, [1, 1], [-500, -500], { keep: true });
    expect(small.w / small.h).toBeCloseTo(2, 1);
    expect(small.h).toBe(LEAST);
    // By a side, only that goes.
    expect(pulled(box, [1, 0], [20, 0], { keep: true }).h).toBe(100);
  });

  it("grows about its middle", () => {
    expect(pulled(box, [1, 0], [10, 0], { middle: true })).toEqual({
      ...{ ...box, x: 90, w: 220 },
    });
  });

  it("isn't pulled smaller than what can be seen", () => {
    expect(pulled(box, [1, 0], [-900, 0])).toEqual({ ...box, w: LEAST });
    expect(pulled(box, [-1, 0], [900, 0]).x).toBe(300 - LEAST);
  });

  it("is pulled along its own sides when it's turned", () => {
    // On its side, what's to the right of it is what's under it on the slide.
    const lies: Box = { ...box, turn: 90 };
    const now = pulled(lies, [1, 0], [0, 40]);
    expect([now.w, now.h]).toEqual([240, 100]);
    // Its upper end is where it was.
    expect(edgesOf(lies).y[0]).toBeCloseTo(edgesOf(now).y[0]);
    expect(edgesOf(lies).x).toEqual(edgesOf(now).x);
    const some = pulled({ ...box, turn: 30 }, [-1, -1], [-12, -7]);
    // The corner across from it stays, wherever that is on the slide.
    const corner = ({ x, y, w, h, turn }: Box) => {
      const [cos, sin] = [
        Math.cos((turn * Math.PI) / 180),
        Math.sin((turn * Math.PI) / 180),
      ];
      return [
        x + w / 2 + (w / 2) * cos - (h / 2) * sin,
        y + h / 2 + (w / 2) * sin + (h / 2) * cos,
      ];
    };
    const [a, b] = [corner({ ...box, turn: 30 }), corner(some)];
    expect(a[0]).toBeCloseTo(b[0]!, 1);
    expect(a[1]).toBeCloseTo(b[1]!, 1);
  });
});

describe("something that's turned", () => {
  const middle = [200, 100] as const;
  it("follows the hand", () => {
    const from = [middle[0], 200] as const;
    expect(turnedTo(box, from, [100, 100])).toBe(90);
    expect(turnedTo(box, from, [middle[0], 0])).toBe(180);
    expect(turnedTo({ ...box, turn: 350 }, from, [160, 195])).toBe(13);
  });
  it("stays with the round numbers, and goes in steps when asked to", () => {
    const from = [300, 100] as const;
    expect(turnedTo(box, from, [300, 103])).toBe(0);
    expect(turnedTo(box, from, [300, 97])).toBe(0);
    expect(turnedTo(box, from, [300, 130])).toBe(17);
    expect(turnedTo(box, from, [300, 130], true)).toBe(15);
    expect(turnedTo(box, from, [300, 98], true)).toBe(0);
  });
  it("takes up more room", () => {
    const { x, y } = edgesOf({ x: 0, y: 0, w: 100, h: 20, turn: 90 });
    expect([...x, ...y].map(Math.round)).toEqual([40, 60, -40, 60]);
  });
});

describe("a line that somebody drew", () => {
  it("has a box from where it begins to where it ends", () => {
    const line = { x: 10, y: 20, w: 30, h: 40, turn: 0 };
    expect(endsOf(line, "")).toEqual([
      [10, 20],
      [40, 60],
    ]);
    expect(endsOf(line, "h")).toEqual([
      [40, 20],
      [10, 60],
    ]);
    expect(between([40, 20], [10, 60], 0)).toEqual({ box: line, flip: "h" });
  });

  it("stays the same however it's turned", () => {
    for (const turn of [0, 50, 90, 270])
      for (const flip of ["", "h", "v", "hv"]) {
        const line = { x: 10, y: 20, w: 30, h: 40, turn };
        const [from, to] = endsOf(line, flip);
        const now = between(from, to, turn);
        expect(now.flip).toBe(flip);
        for (const key of ["x", "y", "w", "h"] as const)
          expect(now.box[key]).toBeCloseTo(line[key], 1);
      }
  });

  it("goes along with what it holds on to", () => {
    const there = { ...box, x: 300, y: 90 };
    expect(carried([300, 100], box, there)).toEqual([500, 140]);
    // The middle of a side stays that when it's larger, and when it's turned.
    expect(carried([300, 100], box, { ...box, w: 400 })).toEqual([500, 100]);
    const [x, y] = carried([300, 100], box, { ...box, turn: 90 });
    expect([Math.round(x), Math.round(y)]).toEqual([200, 200]);
  });
});

describe("lines to stand in", () => {
  const slide = edgesOf({ x: 0, y: 0, w: 960, h: 540, turn: 0 });
  const other = edgesOf({ x: 500, y: 300, w: 100, h: 40, turn: 0 });

  it("draws something near to them", () => {
    const { step, lines } = inLine(
      edgesOf({ ...box, x: 497, y: 60, w: 90 }),
      [slide, other],
      6,
    );
    expect(step).toEqual([3, 0]);
    expect(lines).toEqual([{ way: "x", at: 500, from: 60, to: 340 }]);
  });

  it("takes the nearest, and lets go of what's far", () => {
    const at = (x: number) =>
      inLine(edgesOf({ ...box, x, w: 100 }), [slide, other], 6).step[0];
    expect(at(426)).toBe(4); // Its middle, in the middle of the slide.
    expect(at(498)).toBe(2);
    expect(at(490)).toBe(0);
  });

  it("only looks at the side that's pulled", () => {
    const own = { x: [2], y: [] };
    const { step } = inLine(edgesOf({ ...box, x: 499 }), [other], 6, own);
    expect(step).toEqual([0, 0]);
  });
});

it("points the way that a side goes", () => {
  expect(pointerFor([1, 0], 0)).toBe("ew-resize");
  expect(pointerFor([-1, -1], 0)).toBe("nwse-resize");
  expect(pointerFor([1, -1], 0)).toBe("nesw-resize");
  expect(pointerFor([0, 1], 0)).toBe("ns-resize");
  expect(pointerFor([1, 0], 90)).toBe("ns-resize");
  expect(pointerFor([1, 1], 45)).toBe("ns-resize");
});
