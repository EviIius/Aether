import { describe, expect, it } from "vitest";
import { next, plainWords, Written } from "./written";

/** Feeds an answer a few characters at a time, as it's written. */
function write(content: string, step = 3) {
  const written = new Written();
  const seen: number[] = [];
  for (let at = step; at < content.length; at += step) {
    written.feed(content.slice(0, at), false);
    seen.push(written.sentences.length);
  }
  written.feed(content, true);
  return { written, seen, said: written.sentences.map((one) => one.text) };
}

describe("an answer while it's written", () => {
  it("is cut into sentences as they're finished", () => {
    const content =
      "Leasing means you rent the car. You pay less a month, about $300, and hand it back after 3.5 years. Buying costs more at first.";
    const { said, seen } = write(content);
    expect(said).toEqual([
      "Leasing means you rent the car.",
      "You pay less a month, about $300, and hand it back after 3.5 years.",
      "Buying costs more at first.",
    ]);
    // The first is there long before the last word.
    expect(seen.indexOf(1)).toBeLessThan(15);
    for (const step of [1, 2, 7, 40, 999])
      expect(write(content, step).said).toEqual(said);
  });
  it("doesn't stop at Dr. Avery or at 9 a.m.", () => {
    expect(write("Ask Dr. Avery. She's in from 9 a.m. to noon.").said).toEqual([
      "Ask Dr. Avery.",
      "She's in from 9 a.m. to noon.",
    ]);
  });
  it("says a list line by line, without its signs", () => {
    const { written, said } = write(
      "Three things:\n\n- **Soil**: two bags\n- Seeds, from [Larch](https://larch.example) [2]\n1. Water it\n\nThat's all.",
    );
    expect(said).toEqual([
      "Three things:",
      "Soil: two bags",
      "Seeds, from Larch",
      "1. Water it",
      "That's all.",
    ]);
    expect(new Set(written.sentences.map((one) => one.part)).size).toBe(5);
  });
  it("shows a table and code, and says so once", () => {
    const { said } = write(
      "Here you go.\n\n| Day | Rain |\n| --- | --- |\n| Monday | no |\n\nAnd the script:\n\n```python\nprint('hello. there.')\n# done\n```\n\nIt prints one line.",
    );
    expect(said).toEqual([
      "Here you go.",
      "There's a table on your screen.",
      "And the script:",
      "There's code on your screen.",
      "It prints one line.",
    ]);
  });
  it("doesn't read out a page he asked for", () => {
    const { written, said } = write(
      "# Tool library: how it works\n\n## Opening hours\n\nSaturday mornings. Bring your card.",
    );
    expect(written.page).toBe(true);
    expect(said).toEqual(["I'm writing it out. It's on your screen."]);
  });
  it("keeps words and drops marks", () => {
    expect(plainWords("It's *really* due **Friday** [1][3], at `noon`.")).toBe(
      "It's really due Friday, at noon.",
    );
    expect(plainWords("5 * 3 is 15 and snake_case stays")).toBe(
      "5 * 3 is 15 and snake_case stays",
    );
  });
});

describe("what's said in one go", () => {
  const { written } = write(
    "Yes, it does. It rains on Friday. Take a coat. Saturday is dry.\n\nSunday, too.",
  );
  const all = written.sentences;
  it("starts with one sentence, then takes what there is of the paragraph", () => {
    const [first, after] = next(all, 0)!;
    expect(first.text).toBe("Yes, it does.");
    const [second, last] = next(all, after)!;
    expect(second.text).toBe(
      "It rains on Friday. Take a coat. Saturday is dry.",
    );
    expect(second.rest).toBeGreaterThan(first.rest);
    expect(next(all, last)![0].text).toBe("Sunday, too.");
    expect(next(all, all.length)).toBeNull();
  });
});
