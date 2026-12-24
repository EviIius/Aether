import { describe, expect, it } from "vitest";
import { divide, NOTES, type Atom, type Hole } from "./divide";

/** Pages 100 high, with ten lines of 10 on each. */
const room = () => ({ height: 100, spare: 0 });

/** A paragraph of so many lines. */
const words = (count: number, more: Partial<Atom> = {}): Atom => ({
  height: count * 10,
  above: 0,
  section: 0,
  lines: () => Array.from({ length: count }, () => 10),
  ...more,
});
const row = (height: number, more: Partial<Atom> = {}): Atom => ({
  height,
  above: 0,
  section: 0,
  wide: true,
  solid: true,
  ...more,
});

/** What each page begins with, as paragraph and line. */
const begins = (atoms: Atom[], spare = 0) =>
  divide(atoms, () => ({ height: 100, spare })).sheets.map(
    ({ atom, line, blank }) => (blank ? "blank" : `${atom}.${line}`),
  );

describe("where pages end", () => {
  it("has a page for a document without anything in it", () => {
    expect(begins([])).toEqual(["0.0"]);
  });

  it("goes on in the middle of a paragraph", () => {
    expect(begins([words(6), words(8)])).toEqual(["0.0", "1.4"]);
  });

  it("leaves no line alone on either side", () => {
    // Its last line would stand alone on the next page.
    expect(begins([words(6), words(5)])).toEqual(["0.0", "1.3"]);
    // Its first one would stand alone on this page.
    expect(begins([words(9), words(4)])).toEqual(["0.0", "1.0"]);
    expect(begins([words(9), words(4, { alone: true })])).toEqual([
      "0.0",
      "1.1",
    ]);
  });

  it("takes headings along, and paragraphs that stay in one piece", () => {
    const heading = words(1, { keep: true });
    expect(begins([words(8), heading, words(4)])).toEqual(["0.0", "1.0"]);
    expect(begins([words(6), words(6, { whole: true })])).toEqual([
      "0.0",
      "1.0",
    ]);
    // Not when nothing else is on the page.
    expect(begins([words(9, { keep: true }), words(4)])).toEqual([
      "0.0",
      "1.0",
    ]);
  });

  it("counts the room over a paragraph, but not at the top of a page", () => {
    const { places } = divide(
      [words(4), words(4, { above: 15 }), words(3, { above: 15 })],
      room,
    );
    expect(places.map(({ sheet, top }) => [sheet, top])).toEqual([
      [0, 0],
      [0, 55],
      [1, 0],
    ]);
  });

  it("begins a page where it's asked to, on the side it's asked to", () => {
    const chapter = (fresh: Atom["fresh"]) => words(2, { fresh, above: 12 });
    expect(begins([words(2), chapter("page")])).toEqual(["0.0", "1.0"]);
    expect(begins([words(2), chapter("even")])).toEqual(["0.0", "1.0"]);
    expect(begins([words(2), chapter("odd")])).toEqual(["0.0", "blank", "1.0"]);
    // After a break the room over it counts.
    const { places } = divide([words(2), chapter("page")], room);
    expect(places[1]).toMatchObject({ sheet: 1, top: 12 });
  });

  it("ends a page after a break", () => {
    expect(begins([words(4, { breaks: [1] })])).toEqual(["0.0", "0.2"]);
    expect(begins([words(2, { breaks: [1] }), words(2)])).toEqual([
      "0.0",
      "1.0",
    ]);
  });

  it("ends a page where Word did, when that's close by", () => {
    // A line earlier than it would have to.
    expect(begins([words(30, { turns: [9] })])[1]).toBe("0.9");
    // Far too early: the letters are of another size here.
    expect(begins([words(30, { turns: [5] })])[1]).toBe("0.10");
    // A line later, when the page may be longer by that much.
    expect(begins([words(30, { turns: [11] })], 12)[1]).toBe("0.11");
    expect(begins([words(30, { turns: [11] })], 2)[1]).toBe("0.10");
  });

  it("parts rows that are higher than a few lines", () => {
    const { sheets } = divide(
      [words(5), row(160, { cut: true, head: 20 })],
      room,
    );
    expect(sheets.map(({ atom, line }) => [atom, line])).toEqual([
      [0, 0],
      [1, 50],
      [1, 130],
    ]);
    // Its first row is repeated on each page it goes on on.
    expect(sheets[2]!.used).toBe(50);
    // There's no room for a line of it at the foot.
    expect(begins([words(9), row(160, { cut: true })])[1]).toBe("1.0");
    expect(begins([words(9), row(30)])).toEqual(["0.0", "1.0"]);
  });

  it("keeps room for the notes at the foot of their page", () => {
    const noted = words(3, { notes: [{ line: 1, height: 20 }] });
    const { sheets } = divide([noted, words(12, { alone: true })], room);
    // Ten lines less the note, and the line over it.
    expect(sheets[1]).toMatchObject({ atom: 1, line: 3 });
    expect(sheets[0]).toMatchObject({ used: 60, notes: 20 });
    expect(60 + 20 + NOTES).toBeLessThanOrEqual(100);
  });

  it("goes under what's in the way", () => {
    const hole = (more: Partial<Hole> = {}) => ({
      holes: (_: number, top: number) => [
        { top: top + 10, end: top + 40, ...more },
      ],
    });
    // The first line is over it, the others under it.
    const { sheets } = divide([words(3, hole())], room);
    expect(sheets[0]!.used).toBe(60);
    // Words go beside something that's narrow, a table doesn't.
    const beside = [words(1, hole({ part: true })), words(2)];
    expect(divide(beside, room).sheets[0]!.used).toBe(30);
    const { places } = divide([beside[0]!, row(20)], room);
    expect(places[1]).toMatchObject({ top: 10, under: 40 });
  });

  it("sends what hangs over its own paragraph on with that", () => {
    // At the top of the page, whatever stands there: once it's known, the page is filled anew.
    const over = words(1, {
      holes: () => [{ top: 0, end: 30, fixed: true }],
    });
    const { sheets, places } = divide([words(4), over], room);
    expect(places.map(({ top }) => top)).toEqual([0, 70]);
    expect(sheets).toHaveLength(1);
    // Around it there's no room for its own paragraph: both go on the next page.
    expect(begins([words(8), over])).toEqual(["0.0", "1.0"]);
  });

  it("gives columns what's left of the page", () => {
    const asked: number[] = [];
    const columns = (left: number) => {
      asked.push(Math.floor(left));
      return Math.min(left, 45);
    };
    const { places } = divide(
      [words(3), row(500, { columns }), words(2)],
      room,
    );
    expect(asked).toEqual([70]);
    expect(places[2]).toMatchObject({ sheet: 0, top: 75 });
  });
});
