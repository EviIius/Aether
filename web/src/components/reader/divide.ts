import { LEAST } from "./cut";

/** Where the pages of a document end. Its paragraphs and table rows come measured, as they'd
 * stand on one endless page, and go on pages as Word puts them there: a heading stays with what
 * follows, a paragraph leaves no single line behind, what says so begins a new page, and nothing
 * stands where a picture does. */

/** A stretch of a page that words can't use, from where the page's text begins. */
export type Hole = {
  top: number;
  end: number;
  /** Only a part of the text's width: a table can't stand beside it, words can. */
  part?: boolean;
  /** Is there wherever the paragraph is that it belongs to, also over that one. */
  fixed?: boolean;
};

/** A paragraph, a row, or whatever else stands in the flow of a document. */
export type Atom = {
  /** Its height, and the room over it, which counts for nothing at the top of a page. */
  height: number;
  above: number;
  /** The room over it where it begins a page because it should, when that's another. */
  over?: number;
  /** The heights of its lines, for one that may be on two pages. */
  lines?: () => number[];
  /** Goes on the page of what follows; stays in one piece; begins a page, and which one. */
  keep?: boolean;
  whole?: boolean;
  fresh?: "page" | "odd" | "even";
  /** One of its lines may stand alone. */
  alone?: boolean;
  /** Can't stand beside something: a table. */
  wide?: boolean;
  /** Goes under what's in its way as a whole, not only its lines: a table, or an empty line. */
  solid?: boolean;
  /** The lines that notes hang from, and how high each note is at the foot of the page. */
  notes?: { line: number; height: number }[];
  /** What hangs from it, when it begins so far down on a page. */
  holes?: (sheet: number, top: number) => Hole[];
  /** Lines that Word last began a page with. */
  turns?: number[];
  /** Lines a page ends after. */
  breaks?: number[];
  /** How much is repeated over it when a page begins with it: a table's first row. */
  head?: number;
  /** Can be cut anywhere: a row that goes on on the next page. Its "lines" are pixels. */
  cut?: boolean;
  /** Text in columns: how much it takes of what's left of the page. */
  columns?: (room: number) => number;
  section: number;
};

export type Sheet = {
  /** What it begins with. */
  atom: number;
  line: number;
  /** Its first paragraph keeps the room above it, as after a break somebody made. */
  hard: boolean;
  /** How much of its height is filled, and the height of what comes first on the next page. */
  used: number;
  next: number;
  /** How far down the thing begins that goes on on the next page. */
  offset: number;
  /** What the notes at its foot take. */
  notes: number;
  /** Left empty, so that a chapter begins on the right-hand page. */
  blank?: boolean;
};

/** The page something begins on, and how far down. What had to go under something as a whole is
 * further down than that. */
export type Place = { sheet: number; top: number; under?: number };

/** Where a page may end earlier than it must because it does in Word: from this share of it.
 * And how much longer than it is it may be, if there's nothing at its foot. */
const EARLY = 0.88;
export const LATE = 0.035;
/* A browser measures in 64ths, give or take a little. These lie between two of them, so that what
   ends just there isn't sometimes over it and sometimes not. */
/** What Word lets a line stand out at the foot before it goes on the next page: about 0.75. */
const SPILL = 48.5 / 64;
/** And over what's in its way. */
const TOUCH = 32.5 / 64;
export const NOTES = 14; // The line over the notes, and the room around it.
/** How often a page is filled again because of what hangs over its paragraph. */
const TRIES = 12;

/** How high a page's text may be, and how much higher than that at most. */
export type Room = { height: number; spare: number };

const EMPTY = {
  atom: 0,
  line: 0,
  hard: true,
  used: 0,
  next: 0,
  offset: 0,
  notes: 0,
};

export function divide(
  atoms: Atom[],
  room: (sheet: number, section: number) => Room,
  first = 1,
): { sheets: Sheet[]; places: Place[] } {
  const sheets: Sheet[] = [];
  const places: Place[] = [];
  let from: Spot = { atom: 0, line: 0, hard: true };
  while (from.atom < atoms.length) {
    const start = atoms[from.atom]!;
    const side = (first + sheets.length) % 2 ? "odd" : "even";
    if (
      from.line === 0 &&
      sheets.length &&
      start.fresh &&
      start.fresh !== "page" &&
      start.fresh !== side
    ) {
      room(sheets.length, start.section);
      sheets.push({ ...EMPTY, atom: from.atom, blank: true });
    }
    const at = sheets.length;
    const { sheet, then } = fill(atoms, from, room(at, start.section), {
      at,
      places,
    });
    sheets.push(sheet);
    from = then;
  }
  if (!sheets.length) sheets.push({ ...EMPTY });
  return { sheets, places };
}

type Spot = { atom: number; line: number; hard: boolean };
type Filled = { sheet: Sheet; then: Spot };
type Try = {
  at: number;
  places: Place[];
  /** What takes room on the page before the paragraph is reached that it belongs to. */
  known?: Map<number, Hole[]>;
  /** Goes on the next page, whatever room there is. */
  stop?: number;
};

/** Fills one page. What hangs over its own paragraph is only known once that's reached: then the
 * page is filled anew around it. If that sends the paragraph to the next page, it goes there
 * with what hangs from it, and this one ends before it. */
function fill(atoms: Atom[], from: Spot, room: Room, one: Try): Filled {
  const known = new Map<number, Hole[]>();
  let stop = Infinity;
  for (let tries = 0; ; tries++) {
    const last = tries === TRIES;
    const got = once(atoms, from, room, { ...one, known, stop }, last);
    if ("holes" in got) {
      known.set(got.atom, got.holes);
      continue;
    }
    const { atom, line } = got.then;
    const lost = [...known.keys()].filter(
      (index) => index > atom || (index === atom && !line),
    );
    if (last || !lost.length) return got;
    for (const index of lost) known.delete(index);
    stop = Math.min(stop, ...lost);
  }
}

function once(
  atoms: Atom[],
  from: Spot,
  { height: room, spare }: Room,
  { at, places, known = new Map(), stop = Infinity }: Try,
  last: boolean,
): Filled | { atom: number; holes: Hole[] } {
  const start = atoms[from.atom]!;
  const again = from.line === 0 ? from.atom > 0 : !!start.cut;
  const holes = [...known.values()].flat();
  let used = again ? (start.head ?? 0) : 0;
  let notes = 0;
  /** How far the page is filled before each atom, and the notes so far. */
  const before = new Map<number, [number, number]>();
  const limit = (more = 0) =>
    room - notes - more - (notes + more > 0 ? NOTES : 0) + SPILL;
  const end = (
    then: Spot,
    height: number,
    foot: number,
    next: number,
    offset = 0,
  ): Filled => ({
    sheet: { ...from, used: height, next, offset, notes: foot },
    then,
  });
  /** The next page begins with this atom, or with the headings over it. */
  const over = (atom: number) => {
    let first = atom;
    while (first - 1 > from.atom && atoms[first - 1]!.keep) first--;
    if (first - 1 === from.atom && atoms[first - 1]!.keep) first = atom;
    const [height, foot] = before.get(first)!;
    return end(
      { atom: first, line: 0, hard: false },
      height,
      foot,
      firstLine(atoms[first]!),
    );
  };
  const goes = (index: number) => {
    const place = places[index]!;
    if (atoms[index]!.solid && used > place.top + 0.5) place.under = used;
  };
  const within = (hole: Hole, to: number, wide?: boolean) =>
    (wide || !hole.part) && used < hole.end - TOUCH && to > hole.top + TOUCH;

  for (let index = from.atom; index < atoms.length; index++) {
    const atom = atoms[index]!;
    const top = index === from.atom;
    let line = top ? from.line : 0;
    before.set(index, [used, notes]);
    if (!top && atom.fresh)
      return end(
        { atom: index, line: 0, hard: true },
        used,
        notes,
        firstLine(atom),
      );
    if (!top && index === stop) return over(index);
    const above = !top
      ? atom.above
      : from.hard && line === 0
        ? (atom.over ?? atom.above)
        : 0;
    if (line === 0) {
      places[index] = { sheet: at, top: used + above };
      const mine = atom.holes?.(at, used + above) ?? [];
      const high = mine.filter((one) => one.fixed && one.top < used - 1);
      if (high.length && !known.has(index) && !last)
        return { atom: index, holes: high };
      holes.push(
        ...mine
          .filter((one) => !high.includes(one))
          .map((one) => ({ ...one, top: Math.max(one.top, used) })),
      );
    }
    if (atom.columns) atom.height = atom.columns(limit() - used - above);
    const plain = !atom.notes && !atom.turns && !atom.breaks;
    const whole = used + above + atom.height;
    if (
      plain &&
      line === 0 &&
      whole <= limit() &&
      !holes.some((hole) => within(hole, whole, atom.wide))
    ) {
      used = whole;
      continue;
    }
    if (line === 0) used += above;
    if (atom.cut) {
      const least = used >= room * EARLY && used + notes <= room + spare;
      if (!top && atom.turns?.length && least) return over(index);
      for (const hole of holes)
        if (within(hole, used + 40, true)) used = hole.end;
      if (line === 0) goes(index);
      const { piece, foot } = partOf(atom, line, (more) => limit(more) - used);
      if (line + piece >= atom.height) {
        used += atom.height - line;
        notes += foot;
        continue;
      }
      // A row doesn't begin on a page with less than a line or two.
      if (!top && piece < LEAST) return over(index);
      const next = line + Math.max(piece, 24);
      return end(
        { atom: index, line: next, hard: false },
        used + next - line,
        notes + foot,
        24,
        used,
      );
    }
    const lines = atom.lines?.() ?? [atom.height];
    const count = lines.length;
    const base = used;
    /** How far the page is filled before each of its lines. */
    const filled: number[] = [];
    let broken = false;
    for (; line < count; line++) {
      const height = lines[line]!;
      const foot = (atom.notes ?? []).reduce(
        (sum, note) => sum + (note.line === line ? note.height : 0),
        0,
      );
      filled[line] = used;
      const begun = line > (top ? from.line : 0) || !top;
      const turned = begun && atom.turns?.includes(line);
      const least = room * EARLY;
      if (turned && used >= least && used + notes <= room + spare) {
        // Word has a page end here, and so close by there's no better place.
        if (line === 0) {
          const [height, foot] = before.get(index)!;
          return end(
            { atom: index, line: 0, hard: false },
            height,
            foot,
            firstLine(atom),
          );
        }
        return end(
          { atom: index, line, hard: false },
          used,
          notes,
          height,
          base,
        );
      }
      // Under what's in its way.
      for (let moved = true; moved;) {
        const hole = holes.find((one) => within(one, used + height, atom.wide));
        moved = !!hole;
        if (hole) used = hole.end;
      }
      if (line === 0) goes(index);
      if (used + height > limit(foot)) {
        // Word's page end may be a little further on: the page can be longer by that much.
        const left = room + spare - used - notes - foot;
        if (!turnsWithin(atoms, index, line, left)) {
          broken = true;
          break;
        }
      }
      used += height;
      notes += foot;
      if (atom.breaks?.includes(line)) {
        const then = line + 1 < count;
        return end(
          then
            ? { atom: index, line: line + 1, hard: true }
            : { atom: index + 1, line: 0, hard: true },
          used,
          notes,
          then ? lines[line + 1]! : firstLine(atoms[index + 1]),
          base,
        );
      }
    }
    if (!broken) continue;
    const begin = top ? from.line : 0;
    let kept = line;
    if (count > 1 && !atom.alone) {
      if (count - kept === 1) kept--; // Not its last line alone on the next page,
      if (begin === 0 && kept === 1) kept = 0; // nor its first alone on this one.
    }
    if (atom.whole && begin === 0) kept = 0;
    if (kept <= begin) {
      if (!top) return over(index);
      // Nothing is above it here: it takes what there is, and a page that's too low grows.
      kept = Math.max(line, begin + 1);
      if (kept >= count) {
        used = base + sum(lines, begin, count);
        continue;
      }
    }
    const [, foot] = before.get(index)!;
    return end(
      { atom: index, line: kept, hard: false },
      filled[kept] ?? base + sum(lines, begin, kept),
      foot + hanging(atom, begin, kept),
      lines[kept]!,
      base,
    );
  }
  return end({ atom: atoms.length, line: 0, hard: false }, used, notes, 0);
}

/** How much of a row there's room for from a height of it on, with the notes that hang from that
 * part. */
function partOf(
  { notes = [], height }: Atom,
  from: number,
  room: (foot: number) => number,
) {
  let foot = 0;
  for (;;) {
    const piece = Math.max(0, Math.min(room(foot) - SPILL, height - from));
    const need = hanging({ notes }, from, from + piece);
    if (need <= foot) return { piece, foot };
    foot = need;
  }
}

/** Whether Word's next page end is at most so far on from a line. */
function turnsWithin(atoms: Atom[], from: number, line: number, spare: number) {
  let left = spare;
  for (let index = from; index < atoms.length && left >= 0; index++) {
    const atom = atoms[index]!;
    const begin = index === from ? line : 0;
    const turn = atom.turns?.find((one) => one > begin || index > from);
    if (turn === 0) return true;
    if (index > from) left -= atom.above;
    const lines = atom.lines?.() ?? [atom.height];
    if (turn !== undefined) return sum(lines, begin, turn) <= left;
    left -= sum(lines, begin, lines.length);
  }
  return false;
}

const sum = (list: number[], from: number, to: number) => {
  let whole = 0;
  for (let at = from; at < to; at++) whole += list[at]!;
  return whole;
};

/** The notes on some of an atom's lines. */
const hanging = (
  { notes = [] }: Pick<Atom, "notes">,
  from: number,
  to: number,
) =>
  notes.reduce(
    (whole, { line, height }) =>
      whole + (line >= from && line < to ? height : 0),
    0,
  );

/** How high the first line of something is, with the room over it. */
const firstLine = (atom?: Atom) =>
  atom ? atom.above + (atom.lines?.()[0] ?? atom.height) : 0;
