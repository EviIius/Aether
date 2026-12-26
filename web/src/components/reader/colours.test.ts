import { describe, expect, it } from "vitest";
import deck from "@/design/fixtures/deck.json";
import { contrast, inksOf, paintsOf, seenOn } from "./colours";

/** What the server says: ten colours of a theme, and then five rows of variants of eight. */
const { palette } = deck.model.slides[0]!;

describe("how colours stand on each other", () => {
  it("goes from the same to black on white", () => {
    expect(contrast("#1F6FB8", "#1F6FB8")).toBe(1);
    expect(contrast("#000000", "#FFFFFF")).toBeCloseTo(21);
    expect(contrast("#FFFFFF", "#767676")).toBeCloseTo(4.54, 2);
  });

  it("finds the one of a slide's two that is seen better", () => {
    expect(seenOn("#FFF2CC", ["#FFFFFF", "#1F2937"])).toBe("#1F2937");
    expect(seenOn("#1F3864", ["#FFFFFF", "#1F2937"])).toBe("#FFFFFF");
    // A dark theme writes in what is its lighter one.
    expect(seenOn("#1F3864", ["#101820", "#F4F6F8"])).toBe("#F4F6F8");
    expect(seenOn("#FFF2CC")).toBe("#000000");
  });
});

describe("the colours to choose from", () => {
  it("are eight of a theme with five variants of each to fill something with", () => {
    const all = paintsOf(palette);
    expect(all).toHaveLength(48);
    expect(new Set(all.map(([, name]) => name)).size).toBe(48);
    expect(all.slice(0, 3)).toEqual([
      [palette[0], "Background"],
      [palette[1], "Text"],
      [palette[4], "Accent 1"],
    ]);
    // Under white and black there are grays, as PowerPoint calls them.
    expect(all[8]).toEqual(["#F2F2F2", "Background, darker 5%"]);
    expect(all[9]).toEqual(["#808080", "Text, lighter 50%"]);
    expect(all[10]![1]).toBe("Accent 1, lighter 80%");
    expect(all[42]![1]).toBe("Accent 1, darker 50%");
  });

  it("are called by how light they are", () => {
    const names = (colour: string) =>
      paintsOf([colour, "#000000", ...Array(8).fill("#808080"), ...palette])
        .filter((_, at) => at >= 8 && at % 8 === 0)
        .map(([, name]) => name.replace("Background, ", ""));
    expect(names("#E8E8E8").slice(0, 2)).toEqual(["darker 10%", "darker 25%"]);
    expect(names("#0E2841").slice(0, 2)).toEqual([
      "lighter 90%",
      "lighter 75%",
    ]);
    expect(names("#4472C4").slice(2, 4)).toEqual(["lighter 40%", "darker 25%"]);
  });

  it("are those without variants for letters", () => {
    expect(inksOf(palette).map(([, name]) => name)).toEqual([
      "Automatic",
      "Background",
      ...[1, 2, 3, 4, 5, 6].map((at) => `Accent ${at}`),
    ]);
    expect(inksOf()).toEqual([]);
    expect(paintsOf([])).toEqual([]);
  });
});
