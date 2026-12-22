import { describe, it, expect } from "vitest";
import vectors from "../../../shared/citation_cases.json";
import {
  excerpt,
  normalize,
  plain,
  renderCitations,
  withoutMarks,
} from "./citations";
import type { Source } from "./api";
describe("citation normalization", () => {
  for (const v of vectors)
    it(v.in, () => expect(normalize(v.in, v.n)).toBe(v.out));
});
describe("marks in the text", () => {
  it.each([
    [
      "Yes [1][2] `x[9]` [1](https://a.b)",
      "Yes [cite](#cite-1-2) `x[9]` [1](https://a.b)",
    ],
    // After the punctuation, whatever space the model left.
    ["It rose [1].", "It rose. [cite](#cite-1)"],
    ["It rose [1] . After", "It rose. [cite](#cite-1) After"],
    ["He said “no” [2], then left", "He said “no”, [cite](#cite-2) then left"],
    ['She said "no [1]."', 'She said "no." [cite](#cite-1)'],
    // Neighbours become one.
    ["It rose [1], [2] and fell", "It rose [cite](#cite-1-2) and fell"],
    ["It rose [1] [2].", "It rose. [cite](#cite-1-2)"],
    // A word of the sentence stays put.
    ["According to [1], it rose", "According to [cite](#cite-1), it rose"],
    ["- [1]: the first", "- [cite](#cite-1): the first"],
    ["(see the table [1]).", "(see the table [cite](#cite-1))."],
    // But not every "on" is about the source.
    [
      "unless flash attention (`-fa`) is on [1][2]. Ollama",
      "unless flash attention (`-fa`) is on. [cite](#cite-1-2) Ollama",
    ],
    ["It is based on [1].", "It is based on [cite](#cite-1)."],
  ])("%s", (text, shown) => expect(renderCitations(text, 2)).toBe(shown));
  // An answer keeps the numbers its sources had; the ones it didn't use are gone.
  it("goes by the sources' numbers, not by how many there are", () => {
    const known = new Set([2, 7, 11]);
    expect(renderCitations("Up 0.4% [7][11]. Down [3]. Same [2].", known)).toBe(
      "Up 0.4%. [cite](#cite-7-11) Down. Same. [cite](#cite-2)",
    );
  });
  it("waits for the rest of one that's still arriving", () => {
    for (const tail of [" [", " [1", " [1]", " [1][", " [1], [2", "【1"])
      expect(renderCitations(`It rose${tail}`, 2, true)).toBe("It rose");
    expect(renderCitations("It rose [1]. Then", 2, true)).toBe(
      "It rose. [cite](#cite-1) Then",
    );
    expect(renderCitations("```\nx[1", 2, true)).toBe("```\nx[1");
  });
});
it("copies an answer without its marks, and leaves code alone", () =>
  expect(
    withoutMarks(
      "Up 0.4% [1], then `rows[0]` [2] . [1](https://a.b)\n```\na[1]\n```",
    ),
  ).toBe("Up 0.4%, then `rows[0]` . [1](https://a.b)\n```\na[1]\n```"));
it("reads a page's text without its markup", () => {
  expect(
    plain(
      "Home\nSign in\n# Nasdaq 100 today\nThe **index** closed at [21,408](https://a.b).\n| Open | 21,300 |\n|---|---|\n- Up 0.4% on the day",
    ),
  ).toBe(
    "Nasdaq 100 today. The index closed at 21,408. Open · 21,300. Up 0.4% on the day",
  );
});
it("shows the part of a source its sentence rests on", () => {
  const source = {
    passages: [
      { text: "Tokyo has many museums." },
      { text: "Paris is the capital of France." },
    ],
  } as Source;
  expect(excerpt(source, "French capital Paris").text).toContain("Paris");
  expect(excerpt(source, "zzz").text).toContain("Tokyo");
  const long = {
    passages: [
      {
        text: `${"Opening words about nothing in particular. ".repeat(12)}The index closed at 21,408 on Monday. ${"More words follow here. ".repeat(12)}`,
      },
    ],
  } as Source;
  const shown = excerpt(long, "It closed at 21,408.").text;
  expect(shown.startsWith("The index closed at 21,408")).toBe(true);
  expect(shown.length).toBeLessThanOrEqual(281);
  expect(shown.endsWith("…")).toBe(true);
  expect(
    excerpt({ passages: [{ text: "a".repeat(500) }] } as Source, "").text,
  ).toHaveLength(280);
});
