import { describe, expect, it } from "vitest";
import type { WordLine, WordShape } from "@/lib/files";
import { among } from "./neighbours";

const shape = (more: Partial<WordShape> = {}): WordShape => ({
  ...{ heading: 0, align: "", before: 0, after: 0, line: 1, left: 0 },
  ...{ first: 0, marker: "", level: 0, look: {} },
  ...more,
});
const table = { type: "table", apart: false } as const;
const above = (...given: Parameters<typeof among>) =>
  among(...given).map((one) => one.above);

describe("the room between paragraphs", () => {
  const text = shape({ before: 5, after: 8 });

  it("is the larger of the two, or both where a document adds them", () => {
    expect(above([text, text, shape({ before: 12 })])).toEqual([5, 8, 12]);
    expect(above([text, text], { adds: true })).toEqual([5, 13]);
  });

  it("goes over a table, but not one that's put somewhere else", () => {
    expect(above([text, table, text])).toEqual([5, 8, 5]);
    expect(above([text, { ...table, apart: true }, text])).toEqual([5, 0, 8]);
  });

  it("isn't there between two of a style that wants none", () => {
    const quiet = shape({
      before: 5,
      after: 5,
      contextual: true,
      style: "Quiet",
    });
    const all = among([text, quiet, quiet, text]);
    expect(all.map((one) => one.above)).toEqual([5, 8, 0, 5]);
    // It's still known what each asks for itself.
    expect(all.map((one) => one.after)).toEqual([8, 0, 5, 8]);
    expect(above([quiet, { ...quiet, style: undefined }])).toEqual([5, 5]);
  });

  it("is as on a web page where a paragraph wants that", () => {
    const web = shape({ before: 14, after: 14, auto: 3 });
    expect(above([web, web, web])).toEqual([0, 14, 14]);
    const item = { ...web, list: "1" };
    expect(above([text, item, item, web])).toEqual([5, 14, 0, 14]);
    expect(among([web], { cell: true })[0]!.after).toBe(0);
  });
});

describe("boxes around paragraphs", () => {
  const line: WordLine = { w: 1, color: "#FF0000" };
  const box = shape({ lines: { top: line, bottom: line, between: line } });
  const sides = (all: WordShape[]) =>
    among(all).map(({ lines, joined }) => [
      Object.keys(lines)
        .filter((side) => side !== "between")
        .join(" "),
      joined,
    ]);

  it("are one around several that have the same", () => {
    const open = shape({ lines: { top: line, bottom: line } });
    expect(sides([open, open, open])).toEqual([
      ["top", false],
      ["", true],
      ["bottom", true],
    ]);
    // With a line between them, if they ask for one.
    expect(sides([box, box])).toEqual([
      ["top", false],
      ["bottom top", true],
    ]);
  });

  it("are each its own where anything about them differs", () => {
    const own = [
      ["top bottom", false],
      ["top bottom", false],
    ];
    expect(sides([box, { ...box, left: 36 }])).toEqual(own);
    const blue = { ...line, color: "#0000FF" };
    expect(
      sides([box, { ...box, lines: { ...box.lines, top: blue } }]),
    ).toEqual(own);
  });
});
