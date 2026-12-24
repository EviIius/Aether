import { describe, expect, it } from "vitest";
import { places, plain } from "./find";

const said = (text: string, words: string) =>
  places(text, words).map(([from, to]) => text.slice(from, to));

describe("words in a text", () => {
  it("are found without minding capitals, accents and kinds of quotes", () => {
    expect(said("Café, CAFE and cafés", "cafe")).toEqual([
      "Café",
      "CAFE",
      "café",
    ]);
    expect(
      said("Avery’s “plan” – and Blake's", 'avery\'s "plan" - and'),
    ).toEqual(["Avery’s “plan” – and"]);
    expect(said("Ærø and Straße", "straße")).toEqual(["Straße"]);
  });

  it("are found over what isn't seen, and where they stand", () => {
    // A hyphen where the word may break, an accent of its own, and two spaces.
    const text = "co\u00adoperation cafe\u0301s  the\u00a0plot";
    expect(said(text, "cooperation")).toEqual(["co\u00adoperation"]);
    expect(said(text, "cafés the plot")).toEqual([
      "cafe\u0301s  the\u00a0plot",
    ]);
    expect(places("one two two", "two")).toEqual([
      [4, 7],
      [8, 11],
    ]);
  });

  it("don't overlap, and nothing isn't looked for", () => {
    expect(places("aaaa", "aa")).toEqual([
      [0, 2],
      [2, 4],
    ]);
    expect(places("a b", " ")).toEqual([]);
    expect(places("a b", "")).toEqual([]);
  });

  it("keep their places beside letters of two signs", () => {
    const text = "🌱 Seeds and İstanbul 🌱 seeds";
    expect(said(text, "seeds")).toEqual(["Seeds", "seeds"]);
    expect(plain(text).text).toHaveLength(text.length);
  });
});
