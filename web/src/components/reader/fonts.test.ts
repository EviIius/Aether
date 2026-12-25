import { expect, test } from "vitest";
import type { WordBlock, WordParagraph } from "@/lib/files";
import { fontsFor } from "./fonts";

const words = (text: string, font: string, own?: string) =>
  ({
    type: "p",
    look: { font },
    runs: [{ text, ...(own && { font: own }) }],
  }) as unknown as WordParagraph;

test("a document's own fonts come first, those with the most letters before the rest", () => {
  const table = {
    type: "table",
    rows: [
      { cells: [{ blocks: [words("Peas and beans and more", "Papyrus")] }] },
    ],
  } as unknown as WordBlock;
  const { all, own } = fontsFor(
    [words("Beds", "Calibri"), words("Sow in May", "Calibri", "Arial"), table],
    "Calibri",
  );
  expect(all.slice(0, own)).toEqual(["Papyrus", "Arial", "Calibri"]);
  expect(all.slice(own)).toContain("Georgia");
  // None is there twice.
  expect(new Set(all).size).toBe(all.length);
});

test("an empty document offers its usual font, and the others", () => {
  const { all, own } = fontsFor([words(" ", "Cambria")], "Aptos");
  expect(all.slice(0, own)).toEqual(["Aptos"]);
  expect(all).toContain("Cambria");
});
