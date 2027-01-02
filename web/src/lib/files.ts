import { api, ApiError, type FileInfo } from "./api";
import type { components } from "./api-types";
import { ask } from "./ask";
import type { Moment } from "./meetings";
import type { MathTree } from "@/components/reader/equations";
import type { AskedRecording } from "@/stores/asked";
import { useUI } from "@/stores/ui";

/** A reader reference: which file, as the server knows it (server/app/files/service.py). */
export const fileRef = {
  attachment: (id: string) => `attachment:${id}`,
  library: (id: string) => `library:${id}`,
  answer: (id: string, kind: "docx" | "xlsx" | "pptx") =>
    `answer:${id}:${kind}`,
  form: (draftId: string) => `form:${draftId}`,
  doc: (id: string) => `doc:${id}`,
  /** Not a file: a recording, with its transcript and notes (MeetingBody.tsx). */
  recording: (id: string) => `recording:${id}`,
};

/** The design that new presentations have, as a few slides to look at. */
export const DESIGN = "design";

/** A file in Aether's own Files (edited in place). */
export type Doc = components["schemas"]["Doc"];
export type FilePicture = components["schemas"]["FilePicture"];
/** What it was at some time before. */
export type DocVersion = components["schemas"]["DocVersion"];

/** Whether the open file has changes not yet saved, how far it's scrolled, and in a
 * spreadsheet the cell that's selected (the reader keeps this up to date). */
export const readerState = {
  unsaved: false,
  /** A file that saves itself: puts away what isn't there yet, and says whether it is. */
  finish: null as (() => Promise<boolean>) | null,
  place: null as { ref: string; top: number; left: number } | null,
  cell: null as {
    ref: string;
    sheet: number;
    r: number;
    c: number;
    /** How large it's looked at. */
    zoom?: number;
    /** The keyboard was in the grid. */
    typing?: boolean;
  } | null,
  /** How a document is looked at: how large, and without what tracked changes show. */
  look: null as {
    ref: string;
    zoom?: number;
    letters?: number;
    clean?: boolean;
  } | null,
};

function forgetPlace() {
  readerState.place = null;
  readerState.cell = null;
  readerState.look = null;
}

/** Whether what's open can be left: what's typed is there by then, or given up. */
export async function leaveReader() {
  if (!readerState.unsaved || (await readerState.finish?.())) return true;
  return giveUpChanges();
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
/** `at` is the change to begin with. */
export type ReaderDraft = { id: string; message: string; at?: number };

/** Open a file in the reader: beside the chat on a computer, full screen on a phone. With a
 * `draft` it's the file as its changes would leave it. */
export async function openFile(ref: string, name: string, draft?: ReaderDraft) {
  const open = useUI.getState().reader;
  if (open?.ref === ref && open.draft?.id === draft?.id) return;
  if (!(await leaveReader())) return;
  if (open?.ref !== ref) forgetPlace();
  useUI.getState().set({ reader: { ref, name, draft } });
}

/** Open a presentation at one of its slides, counted from 0. In an open one it goes there. */
export async function openSlide(ref: string, name: string, at: number) {
  if (useUI.getState().reader?.ref !== ref) {
    if (!(await leaveReader())) return;
    forgetPlace();
  }
  const slide = { at, key: performance.now() };
  useUI.getState().set({ reader: { ref, name, slide } });
}

/** Open a recording in the reader: its notes, or at the moment something was said. Asked for
 * another moment of the open one, it goes there. */
export async function openRecording(id: string, name: string, moment?: Moment) {
  if (!(await leaveReader())) return;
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
  if (!(await leaveReader())) return;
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
  ".docm",
  ".xlsx",
  ".xlsm",
  ".csv",
  ".tsv",
  ".pptx",
  ".pptm",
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
  /** Capitals, and room between the letters in points. */
  caps?: string;
  spacing?: number;
  /** How far it's raised, in points. */
  raised?: number;
  /** How wide its letters are drawn, against how wide they are. */
  wide?: number;
  /** The kind of line under it, when that's not a plain one. */
  under?: string;
  under_color?: string;
  /** A line around it. */
  framed?: WordLine;
};

/** What has been set of some letters since the document was opened. Nothing (null) if they're to
 * look as their paragraph does there. */
export type Inked = {
  size?: number | null;
  font?: string | null;
  color?: string | null;
  hl?: string | null;
};

/** What a run says that its paragraph doesn't: the font, the size or the colour it has of its
 * own. In text "\f" begins a new page and "\v" a new column. */
export type WordRun = Look & {
  text?: string;
  link?: string;
  rid?: string;
  anchor?: string;
  image?: string;
  width?: number;
  height?: number;
  alt?: string;
  /** A shape or a chart that stands among the words. */
  thing?: WordThing;
  /** A line across the text: how high, and how much of its width it takes. */
  rule?: { h: number; color: string; w?: number; share?: number };
  /** A number that's counted: of the page, of all pages, or of those in the section; or of the
   * slide. */
  field?: "page" | "pages" | "section" | "slide";
  /** The sign of a note: which one. In the note itself it's `noted`. */
  note?: number;
  noted?: boolean;
  /** Word last began a page here. */
  turn?: boolean;
  /** A tab to a place of its own in a header, and what fills it. */
  stop?: "left" | "center" | "right";
  leader?: string;
  /** What tracked changes put in, or took out: whose they are, and when. */
  new?: boolean;
  gone?: boolean;
  by?: number;
  when?: string;
  /** Which comment is about these words, or hangs here if there are none. */
  remark?: number;
  /** What it says of its look itself although its paragraph looks so, too; or that it isn't raised,
   * underlined or the like as that is. */
  own?: (keyof Look)[];
  /** In an edit: the letter of the opened document it looks like, by its paragraph and its place
   * in there ("p5:17"). */
  as?: string;
  /** And what's been set of it since. */
  set?: Inked;
  /** Something among the words that can't be typed in and is kept as it is, by its paragraph and
   * its place in there ("p5#2"). It counts as one letter, and what's seen of it is `held`. A
   * picture that was put there on the page has a plus before its name. */
  kept?: string;
  held?: WordRun[];
  /** A picture that can be made larger or smaller here; and how large one that's kept is now, in
   * points, once that has been said. */
  sizes?: boolean;
  box?: [number, number];
  /** An equation, and the side it stands at when it's on a line of its own. */
  math?: MathTree;
  block?: "left" | "center" | "right";
};

/** A comment beside the words, and what others answered. */
export type WordRemark = {
  by?: number;
  when?: string;
  text: string;
  done?: boolean;
  answers?: WordRemark[];
};

/** A border: its width in points, and how far it is from the words. */
export type WordLine = {
  w: number;
  color: string;
  style?: string;
  space?: number;
};
export type WordSide = "top" | "right" | "bottom" | "left";

/** Where something that floats is put, and how the words go around it. */
export type WordAt = {
  x?: number;
  y?: number;
  side_x?: string;
  side_y?: string;
  from_x: string;
  from_y: string;
  wrap: "none" | "square" | "above";
  beside?: string;
  pad?: number[];
  behind?: boolean;
  z?: number;
};

export type WordThing = {
  w: number;
  h: number;
  shapes: SlideShape[];
  at?: WordAt;
  /** The size its shapes are for, when it's been given another on the page. */
  drawn?: [number, number];
};

/** How a paragraph looks, whatever its words. */
export type WordShape = {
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
  right?: number;
  /** Lines this many points high, or at least that. */
  leading?: number;
  exact?: boolean;
  /** Stays on the page of what follows, or in one piece; begins a page; and may leave a line
   * alone on one. */
  keep?: boolean;
  whole?: boolean;
  fresh?: boolean;
  alone?: boolean;
  /** Its lines don't keep to the pages' own. */
  free?: boolean;
  rtl?: boolean;
  fill?: string;
  lines?: Partial<Record<WordSide | "between" | "bar", WordLine>>;
  /** Tab stops: where, which kind, and what leads there. */
  tabs?: [number, string, string?][];
  frame?: Partial<WordAt> & {
    drop?: number;
    margin?: boolean;
    w?: number;
    h?: number;
  };
  /** Its style, when that's not the usual one, and the list it's in. */
  style?: string;
  list?: string;
  /** As much room around it as on a web page: before it (1), after it (2). */
  auto?: number;
  /** No room between it and others of its style. */
  contextual?: boolean;
};

export type WordParagraph = WordShape & {
  type: "p";
  /** Empty for what's only shown: in a header, a note or a text box. */
  id: string;
  runs: WordRun[];
  locked: boolean;
  /** Tracked changes took all of it out. */
  gone?: boolean;
  /** How the marker looks, and how far from its start the words begin. */
  sign?: Look & { gap?: number; side?: string };
  /** How the mark at its end looks, where that's unlike its letters: a list's sign takes it. */
  end?: Look;
  things?: WordThing[];
};

/** A style to choose from: what follows a paragraph of it, if that's another, and how one looks
 * that says nothing else. `says` are the parts of that look (of its letters with a dot before)
 * that the style has itself, and not from the table it's used in. */
export type WordStyle = {
  id: string;
  name: string;
  next?: string;
  look: WordShape;
  says?: string[];
  /** For what's in a list. */
  listed?: boolean;
  /** Words that have it aren't seen. */
  hidden?: boolean;
};

/** One level of a list: how it's counted ("%1.%2" are the numbers in its sign), and how far in
 * its paragraphs are. */
export type WordLevel = {
  kind: string;
  text: string;
  start?: number;
  legal?: boolean;
  restart?: number;
  /** What's between the sign and the words, if not a tab. */
  then?: string;
  side?: string;
  left?: number;
  first?: number;
  tabs?: [number, string, string?][];
  look?: Look;
};

/** A list: the pattern it counts with, which levels it has, and where some of them start. */
export type WordList = {
  of: string;
  is: number;
  from?: Record<string, number>;
};

export type WordCell = {
  span: number;
  merged: boolean;
  fill: string;
  blocks: WordBlock[];
  /** How many rows it's high. */
  down?: number;
  lines?: Partial<Record<WordSide, WordLine>>;
  insets?: number[];
  anchor?: "center" | "bottom";
  turned?: number;
  /** Which of the document's `unders` it has: what its table's style says of the words in it. */
  under?: number;
};

/** How a cell looks, whatever is in it. */
export type CellFrame = Pick<
  WordCell,
  "lines" | "insets" | "anchor" | "under" | "turned"
> &
  Partial<Pick<WordCell, "fill">>;

export type WordRow = {
  header: boolean;
  cells: WordCell[];
  height?: number;
  exact?: boolean;
  /** Stays in one piece. */
  whole?: boolean;
  /** The column it begins in. */
  from?: number;
};

export type WordTable = {
  type: "table";
  /** Its name, if it's one of the document's own. */
  id?: string;
  /** Its rows and columns can only be changed in Word. */
  fixed?: boolean;
  /** Empty when the words say how wide the columns are. */
  widths: number[];
  rows: WordRow[];
  align?: "center" | "right";
  left?: number;
  /** Where on the page it's put, with the text around it. */
  at?: WordAt;
};

export type WordBlock = WordParagraph | WordTable;

export type WordPage = {
  width: number;
  height: number;
  top: number;
  right: number;
  bottom: number;
  left: number;
  header?: number;
  footer?: number;
};

export type WordSection = {
  /** The block after its last one. */
  to: number;
  page: WordPage;
  /** How it begins, when not on a new page. */
  start?: string;
  /** Each column's width and the room after it. */
  columns?: [number, number][];
  ruled?: boolean;
  /** The names of its headers and footers, by the pages they're for. */
  head?: Record<string, string>;
  foot?: Record<string, string>;
  /** Its first page has headers of its own. */
  first?: boolean;
  count?: { from?: number; kind?: string };
  anchor?: "center" | "bottom";
  lines?: Partial<Record<WordSide, WordLine>> & { page?: boolean };
  /** How far apart its lines are, as on ruled paper: in documents from East Asia. */
  grid?: number;
};

export type WordModel = {
  kind: "word";
  version: string;
  file: FileInfo;
  page: WordPage;
  base: { font: string; size: number };
  blocks: WordBlock[];
  /** How far apart tab stops are where a paragraph has none. */
  tab?: number;
  sections?: WordSection[];
  /** Headers and footers by name. */
  parts?: Record<string, WordBlock[]>;
  notes?: { mark: string; blocks: WordBlock[]; end?: boolean }[];
  /** How those are counted: at the foot of a page, and at the end. */
  counting?: { foot: string; end: string };
  /** Left and right pages have headers of their own. */
  facing?: boolean;
  /** Between two paragraphs there's the room under the one and that over the other, not only
   * the larger of the two. */
  adds?: boolean;
  /** The colour of the paper. */
  ground?: string;
  remarks?: WordRemark[];
  /** Who commented or changed something, by number. */
  people?: string[];
  /** What its paragraphs can look like: the first is the usual style. */
  styles?: WordStyle[];
  lists?: Record<string, WordList>;
  levels?: (WordLevel | null)[][];
  /** Which of those are the levels of a new list; how the cells of a new table look, two of its
   * first row and two of another, and how far in it begins; and the letters of a new link. */
  fresh?: Record<"bullet" | "number", number> & {
    table?: { rows: CellFrame[][]; left?: number };
    link?: Look;
  };
  /** The paragraphs that links go to which stay in the document. */
  places?: Record<string, string>;
  /** What the styles of its tables say of the words in their cells. */
  unders?: Partial<WordShape>[];
};

/** What more there is to a cell than its words. */
export type CellMore = {
  /** The text with the room its format leaves: a tab where the cell's spare width goes. */
  t?: string;
  /** The colour its number format gives it. */
  c?: string;
  /** What a formula gave, when that's no number. */
  as?: "s" | "b" | "e";
  /** Words with looks of their own. */
  runs?: [string, CellLook][];
  /** From a colour scale. */
  fill?: string;
  /** A data bar, in shares of the cell's width. */
  bar?: {
    from: number;
    to: number;
    color: string;
    flat?: boolean;
    /** The colour of the line around it. */
    edge?: string;
    axis?: number;
    /** It goes to the left. */
    back?: boolean;
  };
  /** One of a set of icons: "3Arrows:2". */
  icon?: string;
  /** Only the bar or the icon shows. */
  bare?: boolean;
  /** A formula nobody has worked out yet: it shows itself. */
  open?: boolean;
};

/** One cell: row, column (from 0), as shown, as typed, style index, kind, and what more there
 * is to it. */
export type Cell = [number, number, string, string, number, string, CellMore?];

/** A line of a border: thin, medium, thick, double, dashed…, and its colour. */
export type CellLine = [string, string];

/** How a cell looks, where that's not as the workbook's plain cells do. */
export type CellLook = {
  b?: boolean;
  i?: boolean;
  u?: boolean;
  /** Struck through. */
  s?: boolean;
  double?: boolean;
  font?: string;
  size?: number;
  color?: string;
  script?: "sup" | "sub";
  fill?: string;
  /** Left, right, top, bottom; down and up from corner to corner. */
  border?: Partial<Record<"l" | "r" | "t" | "b" | "dd" | "du", CellLine>>;
  align?: "left" | "center" | "right" | "justify" | "across";
  valign?: "top" | "center";
  wrap?: boolean;
  shrink?: boolean;
  indent?: number;
  /** Degrees upwards (down when negative); 255 is one letter under another. */
  turn?: number;
  /** Its numbers have a format of their own. */
  fixed?: boolean;
  date?: boolean;
  percent?: boolean;
};

export type PlainLetters = { font: string; size: number; color?: string };

/** A chart, a picture or shapes on a sheet: row, pixels into it, column, pixels into it. */
export type SheetThing = {
  at: [number, number, number, number];
  w: number;
  h: number;
  shapes: SlideShape[];
};

export type Sheet = {
  index: number;
  name: string;
  hidden: boolean;
  rows: number;
  cols: number;
  cells: Cell[];
  /** Pixels of a row and a column that don't say. */
  row?: number;
  col?: number;
  widths: Record<string, number>;
  heights: Record<string, number>;
  merged: [number, number, number, number][];
  frozen: [number, number];
  truncated: boolean;
  /** How many rows and columns it has, where that's more than what's shown. */
  more?: { rows?: number; cols?: number };
  /** Styles of whole rows and columns: their empty cells have a ground or lines too. */
  row_styles?: Record<string, number>;
  col_styles?: Record<string, number>;
  /** Rows as high as the words that break in them need. */
  fitted?: number[];
  drawings?: SheetThing[];
  /** A sheet that is one chart, its only drawing. */
  chart?: boolean;
  /** Row, column, and what was said there, by whom. */
  notes?: [number, number, [string, string][]][];
  /** Cells with a drop-down list: their corners, and what there is to choose. */
  choices?: [[number, number, number, number][], string[]][];
  /** Corners of the cells, and where they lead: an address, or "#Sheet2!A1". */
  links?: [number, number, number, number, string][];
  /** False without its grid. */
  grid?: boolean;
  /** The colour of its tab. */
  tab?: string;
};

export type SheetModel = {
  kind: "sheet";
  version: string;
  file: FileInfo;
  styles: CellLook[];
  /** The letters of cells that don't say. */
  plain?: PlainLetters;
  /** The sheet it was left on. */
  active?: number;
  sheets: Sheet[];
};

/** Sizes on a slide are in points, spaces before and after a paragraph too. */
/** So many points, or so much of a line. */
export type SlideSpace = { points?: number; share?: number };

/** What a level of a text on a slide says of its paragraphs, or one of those itself: only what it
 * does say. Something of its sign that's nothing (null) is as the first words after it have it. */
export type SlideSaid = {
  align?: string;
  rtl?: boolean;
  left?: number;
  indent?: number;
  line?: SlideSpace;
  before?: SlideSpace;
  after?: SlideSpace;
  /** None at all if it's empty. */
  bullet?: { char?: string; count?: string; from?: number };
  bullet_font?: string | null;
  bullet_color?: string | null;
  bullet_size?: number | null;
  run?: Look;
};

export type SlideParagraph = {
  /** Without one it belongs to the deck's design and can't be typed into. */
  id: string;
  align: string;
  level: number;
  /** Its sign, or its number: "•", "3.". How it's counted, and from where. */
  bullet: string;
  count?: [string, number];
  bullet_color?: string;
  bullet_size?: number;
  bullet_font?: string;
  bullet_bold?: boolean;
  bullet_italic?: boolean;
  /** Read from right to left. */
  rtl?: boolean;
  size: number;
  title: boolean;
  runs: (WordRun & { text: string })[];
  locked: boolean;
  /** What it says itself, and how the words will look that come to one without any. */
  own?: SlideSaid;
  end?: Look & Pick<WordRun, "as">;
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
  /** Made smaller by PowerPoint to fit, and its lines moved together by so much. */
  scale?: number;
  tighter?: number;
  /** Which of the deck's sets of levels its paragraphs are at, and what a table's style says of
   * the words in a cell besides. */
  levels?: number;
  base?: Look;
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
  /** Beside the slices of a pie, not on them. */
  label_at?: "out";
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
  /** By how many degrees a pie's first slice is turned from the top. */
  turn?: number;
  /** A radar's areas. */
  filled?: boolean;
  /** The first and the last point stand on the edges, not in the middle of their part. */
  edges?: boolean;
  /** Measured on the axis at the right. */
  second?: boolean;
};

export type SlideLetters = { size: number; bold: boolean; color: string };

/** The colour of a line in a chart, and its width in points. */
export type ChartLine = { color: string; width: number };

export type SlideAxis = {
  hidden?: boolean;
  title?: string;
  title_look?: Partial<SlideLetters>;
  grid?: boolean;
  grid_line?: ChartLine;
  /** The axis itself; false without one. */
  line?: ChartLine | false;
  /** Where it crosses the other one, when that's not at zero. */
  at?: number | "min" | "max";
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
    type: "text" | "picture" | "line" | "table" | "chart" | "art" | "other";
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
    /** What it is or is part of that stands on the slide by itself. */
    thing?: string;
    /** It's as high as its words. */
    grows?: boolean;
    /** What a line holds on to where it begins and where it ends. */
    start?: string;
    end?: string;
    placeholder?: string;
    /** What its layout asks for there, if that's something of its own. */
    prompt?: string;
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
    /** In a Word document: what's written in it, as the document has paragraphs. It may be as
     * high as those are. */
    blocks?: WordBlock[];
    fits?: boolean;
    /** Words drawn to fill their box. */
    text?: string;
    font?: string;
    bold?: boolean;
  };

/** Something on a slide of more than one shape, with the box around them, or that not everything
 * can be done to: its shapes stay as they are (`stiff`), it isn't to be moved (`still`), there
 * can't be another like it (`once`), or it's the picture of something else, without colours and
 * lines of its own (`plain`). */
export type SlideThing = {
  id: string;
  box?: Pick<SlideShape, "x" | "y" | "w" | "h" | "rotate" | "flip">;
  stiff?: boolean;
  still?: boolean;
  once?: boolean;
  plain?: boolean;
  /** It can't be in a group; it's one that can be taken apart. */
  lone?: boolean;
  parts?: boolean;
};

export type Slide = SlideCover & {
  index: number;
  background: string;
  hidden?: boolean;
  shapes: SlideShape[];
  notes: string;
  /** The colour of its links; the font of its titles, which numbers have, too; and the colours
   * of its theme: of its ground and its words, twice, and six to accent things with. After those
   * come five rows of variants, of the first two and of the six (colours.ts). */
  links?: string;
  major?: string;
  /** More of some that stand on it, and the set of levels that a new text box has. */
  things?: SlideThing[];
  plain?: number;
  palette?: string[];
  /** The one it's made from. */
  layout?: string;
};
/** What stands where on a slide: "Two Content". `master` is which design it's of, `type` the kind
 * PowerPoint has it for. */
export type SlideLayout = {
  id: string;
  name: string;
  type: string;
  master: number;
};
export type SlidesModel = {
  kind: "slides";
  version: string;
  file: FileInfo;
  size: { width: number; height: number };
  slides: Slide[];
  /** What a new slide can begin with. */
  layouts?: SlideLayout[];
  /** What the first one is numbered. */
  first?: number;
  /** What the nine levels say that its texts have, each set of them once. */
  levels?: SlideSaid[][];
};

/** The paragraphs of a slide that can be typed into, in text boxes and in tables. */
export const paragraphsOf = (slide: Slide) =>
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

/** Something that letters say of their look themselves. */
export type Plain = "b" | "i" | "u" | "s" | "size" | "font" | "color";

/** What's said of a paragraph's look in an edit: another style (which leaves only its side of
 * what it said itself), a side, a list with its level or none, how far in it begins, how far apart
 * its lines are, and whether there's a line across the page under it. A new list is called
 * "+bullet.1", "+number.1", or "+5.1" for one like list 5. */
export type Dress = {
  style?: string;
  /** What the letters of one that can't be typed in say no more. */
  plain?: Plain[];
  align?: string;
  list?: [string, number] | null;
  left?: number;
  first?: number;
  line?: number;
  rule?: boolean;
};

/** The same on a slide: the level it's at, the sign it has itself, or none, and how far in it
 * begins. Nothing (null) is as its level has it. */
export type SlideDress = {
  level?: number;
  sign?: "bullet" | "number" | "" | null;
  left?: number | null;
  first?: number | null;
  align?: string;
  line?: number;
};

/** A row or a cell of a table that's there, by its name ("t3.0.1"), or a new one like another. */
type GridCell = {
  is?: string;
  id?: string;
  like?: string;
  /** How many columns and rows it's over, if that's more than one. */
  span?: number;
  down?: number;
};
/** How a table is to stand: its rows, and the cells that begin in each. A new one ("+1") goes beside
 * something, as a paragraph does, and is like another of the document or as Word has them. */
export type TableOp = {
  op: "grid";
  id: string;
  after?: string;
  before?: string;
  outside?: number;
  like?: string;
  widths?: number[];
  rows: { is?: string; like?: string; cells: GridCell[] }[];
};

/** The rows and columns of a table on a slide, in points: which one of the opened deck each is, or
 * is like. Its cells are called by the row and the column they were in ("2.0"). */
export type SlideGrid = {
  cols: { is?: number; like?: number; w: number }[];
  rows: { is?: number; like?: number; h: number; cells: GridCell[] }[];
};

/** How a table and those in it look: their cells, row by row, and how wide their columns are; and
 * what its styles say of the words in them. */
export type TableLooks = {
  tables: { rows: CellFrame[][]; widths: number[] }[];
  unders: Partial<WordShape>[];
};

export type ParagraphOp =
  | TableOp
  /** `holds` are paragraphs that were joined to this one: what floats beside them hangs from it. */
  | { op: "set"; id: string; runs: WordRun[]; holds?: string[] }
  | { op: "look"; id: string; look: Dress | SlideDress }
  | {
      op: "insert";
      /** None of both where a document had nothing in it. */
      after?: string;
      before?: string;
      /** Beside the table it's in instead, when that many are one in the other. */
      outside?: number;
      /** The first in a cell that's new, too. */
      into?: string;
      /** It looks as this one does in everything, even if that's a heading. */
      like?: string;
      look?: Dress | SlideDress;
      holds?: string[];
      id: string;
      /** Without any it's in all as the one it's like. */
      runs?: WordRun[];
    }
  | { op: "delete"; id: string };

/** What stands on a slide: moved, made larger or turned; put there, by itself or like another; laid
 * over the others, from the lowest; and taken away. New ones are named by the page ("+1"). */
export type ThingOp =
  | ({ op: "put_thing"; id: string } & Stand)
  | ({
      op: "add_thing";
      id: string;
      slide: string;
      like?: string;
      picture?: string;
      /** The outline of a new shape (shapes.ts). */
      shape?: string;
    } & Stand)
  /** Things that are one from now on, from the lowest; and a group that's taken apart: what was in
   * it is named by where it was in there ("s0o7.2"), and `gone` of that is what's there no more. */
  | {
      op: "group";
      id: string;
      slide: string;
      all: string[];
      box: number[];
      turn?: number;
    }
  | { op: "ungroup"; id: string; gone?: string[] }
  | { op: "order_things"; slide: string; all: string[] }
  | { op: "drop_thing"; id: string };
type Stand = {
  /** x, y, width and height. */
  box?: number[];
  turn?: number;
  flip?: string;
  alt?: string;
  /** Shares of a picture that aren't seen: left, top, right, bottom. */
  cut?: number[];
  /** The ends of a line that hold on to nothing any more; and of one that's like another, what
   * each holds on to where that one does. */
  loose?: ("st" | "end")[];
  holds?: { start?: string; end?: string };
  /** The rows, columns and cells of a table, which is as large as those are. */
  grid?: SlideGrid;
  /** The colours it's filled with and has around it, "" for none, and how wide that is. */
  fill?: string;
  line?: string;
  width?: number;
};

const q = (ref: string) => `ref=${encodeURIComponent(ref)}`;

export const files = {
  info: (ref: string) => api<FileInfo>(`/files/info?${q(ref)}`),
  model: <T extends FileModel>(ref: string) => api<T>(`/files/model?${q(ref)}`),
  edit: (
    ref: string,
    version: string,
    change: {
      ops?: (ParagraphOp | SlideOp | ThingOp)[];
      edits?: unknown[];
      text?: string;
      base?: string;
      over?: boolean;
    },
  ) =>
    api<FileInfo>("/files/edit", { ref, version, ...change }, "POST", {
      surely: true,
    }),
  /** How a table of a document will look once it's been changed so, which isn't saved by this. */
  table: (
    ref: string,
    asked: { base: string; ops: ParagraphOp[]; table: number },
  ) => api<TableLooks>("/files/table", { ref, ...asked }),
  /** How the shapes of things on slides will look, by the names of those, and beside them the
   * `levels` that new ones have their words at: nothing is saved. */
  things: (ref: string, asked: { base: string; ops: (ThingOp | SlideOp)[] }) =>
    api<Record<string, SlideShape[]>>("/files/things", { ref, ...asked }),
  /** How new slides will look, by their names, and the levels their texts have. */
  slides: (ref: string, asked: { base: string; ops: SlideOp[] }) =>
    api<{ slides: Record<string, Slide>; levels: SlideSaid[][] }>(
      "/files/slides",
      { ref, ...asked },
    ),
  revert: (ref: string) =>
    api<FileInfo>(`/files/edits?${q(ref)}`, undefined, "DELETE"),
  /** Whose design new presentations have. */
  design: () =>
    api<components["schemas"]["DeckDesigned"]>("/files/design").then(
      ({ design }) => design,
    ),
  takeDesign: (ref: string) =>
    api<components["schemas"]["DeckDesign"]>("/files/design", { ref }, "PUT"),
  dropDesign: () => api<void>("/files/design", undefined, "DELETE"),
  content: (ref: string, version?: string) =>
    `/api/files/content?${q(ref)}${version ? `&v=${version}` : ""}`,
  picture: (ref: string, name: string) =>
    `/api/files/picture?${q(ref)}&name=${encodeURIComponent(name)}`,
  /** A picture, or a page of a PDF, made small. With `v` the app keeps it: what it's a look at
   * doesn't change under the same one. */
  look: (ref: string, wide: number, { page = 1, v = "" } = {}) =>
    `/api/files/look?${q(ref)}&wide=${wide}${page > 1 ? `&page=${page}` : ""}${v ? `&v=${encodeURIComponent(v)}` : ""}`,
  /** Hands over a picture that's put into a document: what the changes that do that call it, and
   * how large it is by itself, in points. */
  takePicture: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api<FilePicture>("/files/pictures", form);
  },
  taken: (name: string) => `/api/files/pictures/${encodeURIComponent(name)}`,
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

/** What a slide begins as: like one that was there when the deck was opened, as it was then, or with
 * a layout's places. After which one it comes says whether it has a number. */
export type SlideFrom =
  { like: string } | { layout: string | undefined; after?: string };
/** Slides made, taken away and put in order, by what they're called: their numbers (from 0) as the
 * deck was opened, and new ones "+1". */
export type SlideOp =
  | ({ op: "new_slide"; id: string } & SlideFrom)
  | { op: "drop_slide"; slide: string }
  | { op: "order_slides"; all: string[] };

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
  /** As it is, or as it was. */
  copy: (ref: string, version?: string) =>
    api<Doc>("/docs/copy", { ref, version }),
  /** What a file was before, from the newest. */
  versions: (ref: string) =>
    api<DocVersion[]>(`/docs/${ref.slice(4)}/versions`),
  restore: (ref: string, version: string) =>
    api<FileInfo>(
      `/docs/${ref.slice(4)}/versions/${version}/restore`,
      undefined,
      "POST",
    ),
  rename: (id: string, name: string) =>
    api<Doc>(`/docs/${id}`, { name }, "PATCH"),
  remove: (id: string) => api<void>(`/docs/${id}`, undefined, "DELETE"),
};
