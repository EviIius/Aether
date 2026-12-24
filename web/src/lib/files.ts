import { api, ApiError, type FileInfo } from "./api";
import type { components } from "./api-types";
import { ask } from "./ask";
import type { Moment } from "./meetings";
import type { AskedRecording } from "@/stores/asked";
import { useUI } from "@/stores/ui";

/** A reader reference: which file, as the server knows it (server/app/files/service.py). */
export const fileRef = {
  attachment: (id: string) => `attachment:${id}`,
  library: (id: string) => `library:${id}`,
  answer: (id: string, kind: "docx" | "xlsx") => `answer:${id}:${kind}`,
  form: (draftId: string) => `form:${draftId}`,
  doc: (id: string) => `doc:${id}`,
  /** Not a file: a recording, with its transcript and notes (MeetingBody.tsx). */
  recording: (id: string) => `recording:${id}`,
};

/** A file in Aether's own Files (edited in place). */
export type Doc = components["schemas"]["Doc"];

/** Whether the open file has changes not yet saved, how far it's scrolled, and in a
 * spreadsheet the cell that's selected (the reader keeps this up to date). */
export const readerState = {
  unsaved: false,
  place: null as { ref: string; top: number; left: number } | null,
  cell: null as {
    ref: string;
    sheet: number;
    r: number;
    c: number;
    /** The keyboard was in the grid. */
    typing?: boolean;
  } | null,
};

function forgetPlace() {
  readerState.place = null;
  readerState.cell = null;
}

async function giveUpChanges() {
  const yes = await ask({
    title: "Close without saving?",
    text: "Your changes to this file will be lost.",
    confirm: "Close",
    danger: true,
  });
  if (yes) readerState.unsaved = false;
  return yes;
}

/** Drafted changes to look at in the file, before they're applied. */
export type ReaderDraft = { id: string; message: string };

/** Open a file in the reader: beside the chat on a computer, full screen on a phone. With a
 * `draft` it's the file as its changes would leave it. */
export async function openFile(ref: string, name: string, draft?: ReaderDraft) {
  const open = useUI.getState().reader;
  if (open?.ref === ref && open.draft?.id === draft?.id) return;
  if (readerState.unsaved && !(await giveUpChanges())) return;
  if (open?.ref !== ref) forgetPlace();
  useUI.getState().set({ reader: { ref, name, draft } });
}

/** Open a recording in the reader: its notes, or at the moment something was said. Asked for
 * another moment of the open one, it goes there. */
export async function openRecording(id: string, name: string, moment?: Moment) {
  if (readerState.unsaved && !(await giveUpChanges())) return;
  forgetPlace();
  useUI.getState().set({
    reader: {
      ref: fileRef.recording(id),
      name,
      ...(moment && { moment: { ...moment, key: performance.now() } }),
    },
  });
}

/** Close the reader, asking first if there are unsaved changes. */
export async function closeReader() {
  if (readerState.unsaved && !(await giveUpChanges())) return;
  forgetPlace();
  useUI.getState().set({ reader: null });
}

const ASK = "aether:ask-about-file";
export type AskedFile = { ref: string; name: string };

/** Put the open file into the message box, to ask about it or have it changed. On a phone the
 * reader makes room for the chat. */
export function askAboutFile(file: AskedFile, close: boolean) {
  if (close) {
    forgetPlace();
    useUI.getState().set({ reader: null });
  }
  window.dispatchEvent(new CustomEvent<AskedFile>(ASK, { detail: file }));
}

const RECORDING = "aether:ask-about-recording";

/** Put a recording into the message box, to ask about it. */
export function askAboutRecording(recording: AskedRecording, close: boolean) {
  if (close) useUI.getState().set({ reader: null });
  window.dispatchEvent(
    new CustomEvent<AskedRecording>(RECORDING, { detail: recording }),
  );
}

export function onAskAboutRecording(
  listen: (recording: AskedRecording) => void,
) {
  const heard = (event: Event) =>
    listen((event as CustomEvent<AskedRecording>).detail);
  window.addEventListener(RECORDING, heard);
  return () => window.removeEventListener(RECORDING, heard);
}

export function onAskAboutFile(listen: (file: AskedFile) => void) {
  const heard = (event: Event) =>
    listen((event as CustomEvent<AskedFile>).detail);
  window.addEventListener(ASK, heard);
  return () => window.removeEventListener(ASK, heard);
}

const READABLE = new Set([
  ".docx",
  ".xlsx",
  ".csv",
  ".tsv",
  ".pptx",
  ".pdf",
  ".png",
  ".jpg",
  ".jpeg",
  ".gif",
  ".webp",
  ".txt",
  ".md",
  ".json",
  ".yaml",
  ".yml",
  ".html",
  ".css",
  ".js",
  ".ts",
  ".tsx",
  ".py",
  ".sql",
  ".sh",
  ".log",
  ".xml",
  ".toml",
]);

/** Whether the reader opens a file of this name. */
export function readable(name: string) {
  const dot = name.lastIndexOf(".");
  return dot > 0 && READABLE.has(name.slice(dot).toLowerCase());
}

export type Look = {
  b?: boolean;
  i?: boolean;
  u?: boolean;
  s?: boolean;
  color?: string;
  size?: number;
  font?: string;
  hl?: string;
  va?: "sup" | "sub" | "";
  /** Capitals, and room between the letters in points: on slides. */
  caps?: string;
  spacing?: number;
};

export type WordRun = Look & {
  text?: string;
  link?: string;
  rid?: string;
  anchor?: string;
  image?: string;
  width?: number;
  height?: number;
};

export type WordParagraph = {
  type: "p";
  id: string;
  heading: number;
  align: string;
  before: number;
  after: number;
  line: number;
  left: number;
  first: number;
  marker: string;
  level: number;
  look: Look;
  runs: WordRun[];
  locked: boolean;
};

export type WordTable = {
  type: "table";
  widths: number[];
  rows: {
    header: boolean;
    cells: {
      span: number;
      merged: boolean;
      fill: string;
      blocks: WordBlock[];
    }[];
  }[];
};

export type WordBlock = WordParagraph | WordTable;

export type WordModel = {
  kind: "word";
  version: string;
  file: FileInfo;
  page: {
    width: number;
    height: number;
    top: number;
    right: number;
    bottom: number;
    left: number;
  };
  base: { font: string; size: number };
  blocks: WordBlock[];
};

/** One cell: row, column (from 0), as shown, as typed, style index, kind. */
export type Cell = [number, number, string, string, number, string];

export type Sheet = {
  index: number;
  name: string;
  hidden: boolean;
  rows: number;
  cols: number;
  cells: Cell[];
  widths: Record<string, number>;
  heights: Record<string, number>;
  merged: [number, number, number, number][];
  frozen: [number, number];
  truncated: boolean;
};

export type SheetModel = {
  kind: "sheet";
  version: string;
  file: FileInfo;
  styles: {
    b?: boolean;
    i?: boolean;
    u?: boolean;
    color?: string;
    fill?: string;
    align?: "left" | "center" | "right";
    wrap?: boolean;
    date?: boolean;
  }[];
  sheets: Sheet[];
};

/** Sizes on a slide are in points, spaces before and after a paragraph too. */
export type SlideParagraph = {
  /** Without one it belongs to the deck's design and can't be typed into. */
  id: string;
  align: string;
  level: number;
  /** Its sign, or its number: "•", "3.". */
  bullet: string;
  bullet_color?: string;
  bullet_size?: number;
  bullet_font?: string;
  bullet_bold?: boolean;
  bullet_italic?: boolean;
  /** Read from right to left. */
  rtl?: boolean;
  size: number;
  title: boolean;
  runs: (Look & { text: string })[];
  locked: boolean;
  left: number;
  indent: number;
  before: number;
  after: number;
  /** Lines so many times as high as usual, or exactly so high (`leading`). */
  line?: number;
  leading?: number;
  /** How its words look when they say nothing. */
  color?: string;
  font?: string;
  bold?: boolean;
  italic?: boolean;
  caps?: string;
  spacing?: number;
};

/** The end of a line, as wide and long as so many of the line's widths. */
export type SlideArrow = { type: string; w: number; l: number };

export type SlideLine = {
  color: string;
  width: number;
  /** Drawn and not drawn, in widths of the line. */
  dash?: number[];
  head?: SlideArrow;
  tail?: SlideArrow;
};

/** What's written in a shape or a cell, and how it sits there. */
export type SlideWords = {
  anchor: "top" | "middle" | "bottom";
  /** Left, top, right, bottom. */
  insets: number[];
  paragraphs: SlideParagraph[];
  /** Made smaller by PowerPoint to fit. */
  scale?: number;
  /** Degrees, for words written upwards or downwards. */
  turned?: number;
  wrap?: boolean;
  columns?: number;
};

/** A picture that fills something, unless it's stretched over it: x, y, width and height in
 * points, and whether it lies there in tiles. */
export type SlideCover = { image?: string; put?: number[]; tiles?: boolean };

export type SlideCell = SlideWords &
  SlideCover & {
    fill: string;
    lines: Partial<Record<"l" | "t" | "r" | "b", SlideLine>>;
    /** Columns and rows it goes over. */
    span?: number;
    down?: number;
  };

export type SlideSeries = {
  name: string;
  color: string;
  values: (number | null)[];
  /** Where they stand, when they don't stand over categories. */
  x?: (number | null)[];
  /** The colours of single points, by their number. */
  colors?: Record<string, string>;
  /** What stands beside each point, in words. */
  labels?: string[];
  label_look?: Partial<SlideLetters>;
  /** The line around a bar or a slice. */
  edge?: { color: string; width: number };
  width?: number;
  /** How wide the dots on a line are, from their middle. */
  dot?: number;
  smooth?: boolean;
};

/** Series that are drawn the same way. */
export type SlidePlot = {
  kind: "bar" | "line" | "area" | "pie" | "scatter" | "radar";
  series: SlideSeries[];
  /** Bars that lie. */
  across?: boolean;
  stack?: "sum" | "share";
  gap?: number;
  overlap?: number;
  hole?: number;
  /** A radar's areas. */
  filled?: boolean;
  /** The first and the last point stand on the edges, not in the middle of their part. */
  edges?: boolean;
  /** Measured on the axis at the right. */
  second?: boolean;
};

export type SlideLetters = { size: number; bold: boolean; color: string };

export type SlideAxis = {
  hidden?: boolean;
  title?: string;
  grid?: boolean;
  /** From the other end. */
  back?: boolean;
  /** By how many degrees somebody turned its words, and their letters. */
  turn?: number;
  look?: Partial<SlideLetters>;
  /** The marks along it, in words. */
  ticks: [at: number, text: string][];
};

export type SlideChart = {
  title: string;
  title_look?: SlideLetters;
  size: number;
  font?: string;
  color: string;
  legend?: "l" | "t" | "r" | "b";
  legend_size?: number;
  /** Where somebody put it, and what it was put over: x, y, width and height. */
  legend_at?: number[];
  legend_over?: boolean;
  title_over?: boolean;
  /** Where the plots are: without what's written along the axes, or with it. */
  inner?: number[];
  outer?: number[];
  categories: string[];
  plots: SlidePlot[];
  value?: SlideAxis;
  second?: SlideAxis;
  across?: Partial<SlideAxis>;
};

export type SlideShape = Partial<SlideWords> &
  SlideCover & {
    type: "text" | "picture" | "line" | "table" | "chart" | "other";
    x: number;
    y: number;
    w: number;
    h: number;
    rotate: number;
    /** By how much its words are turned back. */
    upright?: number;
    flip?: string;
    /** Drawn by the slide's layout or master. */
    fixed?: boolean;
    placeholder?: string;
    fill?: string;
    gradient?: {
      stops: [at: number, color: string][];
      angle?: number;
      round?: number[];
    };
    line?: SlideLine;
    shadow?: string;
    /** Its outline: a rectangle without any of these. */
    radius?: number;
    paths?: { d: string; fill: boolean; stroke: boolean; shade?: number }[];
    alt?: string;
    /** What's written on a Windows drawing, line by line. */
    says?: string[];
    opacity?: number;
    /** Shares of the picture that are cut off: left, top, right, bottom. */
    cut?: number[];
    cols?: number[];
    rows?: { h: number; cells: SlideCell[] }[];
    head?: boolean;
    chart?: SlideChart;
    label?: string;
  };

export type SlidesModel = {
  kind: "slides";
  version: string;
  file: FileInfo;
  size: { width: number; height: number };
  slides: (SlideCover & {
    index: number;
    background: string;
    hidden?: boolean;
    shapes: SlideShape[];
    notes: string;
  })[];
};

/** The paragraphs of a slide that can be typed into, in text boxes and in tables. */
export const paragraphsOf = (slide: SlidesModel["slides"][number]) =>
  slide.shapes.flatMap((shape) =>
    [
      ...(shape.paragraphs ?? []),
      ...(shape.rows ?? []).flatMap((row) =>
        row.cells.flatMap((cell) => cell.paragraphs),
      ),
    ].filter((paragraph) => paragraph.id),
  );

export type TextModel = {
  kind: "text";
  version: string;
  file: FileInfo;
  text: string;
};

export type FileModel = WordModel | SheetModel | SlidesModel | TextModel;

export type ParagraphOp =
  | { op: "set"; id: string; runs: WordRun[] }
  | {
      op: "insert";
      after?: string;
      before?: string;
      id: string;
      runs: WordRun[];
    }
  | { op: "delete"; id: string };

const q = (ref: string) => `ref=${encodeURIComponent(ref)}`;

export const files = {
  info: (ref: string) => api<FileInfo>(`/files/info?${q(ref)}`),
  model: <T extends FileModel>(ref: string) => api<T>(`/files/model?${q(ref)}`),
  edit: (
    ref: string,
    version: string,
    change: {
      ops?: (ParagraphOp | SlideOp)[];
      edits?: unknown[];
      text?: string;
    },
  ) => api<FileInfo>("/files/edit", { ref, version, ...change }),
  revert: (ref: string) =>
    api<FileInfo>(`/files/edits?${q(ref)}`, undefined, "DELETE"),
  content: (ref: string, version?: string) =>
    `/api/files/content?${q(ref)}${version ? `&v=${version}` : ""}`,
  picture: (ref: string, name: string) =>
    `/api/files/picture?${q(ref)}&name=${encodeURIComponent(name)}`,
  download: (ref: string) => `/api/files/download?${q(ref)}`,
  /** A PDF or picture as saved in the reader. */
  async put(ref: string, version: string, data: Blob | Uint8Array) {
    const response = await fetch(
      `/api/files/content?${q(ref)}&version=${encodeURIComponent(version)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream" },
        body: data as BodyInit,
      },
    );
    const body = await response.json().catch(() => ({}));
    if (!response.ok)
      throw new ApiError(
        body?.error?.code ?? "save_failed",
        body?.error?.message ?? "Couldn't save the file.",
      );
    return body as FileInfo;
  },
};

/** Slides added, removed or moved (slides by their place, from 0). */
export type SlideOp =
  | { op: "add_slide"; after: number }
  | { op: "delete_slide"; slide: number }
  | { op: "move_slide"; slide: number; to: number };

/** Rows or columns that come before `at` (from 0), or go from there on. */
export type GridOp = {
  sheet: number;
  op: "insert_rows" | "delete_rows" | "insert_columns" | "delete_columns";
  at: number;
  count: number;
};

/** Files: Aether's own files. */
export const docs = {
  list: () => api<Doc[]>("/docs"),
  create: (kind: "word" | "sheet" | "slides", name = "") =>
    api<Doc>("/docs", { kind, name }),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api<Doc>("/docs/upload", form);
  },
  copy: (ref: string) => api<Doc>("/docs/copy", { ref }),
  rename: (id: string, name: string) =>
    api<Doc>(`/docs/${id}`, { name }, "PATCH"),
  remove: (id: string) => api<void>(`/docs/${id}`, undefined, "DELETE"),
};
