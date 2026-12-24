import { describe, expect, it } from "vitest";
import type { WordLevel } from "@/lib/files";
import { counted, gapOf, Signs } from "./lists";
import { numbered } from "./slide";

const level = (kind: string, text: string, more: Partial<WordLevel> = {}) => ({
  ...{ kind, text, start: 1 },
  ...more,
});
/** The signs of some paragraphs, each with its list and its level. */
const signs = (
  levels: (WordLevel | null)[],
  items: [string, number][],
  lists: ConstructorParameters<typeof Signs>[0]["lists"] = {
    1: { of: "0", is: 0 },
  },
) => {
  const count = new Signs({ lists, levels: [levels] });
  return items.map(([list, at]) => count.next(list, at));
};
const OUTLINE = [
  level("decimal", "%1."),
  level("lowerLetter", "%1.%2)"),
  level("lowerRoman", "%3"),
];

describe("the signs of lists", () => {
  it("count on every level, and begin again under the next one above", () => {
    const at = (...levels: number[]) =>
      levels.map((one) => ["1", one] as [string, number]);
    expect(signs(OUTLINE, at(0, 1, 1, 2, 0, 1))).toEqual([
      ...["1.", "1.a)", "1.b)", "i", "2.", "2.a)"],
    ]);
  });

  it("go on in a list of the same pattern, unless it says where it starts", () => {
    const lists = {
      1: { of: "0", is: 0 },
      2: { of: "0", is: 0 },
      3: { of: "0", is: 0, from: { 0: 5 } },
    };
    // The one that starts anew has a level that says so.
    const count = new Signs({
      lists: { ...lists, 3: { ...lists[3], is: 1 } },
      levels: [OUTLINE, [level("decimal", "%1.", { start: 5 })]],
    });
    const said = ["1", "1", "2", "3", "3"].map((list) => count.next(list, 0));
    expect(said).toEqual(["1.", "2.", "3.", "5.", "6."]);
  });

  it("count a level that's left out as if it was there", () => {
    expect(signs(OUTLINE, [["1", 1]])).toEqual(["1.a)"]);
    const free = [
      level("decimal", "%1."),
      level("decimal", "%2.", { restart: 0 }),
    ];
    expect(
      signs(free, [
        ["1", 0],
        ["1", 1],
        ["1", 0],
        ["1", 1],
      ]),
    ).toEqual([...["1.", "1.", "2.", "2."]]);
  });

  it("are what the list says where it doesn't count", () => {
    expect(
      signs(
        [level("bullet", "◦"), level("none", "Note:")],
        [
          ["1", 0],
          ["1", 1],
          ["1", 2],
          ["9", 0],
        ],
      ),
    ).toEqual(["◦", "Note:", "•", "•"]);
    const legal = [
      level("upperRoman", "Article %1"),
      level("decimal", "%1.%2", { legal: true }),
    ];
    expect(
      signs(legal, [
        ["1", 0],
        ["1", 1],
      ]),
    ).toEqual(["Article I", "1.1"]);
  });
});

describe("numbers", () => {
  it.each([
    [28, "lowerLetter", "bb"],
    [28, "upperLetter", "BB"],
    [1994, "upperRoman", "MCMXCIV"],
    [4, "lowerRoman", "iv"],
    [7, "decimalZero", "07"],
    [3, "numberInDash", "- 3 -"],
    [21, "ordinal", "21st"],
    [112, "ordinal", "112th"],
    [21, "cardinalText", "Twenty-one"],
    [30, "ordinalText", "Thirtieth"],
    [21, "ordinalText", "Twenty-first"],
    [105, "cardinalText", "One hundred five"],
    [3, "decimalEnclosedCircle", "③"],
    [12, "chineseCounting", "12"],
  ])("%i as %s", (value, kind, said) => {
    expect(counted(value, kind)).toBe(said);
  });

  it.each([
    [3, "alphaLcPeriod", "c."],
    [28, "alphaUcParenR", "AB)"],
    [4, "romanLcParenBoth", "(iv)"],
    [4, "arabicPlain", "4"],
    [4, "arabicPeriod", "4."],
  ])("%i on a slide as %s", (value, kind, said) => {
    expect(numbered(value, kind)).toBe(said);
  });
});

describe("the room after a sign", () => {
  it("goes to where the words begin, or to the next stop", () => {
    const shape = { left: 36, first: -18 };
    expect(gapOf("1.", shape, 11, 36)).toBe(18);
    // Too wide for that: to the next of the usual stops.
    expect(gapOf("1.1.1.", shape, 11, 36)).toBe(54);
    expect(
      gapOf("1.", { left: 0, first: 0, tabs: [[24, "left"]] }, 11, 36),
    ).toBe(24);
  });
});
