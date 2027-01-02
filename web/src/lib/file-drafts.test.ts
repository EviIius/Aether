import { describe, expect, it } from "vitest";
import fixtures from "@/design/fixtures/edits.json";
import {
  about,
  clipped,
  draftedChanges,
  named,
  numeric,
  rowsOf,
  sizeCopy,
  spoken,
  stepsCopy,
  type FileCell,
  type FileChange,
  type FilePiece,
  type FileResult,
} from "./file-drafts";
import type { AgentStep } from "./api";

const change = (patch: Partial<FileChange>): FileChange => ({
  id: 1,
  kind: "change",
  place: "",
  pieces: [],
  looks: [],
  cells: [],
  text: "",
  ...patch,
});
const cell = (
  name: string,
  after: string,
  head = "",
  patch: Partial<FileCell> = {},
): FileCell => ({
  cell: name,
  label: head,
  head,
  before: "",
  after,
  formula: "",
  ...patch,
});

describe("what a change is about", () => {
  it("names its place, and what comes or goes there", () => {
    const { word, sheet, slides } = fixtures as unknown as Record<
      string,
      { draft: { changes: FileChange[] } }
    >;
    expect(word.draft.changes.map(about)).toEqual([
      "Rent",
      "Rent",
      "House rules",
      "House rules",
      "House rules",
      "What's in the room",
    ]);
    expect(sheet.draft.changes.map(about)).toEqual(["", "Added row 7"]);
    expect(slides.draft.changes.map(about)).toEqual([
      "Slide 1",
      "Slide 2",
      "New slide after slide 2",
    ]);
    expect(
      about(
        change({
          kind: "remove",
          place: "Slide 3",
          looks: ["heading", "bullet"],
        }),
      ),
    ).toBe("Removed slide 3");
    expect(
      about(
        change({
          kind: "remove",
          place: "Budget, rows 4 to 6",
          cells: [cell("A4", "")],
        }),
      ),
    ).toBe("Removed rows 4 to 6 · Budget");
  });

  it("says it in words for someone who can't see the colours", () => {
    const { word, sheet, slides } = fixtures as unknown as Record<
      string,
      { draft: { changes: FileChange[] } }
    >;
    expect(word.draft.changes.map(spoken)).toEqual([
      "Change Rent",
      "Change Rent",
      "Add under House rules",
      "Change House rules",
      "Add under House rules",
      "Add under What's in the room",
    ]);
    expect(sheet.draft.changes.map(named)).toEqual([
      "October, Food",
      "Added row 7",
    ]);
    expect(sheet.draft.changes.map(spoken)).toEqual([
      "Change October, Food",
      "Added row 7",
    ]);
    expect(slides.draft.changes.map(spoken)).toEqual([
      "Change Slide 1",
      "Remove from Slide 2",
      "New slide after slide 2",
    ]);
  });
});

describe("rows as a table", () => {
  it("stands under its columns' headings, in their order", () => {
    const rows = rowsOf(
      change({
        kind: "add",
        place: "Rows 9 to 10",
        cells: [
          cell("B9", "12", "Size"),
          cell("A9", "C3", "Plot"),
          cell("AA9", "yes", ""),
          cell("A10", "D4", "Plot"),
          cell("B10", "9", "Size"),
        ],
      }),
    )!;
    expect(rows.heads).toEqual(["Plot", "Size", ""]);
    expect(rows.rows.map((row) => row.name)).toEqual(["9", "10"]);
    expect(
      rows.rows.map((row) => row.cells.map((one) => one?.after ?? null)),
    ).toEqual([
      ["C3", "12", "yes"],
      ["D4", "9", null],
    ]);
  });

  it("is a list for cells here and there, and for a column", () => {
    expect(
      rowsOf(change({ cells: [cell("A1", "1"), cell("B1", "2")] })),
    ).toBeNull();
    const column = ["F1", "F2", "F3"].map((name) => cell(name, "1"));
    expect(rowsOf(change({ kind: "add", cells: column }))).toBeNull();
    expect(
      rowsOf(change({ kind: "add", cells: [cell("F1", "1")] })),
    ).toBeNull();
  });

  it("knows a number when it sees one", () => {
    for (const text of ["12", "$1,280.00", "-4.5", "(3.20)", "12%", "€ 9"])
      expect(numeric(text), text).toBe(true);
    for (const text of ["", "C3", "12 March", "-", "$"])
      expect(numeric(text), text).toBe(false);
  });
});

describe("a long line", () => {
  const long = "word ".repeat(60).trim();
  const text = (pieces: FilePiece[]) =>
    clipped(pieces)
      .map((piece) => piece.text)
      .join("");

  it("is cut to the words beside what changes", () => {
    const shown = text([
      { kind: "same", text: `First ${long} ` },
      { kind: "out", text: "old" },
      { kind: "in", text: "new" },
      { kind: "same", text: ` ${long} last.` },
    ]);
    expect(shown.length).toBeLessThan(190);
    expect(shown).toMatch(/^… word .* word oldnew word .* word …$/);
    const middle = text([
      { kind: "in", text: "A" },
      { kind: "same", text: ` ${long} ` },
      { kind: "in", text: "B" },
    ]);
    expect(middle).toMatch(/^A word .* … .* word B$/);
  });

  it("stays whole when it's short, or all new", () => {
    const pieces: FilePiece[] = [
      { kind: "same", text: "The rent is " },
      { kind: "in", text: "$425" },
      { kind: "same", text: "." },
    ];
    expect(clipped(pieces)).toEqual(pieces);
    expect(clipped([{ kind: "in", text: long }])[0]!.text).toBe(long);
  });
});

it("only changes that were drafted bring a card", () => {
  const step = (patch: Partial<AgentStep>): AgentStep => ({
    tool: "edit_file",
    kind: "edit",
    label: "",
    detail: "",
    status: "done",
    result: "",
    offset: 0,
    ...patch,
  });
  expect(
    draftedChanges([
      step({ tool: "open_file" }),
      step({ status: "failed" }),
      step({}),
      step({ tool: "edit_cells" }),
      step({ tool: "edit_picture" }),
      step({ tool: "look_at_file" }),
      step({ tool: "web_search", kind: "search" }),
    ]),
  ).toBe(3);
});

it("says how large a result is", () => {
  const photo = { ref: "", name: "", bytes: 1_450_000, same: true };
  expect(
    sizeCopy({ ...photo, width: 3200, height: 2400 } as FileResult),
  ).toMatch(/^3,200 × 2,400 · 1\.4 MB$/);
  expect(sizeCopy({ ...photo, count: 1 } as FileResult)).toMatch(/^1 page · /);
  expect(sizeCopy({ ...photo, count: 12 } as FileResult)).toMatch(
    /^12 pages · /,
  );
  expect([stepsCopy(1), stepsCopy(3)]).toEqual(["1 step", "3 steps"]);
});
