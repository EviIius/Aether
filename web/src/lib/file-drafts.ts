import { api, type AgentStep } from "./api";
import type { components } from "./api-types";
import { fileSize } from "./file-kinds";

/* Changes a model drafted to a file (server/app/edits). Nothing in the file changes before
   they're applied: these are the words and the shapes its review card and the reader show. */

type Schemas = components["schemas"];
export type FileDraft = Schemas["FileDraft"];
export type FileChange = Schemas["FileChange"];
export type FileCell = Schemas["FileCell"];
export type FilePiece = Schemas["FilePiece"];
export type FilePreview = Schemas["FilePreview"];
/** A part of a sheet where it's to be seen what steps come to. */
export type FileView = Schemas["FileView"];
/** What steps on a picture or a PDF come to (SPEC §F28). */
export type FileResult = Schemas["FileResult"];

export const fileDrafts = {
  of: (message: string) =>
    api<FileDraft[]>(`/edits?message_id=${encodeURIComponent(message)}`),
  /** With `brief` only the parts of a spreadsheet that its steps are about. */
  preview: (id: string, keep: number[], brief = false) =>
    api<FilePreview>(`/edits/${id}/preview`, { keep, brief }),
  /** With `as_new` it's kept as a file of its own. */
  apply: (id: string, keep: number[], as_new = false) =>
    api<FileDraft>(`/edits/${id}/apply`, { keep, new_file: as_new }),
  result: (id: string, keep: number[]) =>
    api<FileResult>(`/edits/${id}/result`, { keep }),
  undo: (id: string) => api<FileDraft>(`/edits/${id}/undo`, {}),
  dismiss: (id: string) => api<FileDraft>(`/edits/${id}/dismiss`, {}),
  restore: (id: string) => api<FileDraft>(`/edits/${id}/restore`, {}),
};

/** Whether later answers add to a draft of this kind of file as long as it isn't applied. */
export const goesOn = (draft: FileDraft) =>
  ["sheet", "image", "pdf"].includes(draft.kind);

/** Tools that only show a model a file. */
export const LOOKS = new Set(["open_file", "look_at_file"]);

/** How often an answer drafted changes to files so far. */
export const draftedChanges = (steps: AgentStep[]) =>
  steps.filter(
    (step) =>
      step.kind === "edit" && !LOOKS.has(step.tool) && step.status === "done",
  ).length;

const counted = (count: number, one: string) =>
  `${count.toLocaleString()} ${one}${count === 1 ? "" : "s"}`;

export const changesCopy = (count: number) => counted(count, "change");
export const stepsCopy = (count: number) => counted(count, "step");

/** How large a result is: "1,200 × 800 · 1.4 MB", "4 pages · 230 KB". */
export const sizeCopy = (result: FileResult) =>
  [
    result.count
      ? counted(result.count, "page")
      : `${(result.width ?? 0).toLocaleString()} × ${(result.height ?? 0).toLocaleString()}`,
    fileSize(result.bytes),
  ].join(" · ");

const low = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

/** What a change does and where, in a few words: "Rent", "Added row 7", "New slide after
 * slide 2". */
export function about(change: FileChange): string {
  const place = change.place ?? "";
  if (change.text) return place;
  const [cell] = change.cells ?? [];
  // A row of a document's table: the table's heading says where, its columns say what.
  if (cell && !cell.cell) return place.replace(/,? ?table row \d+$/i, "");
  if (cell && change.kind !== "change" && place) {
    const [, sheet, rows] = /^(.*), ((?:row|column)s? .+)$/.exec(place) ?? [];
    return (
      `${change.kind === "add" ? "Added" : "Removed"} ${rows ?? low(place)}` +
      (sheet ? ` · ${sheet}` : "")
    );
  }
  if (change.kind === "remove" && /^Slide \d+$/.test(place))
    return (change.looks?.length ?? 0) > 1 ? `Removed ${low(place)}` : place;
  return place;
}

/** What one change is about, on its own: a step in its words, cells by what they stand for. */
export function named(change: FileChange): string {
  if (change.text) return change.text;
  const [first] = change.cells ?? [];
  const words = about(change);
  if (first?.cell && !/^(Added|Removed) /.test(words))
    return first.label || first.cell;
  return words || "Change";
}

/** The same for someone who doesn't see which words are green or struck through. */
export function spoken(change: FileChange): string {
  if (change.text) return change.text;
  const words = named(change);
  if (/^(Added|Removed|New) /.test(words)) return words;
  if (change.kind === "change" || change.cells?.[0]?.cell)
    return `Change ${words}`;
  return `${change.kind === "add" ? "Add under" : "Remove from"} ${words}`;
}

const EDGE = 70;
/** Words of an unchanged stretch that are kept beside a change, whole. */
function beside(text: string, side: "start" | "end") {
  if (side === "start") {
    const cut = text.slice(0, EDGE);
    const space = cut.lastIndexOf(" ");
    return (space > EDGE / 2 ? cut.slice(0, space) : cut).trimEnd() + " … ";
  }
  const cut = text.slice(-EDGE);
  const space = cut.indexOf(" ");
  return " … " + (space >= 0 && space < EDGE / 2 ? cut.slice(space + 1) : cut);
}

/** A long line around a small change is cut to the words beside it. */
export function clipped(pieces: FilePiece[]): FilePiece[] {
  if (!pieces.some((piece) => piece.kind !== "same")) return pieces;
  return pieces.map((piece, index) => {
    if (piece.kind !== "same" || piece.text.length <= EDGE * 2 + 20)
      return piece;
    const first = index === 0;
    const last = index === pieces.length - 1;
    const text = first
      ? beside(piece.text, "end").trimStart()
      : last
        ? beside(piece.text, "start").trimEnd()
        : beside(piece.text, "start") + beside(piece.text, "end").slice(3);
    return { ...piece, text };
  });
}

export type RowsTable = {
  heads: string[];
  rows: { name: string; cells: (FileCell | undefined)[] }[];
};

/** Rows that come or go, as the rows of a table; null for cells here and there. */
export function rowsOf(change: FileChange): RowsTable | null {
  const cells = change.cells ?? [];
  if (change.kind === "change" || cells.length < 2) return null;
  if (cells.every((cell) => !cell.cell)) {
    const heads = cells.map((cell) => cell.head ?? "");
    return { heads, rows: [{ name: "", cells }] };
  }
  const rows = new Map<number, Map<string, FileCell>>();
  const columns = new Map<string, string>();
  for (const cell of cells) {
    const [, column, row] = /^([A-Z]+)(\d+)$/.exec(cell.cell) ?? [];
    if (!column) return null;
    const line = rows.get(Number(row)) ?? new Map<string, FileCell>();
    rows.set(Number(row), line.set(column, cell));
    columns.set(column, columns.get(column) || (cell.head ?? ""));
  }
  if (rows.size * 2 > cells.length) return null;
  const names = [...columns.keys()].sort(
    (a, b) => a.length - b.length || a.localeCompare(b),
  );
  return {
    heads: names.map((name) => columns.get(name)!),
    rows: [...rows]
      .sort(([a], [b]) => a - b)
      .map(([row, line]) => ({
        name: String(row),
        cells: names.map((name) => line.get(name)),
      })),
  };
}

/** Whether a cell's text is a number, a price, a share or a formula's result: set right. */
export const numeric = (text: string) =>
  /^[-+(]?[$€£]?\s?[\d.,]+\s?%?\)?$/.test(text.trim()) && /\d/.test(text);
