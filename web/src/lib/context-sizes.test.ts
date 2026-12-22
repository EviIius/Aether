import { describe, expect, it } from "vitest";
import { contextSizes, moreRoom, sizeLabel } from "./context-sizes";

const model = (context_length: number, context_limit: number) => ({
  context_length,
  context_limit,
  context_max: 1_048_576,
});

describe("how big a context can be", () => {
  it("offers the biggest sizes the computer has room for", () => {
    expect(contextSizes(model(262_144, 524_288)).map(sizeLabel)).toEqual([
      "32K",
      "64K",
      "128K",
      "256K",
      "512K",
    ]);
    expect(contextSizes(model(8192, 16_384)).map(sizeLabel)).toEqual([
      "4K",
      "8K",
      "16K",
    ]);
    expect(sizeLabel(1_048_576)).toBe("1M");
  });

  it("knows the next size up, and when there is none", () => {
    expect(moreRoom(model(262_144, 524_288))).toBe(524_288);
    expect(moreRoom(model(200_000, 524_288))).toBe(262_144);
    expect(moreRoom(model(524_288, 524_288))).toBeUndefined();
    expect(moreRoom(undefined)).toBeUndefined();
  });
});
