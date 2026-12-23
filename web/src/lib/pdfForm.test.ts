import { expect, test } from "vitest";
import { lineSpacing } from "./pdfForm";

test("typed text stands just above each printed line", () => {
  // Three lines, 24 pt apart, with letters of 11 pt.
  const { over, line } = lineSpacing(72 / 11, 3);
  for (const n of [1, 2, 3]) {
    const foot = (over + (n - 0.5) * line + 0.35) * 11;
    expect(n * 24 - foot).toBeGreaterThan(2);
    expect(n * 24 - foot).toBeLessThan(9);
  }
  // Everything fits: nothing to scroll.
  expect(over + 3 * line).toBeCloseTo(72 / 11);
});

test("narrow lines get no space over the text", () => {
  expect(lineSpacing(2.4, 2)).toEqual({ over: 0, line: 1.2 });
});
