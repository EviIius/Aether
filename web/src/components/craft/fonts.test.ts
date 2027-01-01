import { describe, expect, test } from "vitest";
import type { CraftFont } from "@/lib/craft";
import { absent, fontNamed, namesIn, offered } from "./fonts";

const font = (name: string, family = name): CraftFont => ({
  name,
  family,
  files: [],
});

describe("the fonts to choose from", () => {
  test("are the usual ones that are there, and one of each family", () => {
    const { usual, all, kinds } = offered([
      font("Avenir Next Medium", "Avenir Next"),
      font("Avenir Next"),
      font("Georgia"),
      font("Hoefler Text"),
      font("Iowan Light", "Iowan"),
    ]);
    // Those with a twin are always there, and Aptos only if the Mac has it.
    expect(usual).toEqual([
      ...["Arial", "Calibri", "Cambria", "Courier New", "Georgia"],
      "Times New Roman",
    ]);
    expect(all).toEqual(["Avenir Next", "Hoefler Text", "Iowan Light"]);
    expect(kinds).toEqual(["Avenir Next Medium"]);
  });

  test("are found whatever the case they're written in", () => {
    const fonts = [font("Avenir Next")];
    expect(fontNamed("avenir next", fonts)?.name).toBe("Avenir Next");
    expect(fontNamed("Avenir", fonts)).toBeUndefined();
  });
});

describe("the fonts a file names that aren't there", () => {
  const said = {
    missing: [
      { font: "Calibri", metricCompatible: true, shownAs: ["Carlito"] },
      { font: "Larch Sans", metricCompatible: false, shownAs: ["Inter"] },
      {
        font: "Aptos",
        metricCompatible: false,
        shownAs: ["Inter"],
        download: { url: "https://larch.example/aptos" },
      },
    ],
  };

  test("are told apart from those with a twin, and those the Mac has", () => {
    expect(absent(namesIn(said), [font("Larch Sans")])).toEqual([
      { font: "Aptos", as: "Inter", url: "https://larch.example/aptos" },
    ]);
  });

  test("are none when the editor says something else", () => {
    expect(namesIn(null)).toEqual([]);
    expect(namesIn(["Calibri"])).toEqual([]);
    expect(namesIn({ missing: "Calibri" })).toEqual([]);
  });
});
