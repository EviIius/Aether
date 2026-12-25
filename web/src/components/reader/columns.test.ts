import { describe, expect, it } from "vitest";
import { pulled } from "./columns";

describe("a column that's pulled wider", () => {
  it("takes that from the next one", () => {
    expect(pulled([100, 100, 50], 1, 30, 400)).toEqual([130, 70, 50]);
    expect(pulled([100, 100, 50], 2, -40, 400)).toEqual([100, 60, 90]);
  });

  it("leaves both room for a letter", () => {
    expect(pulled([100, 100], 1, 500, 400)).toEqual([182, 18]);
    expect(pulled([100, 100], 1, -500, 400)).toEqual([18, 182]);
    // One that was narrower stays as it is.
    expect(pulled([10, 100], 1, -5, 400)).toEqual([10, 100]);
  });

  it("is the table's end: that stays between the margins", () => {
    expect(pulled([100, 100], 2, 50, 230)).toEqual([100, 130]);
    expect(pulled([100, 100], 2, -50, 230)).toEqual([100, 50]);
    // A table that's wider than its text already can only become narrower.
    expect(pulled([200, 100], 2, 50, 230)).toEqual([200, 100]);
  });
});
