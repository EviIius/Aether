import { expect, test } from "vitest";
import { commonSource, isLong, whose } from "./forms";

test("a source is said to the person who reads it", () => {
  expect(whose("the user's message")).toBe("your message");
  expect(whose("User’s earlier message")).toBe("your earlier message");
  expect(whose("w2.pdf, box 1")).toBe("w2.pdf, box 1");
});

test("a long answer gets more than one line", () => {
  expect(isLong("4 May 1985")).toBe(false);
  expect(isLong("Bee stings, and the pollen of birch trees")).toBe(true);
  expect(isLong("12 Mill Road\nDenver")).toBe(true);
});

test("a source that all values share is said once", () => {
  const mine = { source: "the user's message" };
  expect(commonSource([mine, mine])).toBe("the user's message");
  expect(commonSource([mine, { source: "w2.pdf" }])).toBe("");
  expect(commonSource([mine])).toBe("");
  expect(commonSource([{}, {}])).toBe("");
});
