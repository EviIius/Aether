import { describe, expect, it } from "vitest";
import { inOrder } from "./paragraphs";

const left = (places: number[]) =>
  places.filter((_, at) => inOrder(places)[at]);

describe("inOrder", () => {
  it("has all that follow each other", () => {
    expect(left([])).toEqual([]);
    expect(left([0, 1, 4, 5, 9])).toEqual([0, 1, 4, 5, 9]);
  });

  it("leaves out only what has gone somewhere else", () => {
    // Dragged down, and up.
    expect(left([0, 1, 3, 4, 2, 5])).toEqual([0, 1, 3, 4, 5]);
    expect(left([4, 0, 1, 2, 3, 5])).toEqual([0, 1, 2, 3, 5]);
    // Two at once.
    expect(left([0, 5, 6, 1, 2, 3, 4, 7])).toEqual([0, 1, 2, 3, 4, 7]);
  });

  it("finds as many as there are, whatever the order", () => {
    expect(left([3, 2, 1, 0])).toHaveLength(1);
    expect(left([2, 0, 3, 1, 4])).toHaveLength(3);
  });
});
