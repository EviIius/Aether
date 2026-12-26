import { describe, expect, it } from "vitest";
import { sketches, writesSlides } from "./deck";

const TALK = `# Saving Water
Grow more food with **less** water

## Measure first
- Leaks hide in *old* hoses [2]
  - Look at the joints
- [x] Log watering times
Notes: Ask who has a rain barrel.
- Not on the slide

## Compare them
| Way | Water |
|---|---:|
| Drip | Low |

# Next steps

## Slide 5: What to do
1. [Buy timers](https://larch.example)
`;

describe("slides as their words say them", () => {
  it("has a title, slides and parts, and leaves out what's said to them", () => {
    const [title, first, table, part, last] = sketches(TALK);
    expect(title).toEqual({
      ...{ kind: "title", title: "Saving Water", rows: [] },
      lines: [{ text: "Grow more food with less water", level: 0, sign: "" }],
    });
    expect(first!.lines).toEqual([
      { text: "Leaks hide in old hoses", level: 0, sign: "•" },
      { text: "Look at the joints", level: 1, sign: "•" },
      { text: "Log watering times", level: 0, sign: "\u2611\ufe0e" },
    ]);
    expect(table!.rows).toEqual([
      ["Way", "Water"],
      ["Drip", "Low"],
    ]);
    expect(part).toMatchObject({ kind: "part", title: "Next steps" });
    expect(last).toMatchObject({
      ...{ kind: "slide", title: "What to do" },
      lines: [{ text: "Buy timers", level: 0, sign: "1." }],
    });
  });

  it("goes by the headings there are", () => {
    const kinds = (text: string) => sketches(text).map((one) => one.kind);
    expect(kinds("# Deck\n# One\n- a\n# Two\n- b")).toEqual([
      ...["title", "slide", "slide"],
    ]);
    expect(kinds("# Deck\n### One\n- a")).toEqual(["title", "slide"]);
    // As the file has it, too: a line under the title that's written as a heading.
    const [deck, one] = sketches("# Deck\n## What it's about\n## One\n- a");
    expect([deck!.lines[0]!.text, one!.title]).toEqual([
      ...["What it's about", "One"],
    ]);
    expect(sketches("Sure! Here it is:\n\n# De")).toEqual([
      { kind: "title", title: "De", lines: [], rows: [] },
    ]);
  });

  it("tells slides from a question back", () => {
    const files: "pptx"[] = ["pptx"];
    expect(writesSlides({ files, content: "Which garden?" })).toBe(false);
    expect(writesSlides({ files, content: "# Soil" })).toBe(true);
    expect(writesSlides({ files: ["docx"], content: "# Soil" })).toBe(false);
  });
});
