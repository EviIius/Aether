import { describe, expect, it } from "vitest";
import type { WordAt, WordThing } from "@/lib/files";
import { around, fixed, place, type On } from "./beside";

const at = (more: Partial<WordAt> = {}): WordAt => ({
  from_x: "column",
  from_y: "paragraph",
  wrap: "square",
  ...more,
});
/** Something 72 by 36 points: 96 by 48 pixels. */
const thing = (more?: Partial<WordAt>): WordThing => ({
  w: 72,
  h: 36,
  shapes: [],
  at: at(more),
});
/** A letter page with an inch on every side, whose words begin where x is counted from. */
const on = (more: Partial<On> = {}): On => ({
  page: { width: 612, height: 792, top: 72, right: 72, bottom: 72, left: 72 },
  number: 1,
  height: 1056,
  top: 96,
  bottom: 96,
  shift: 96,
  ...more,
});

describe("where something lies on its page", () => {
  it("counts from what it's told to", () => {
    expect(place(thing({ x: 9, y: 18 }), on(), 200)).toEqual({ x: 12, y: 224 });
    const page = thing({ from_x: "page", from_y: "page", x: 9, y: 18 });
    expect(place(page, on(), 200)).toEqual({ x: -84, y: -72 });
    const margin = thing({ from_x: "margin", from_y: "margin" });
    expect(place(margin, on(), 200)).toEqual({ x: 0, y: 0 });
  });

  it("stands at a side, or in the middle", () => {
    const right = thing({
      side_x: "right",
      side_y: "bottom",
      from_y: "margin",
    });
    expect(place(right, on(), 200)).toEqual({ x: 624 - 96, y: 864 - 48 });
    const center = thing({ side_x: "center", from_x: "page" });
    expect(place(center, on(), 200).x).toBe((816 - 96) / 2 - 96);
    // Inside is the left of a right-hand page, and the right of the other.
    const inside = thing({ side_x: "inside" });
    expect(place(inside, on(), 0).x).toBe(0);
    expect(place(inside, on({ number: 2 }), 0).x).toBe(624 - 96);
  });

  it("counts from its cell or column, if it's in one", () => {
    const cell = { left: 300, width: 200 };
    expect(place(thing({ x: 9 }), on(), 0, cell).x).toBe(312);
    expect(place(thing({ side_x: "right" }), on(), 0, cell).x).toBe(404);
    expect(place(thing({ from_x: "margin" }), on(), 0, cell).x).toBe(0);
  });

  it("knows what doesn't move with its paragraph", () => {
    expect(fixed(thing())).toBe(false);
    expect(fixed(thing({ from_y: "line" }))).toBe(false);
    expect(fixed(thing({ from_y: "margin" }))).toBe(true);
  });
});

describe("what words can't use beside something", () => {
  const room = 624;

  it("leaves them the side with more room", () => {
    expect(around(thing(), { x: 0, y: 10 }, room)).toEqual({
      side: "left",
      top: 10,
      end: 58,
      wide: 96,
    });
    expect(around(thing(), { x: 500, y: 10 }, room)).toMatchObject({
      side: "right",
      wide: 124,
    });
  });

  it("does as it's told about the side", () => {
    const left = thing({ beside: "left" });
    expect(around(left, { x: 200, y: 0 }, room)).toMatchObject({
      side: "right",
      wide: 424,
    });
    // There's nothing to its left: words go on under it.
    expect(around(left, { x: 20, y: 0 }, room)?.side).toBe("all");
  });

  it("takes the whole width where too little is left", () => {
    expect(around(thing(), { x: 20, y: 0 }, 180)?.side).toBe("all");
    expect(around(thing({ wrap: "above" }), { x: 0, y: 0 }, room)).toEqual({
      side: "all",
      top: 0,
      end: 48,
      wide: room,
    });
  });

  it("keeps words off by as much as it says", () => {
    const pad = [9, 3, 9, 6];
    expect(around(thing({ pad }), { x: 0, y: 10 }, room)).toEqual({
      side: "left",
      top: 6,
      end: 66,
      wide: 108,
    });
  });

  it("is in nobody's way over the words, or in the margin", () => {
    expect(around(thing({ wrap: "none" }), { x: 0, y: 0 }, room)).toBeNull();
    expect(around(thing(), { x: -96, y: 0 }, room)).toBeNull();
    expect(around(thing(), { x: 640, y: 0 }, room)).toBeNull();
  });
});
