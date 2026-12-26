import type { Dress, Inked, Look, WordRun } from "@/lib/files";
import { dyed, type Dressing, type Kind } from "./dressing";
import { isMeant, rangeIn } from "./lines";
import { PLAIN } from "./paragraphs";
import {
  besideIn,
  besides,
  emptied,
  goTo,
  holding,
  isFree,
  isTable,
  lengthIn,
  parted,
  partsOf,
  placeOf,
  type Part,
} from "./shape";

/** What the tools over a document show of what's selected in it, and what they do to that: the
 * style of its paragraphs, their lists, the side they stand at, and how its letters look. */

/** Where it isn't all the same, there's nothing said. */
export type Shown = {
  style?: string;
  align?: string;
  list?: Kind | "";
  line?: number;
  size?: number;
  font?: string;
  /** What letters have of their own; nothing where they're as their paragraph's are. */
  color?: string;
  hl?: string;
  /** The colour they're seen in. */
  tone?: string;
  marks?: Mark[];
};
/** So many paragraphs are looked at. */
const MANY = 60;

/** The sizes there are to go through, as in Word. */
const SIZES = [
  ...[8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 32, 36, 40, 48, 56],
  ...[64, 72, 84, 96],
];
export const sizeAfter = (size: number, step: 1 | -1) =>
  step > 0
    ? (SIZES.find((one) => one > size) ?? size)
    : (SIZES.filter((one) => one < size).at(-1) ?? size);
/** The paragraphs that are selected, with their letters. One where the selection only ends isn't
 * of them: that's how a whole paragraph before it is selected. */
function selected(text: HTMLElement): Part[] {
  const range = rangeIn(text);
  if (!range) return [];
  if (!range.collapsed)
    return partsOf(range, text)
      .flat()
      .filter(({ one }) => !isTable(one))
      .filter(({ to }, at, all) => !at || at < all.length - 1 || to > 0);
  const place = placeOf(range.startContainer, range.startOffset);
  if (!place) return [];
  const { p, at } = place;
  return [{ one: p, from: at, to: at, length: lengthIn(p) }];
}

/** How what's selected looks. */
export function shownIn(text: HTMLElement, looks: Dressing): Shown | null {
  const parts = selected(text).slice(0, MANY);
  if (!parts.length) return null;
  const all = parts.map((part): Shown => {
    const { one } = part;
    const shape = looks.of(one);
    return {
      style: looks.styleOf(one),
      align: shape.align || (shape.rtl ? "right" : "left"),
      list: looks.kindOf(shape),
      line: shape.leading ? undefined : shape.line,
    };
  });
  const letters = parts
    .filter(({ one }) => isFree(one))
    .flatMap((part) => {
      const { look } = looks.of(part.one);
      return lettersOf(part, looks).map((run): Shown => {
        const { size = look.size, font = look.font } = run;
        const { color = "", hl = "" } = run;
        return { size, font, color, hl, tone: color || look.color || "" };
      });
    });
  // With nothing selected it's what's typed next that counts, and that's for the browser to know,
  // unless the caret isn't there.
  const typing = parts.length === 1 && parts[0]!.from === parts[0]!.to;
  const marks =
    typing && !isMeant(text)
      ? (Object.keys(SAID) as Mark[]).filter((name) =>
          document.queryCommandState(name),
        )
      : marksIn(parts, looks);
  return { ...shared(all), ...shared(letters), marks };
}

/** What some have in common. */
export function shared(all: Shown[]): Shown {
  const [first, ...rest] = all;
  return Object.fromEntries(
    Object.entries(first ?? {}).filter(([key, value]) =>
      rest.every((one) => alike(one[key as keyof Shown], value)),
    ),
  );
}
const alike = (one: unknown, other: unknown) =>
  one === other || (Array.isArray(one) && String(one) === String(other));

/** The runs that are selected of a paragraph. With no letters, what's typed there would look like
 * this. */
function lettersOf({ one, from, to }: Part, looks: Dressing): WordRun[] {
  const words = looks.words(one);
  if (from < to) return parted(parted(words, from)[1], to - from)[0];
  const { typing } = looks;
  if (typing?.p === one && typing.at === from) return [typing.run];
  return [besideIn(words, from) ?? { text: "", as: PLAIN }];
}

/* What's done to letters. */

/** Has the letters that are selected look otherwise, and what's `kept` among them. With none
 * selected, it's for what's typed next. */
export function relook(
  text: HTMLElement,
  looks: Dressing,
  change: (run: WordRun, look: Look) => WordRun,
  kept = false,
) {
  const parts = selected(text).filter(({ one }) => isFree(one));
  const [only] = parts;
  if (parts.length === 1 && only!.from === only!.to && only!.length) {
    const { one: p, from: at } = only!;
    const run = change(lettersOf(only!, looks)[0]!, looks.of(p).look);
    looks.typing = { p, at, run };
    return;
  }
  holding(text, () => {
    for (const part of parts) {
      const { one, from, to, length } = part;
      const { look } = looks.of(one);
      if (!length) {
        // A line without words keeps it for those that come.
        looks.draw(one, emptied(change(lettersOf(part, looks)[0]!, look)));
        continue;
      }
      const [head, rest] = parted(looks.words(one), from);
      const [own, tail] = parted(rest, to - from);
      const now = own.map((run) =>
        run.kept && !kept ? run : change(run, look),
      );
      if (own.length) looks.draw(one, [...head, ...now, ...tail]);
    }
  });
}

/** The marks there are, and what they're called in a run. */
const SAID = {
  bold: "b",
  italic: "i",
  underline: "u",
  strikeThrough: "s",
} as const;
export type Mark = keyof typeof SAID;

/** Whether letters have a mark: of what's bold and italic they only say what their paragraph
 * doesn't. */
const has = (run: WordRun, mark: Mark, look: Look) => {
  const key = SAID[mark];
  return !!(key === "b" || key === "i" ? (run[key] ?? look[key]) : run[key]);
};

/** The marks that all of the letters have that are selected, or that those will have which come
 * where there are no words yet. */
function marksIn(parts: Part[], looks: Dressing): Mark[] {
  const free = parts.filter(({ one }) => isFree(one));
  const bare = free.every(({ length }) => !length);
  const all = free
    .filter(({ from, to }) => bare || from < to)
    .flatMap((part) => {
      const { look } = looks.of(part.one);
      return lettersOf(part, looks)
        .filter(({ kept, text }) => bare || (!kept && text?.trim()))
        .map((run) => ({ run, look }));
    });
  return (Object.keys(SAID) as Mark[]).filter(
    (mark) => all.length && all.every(({ run, look }) => has(run, mark, look)),
  );
}

/** Makes the letters that are selected bold, say, or not any more if they all are. A browser does
 * that too, but takes minutes for a long document. */
export function stroke(text: HTMLElement, looks: Dressing, mark: Mark) {
  const on = !marksIn(selected(text), looks).includes(mark);
  const key = SAID[mark];
  relook(text, looks, (run, look) => {
    const { [key]: _, ...rest } = run;
    if (key === "b" || key === "i")
      return on === !!look[key] ? rest : { ...rest, [key]: on };
    if (on) return { ...rest, [key]: true };
    if (key === "s") return rest;
    const { under: _under, under_color: _color, ...plain } = rest;
    return plain;
  });
}

/** Sets their size, their font, their colour, or what's behind them. */
export const ink = (text: HTMLElement, looks: Dressing, change: Inked) =>
  relook(text, looks, (run) => dyed(run, change));

/** Has them look as their paragraph does, whatever was said of them. A link stays one. */
export const plain = (text: HTMLElement, looks: Dressing) =>
  relook(text, looks, (run) =>
    run.rid || run.anchor ? run : { text: run.text, as: PLAIN },
  );

/* What's done to paragraphs. */

const each = (
  text: HTMLElement,
  work: (p: HTMLElement, all: HTMLElement[]) => void,
) => {
  const all = selected(text).map(({ one }) => one);
  holding(text, () => {
    for (const p of all) work(p, all);
  });
};

export const restyle = (text: HTMLElement, looks: Dressing, style: string) =>
  each(text, (p) => looks.restyle(p, style));

export const dress = (text: HTMLElement, looks: Dressing, more: Dress) =>
  each(text, (p) => looks.say(p, more));

/** Further in, or out. */
export const indent = (text: HTMLElement, looks: Dressing, step: 1 | -1) =>
  each(text, (p) => looks.deeper(p, step));

/** Makes a list of what's selected, or text again if it all was one. Beside a list of the kind
 * it's in that one. */
export function enlist(text: HTMLElement, looks: Dressing, kind: Kind) {
  const all = selected(text).map(({ one }) => one);
  if (!all.length) return;
  const is = (p?: HTMLElement) =>
    !!p && !isTable(p) && looks.kindOf(looks.of(p)) === kind;
  if (all.every(is)) return each(text, (p) => looks.say(p, looks.unlisted(p)));
  const around = besides(all[0]!);
  const beside = [
    around[around.indexOf(all[0]!) - 1],
    around[around.indexOf(all.at(-1)!) + 1],
  ].find(is);
  const { list, style } = beside ? looks.of(beside) : looks.begin(kind);
  if (list) each(text, (p) => is(p) || looks.list(p, { list, style }));
}

/* Signs that are typed. */

/** What a sign at the start of a paragraph makes of it, once there's a space after it: "-" or "*" a
 * list, "1." one with numbers, "#" a heading. Nothing if it's no such sign, or the paragraph is
 * more than text. */
export function begun(text: HTMLElement, looks: Dressing): (() => void) | null {
  const range = rangeIn(text);
  const place = range?.collapsed
    ? placeOf(range.startContainer, range.startOffset)
    : null;
  if (!place || !place.at || place.at > 3 || !isFree(place.p)) return null;
  const { p, at } = place;
  const shape = looks.of(p);
  if (shape.list || shape.heading) return null;
  const [head] = parted(looks.words(p), at);
  const sign = head.map((run) => run.text).join("");
  const kind = /^[-*•]$/.test(sign)
    ? "bullet"
    : follows(p, looks, /^(\d{1,2})[.)]$/.exec(sign)?.[1])
      ? "number"
      : "";
  const heading = /^#{1,3}$/.test(sign) ? looks.heading(sign.length) : "";
  if (!kind && !heading) return null;
  return () => {
    // The sign itself goes, with its space.
    const words = looks.words(p);
    const [, rest] = parted(words, at + 1);
    looks.draw(p, rest.length ? rest : emptied(besideIn(words, 0)));
    goTo({ p, at: 0 });
    if (kind) enlist(text, looks, kind);
    else if (heading) restyle(text, looks, heading);
  };
}

/** Whether a list begins with a number here, or goes on with it. */
function follows(p: HTMLElement, looks: Dressing, number?: string) {
  if (!number || Number(number) === 1) return !!number;
  const around = besides(p);
  const before = around[around.indexOf(p) - 1];
  if (!before || isTable(before)) return false;
  const last = parseInt(before.dataset.marker?.replace(/^\D+/, "") ?? "");
  const { level } = looks.of(before);
  return !level && last === Number(number) - 1;
}
