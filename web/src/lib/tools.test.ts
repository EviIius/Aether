import { describe, expect, it } from "vitest";
import { atWord, named, TOOLS, withoutAt } from "./tools";

const items = Object.values(TOOLS);
const labels = (query: string) => named(items, query).map((item) => item.label);

describe("tools by name", () => {
  it("sees an @ at the start of a word, right before the caret", () => {
    expect(atWord("@", 1)).toEqual({ start: 0, end: 1, query: "" });
    expect(atWord("Compare these @de", 17)).toEqual({
      start: 14,
      end: 17,
      query: "de",
    });
    expect(atWord("@deep re", 8)?.query).toBe("deep re");
    expect(atWord("(@libr", 6)?.query).toBe("libr");
  });
  it("leaves addresses, handles in the middle of words and sentences alone", () => {
    expect(atWord("avery@garden.example", 20)).toBeNull();
    expect(atWord("ask @avery about the beds", 25)).toBeNull();
    expect(atWord("@deep ", 3)).toEqual({ start: 0, end: 3, query: "de" });
    expect(atWord("no sign here", 5)).toBeNull();
  });
  it("takes the @ out of the text again", () => {
    expect(withoutAt("Compare @deep these", { start: 8, end: 13, query: "" })) //
      .toEqual(["Compare these", 8]);
    expect(withoutAt("@search", { start: 0, end: 7, query: "" })).toEqual([
      "",
      0,
    ]);
    expect(withoutAt("a @b\nc", { start: 2, end: 4, query: "" })).toEqual([
      "a \nc",
      2,
    ]);
  });
  it("finds tools by their name first, then by other words", () => {
    expect(labels("")).toEqual(items.map((item) => item.label));
    expect(labels("re")).toEqual(["Deep research", "Recordings"].reverse());
    expect(labels("deep res")).toEqual(["Deep research"]);
    expect(labels("w")).toEqual([
      "Watch",
      "Word document",
      "Deep research",
      "Search",
    ]);
    expect(labels("meet")).toEqual(["Recordings"]);
    expect(labels("avery")).toEqual([]);
  });
});
