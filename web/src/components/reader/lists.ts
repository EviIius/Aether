import type { WordModel } from "@/lib/files";

/** The signs of a document's lists, counted here as the server does when it's opened
 * (word_looks.py), so that they're right while it's typed into. */

const LEVELS = 9;

export class Signs {
  /** Where each pattern is, on every level: lists made from the same one count on. */
  private counts = new Map<string, (number | null)[]>();
  private begun = new Set<string>();

  constructor(private model: Pick<WordModel, "lists" | "levels">) {}

  levels(list: string) {
    const held = this.model.lists?.[list];
    return held && this.model.levels?.[held.is];
  }

  /** The next sign of a list. */
  next(list: string, at: number): string {
    const { of, from = {} } = this.model.lists?.[list] ?? {};
    const levels = this.levels(list);
    const own = levels?.[at];
    if (of === undefined || !levels || !own) return "•";
    const counts = this.counts.get(of) ?? Array(LEVELS).fill(null);
    this.counts.set(of, counts);
    if (!this.begun.has(list)) {
      this.begun.add(list);
      for (const level of Object.keys(from)) counts[Number(level)] = null;
    }
    const now = counts[at] ?? null;
    counts[at] = now === null ? (own.start ?? 0) : now + 1;
    for (let higher = 0; higher < at; higher++) {
      // Left out, but it counts as if it was there.
      const other = levels[higher];
      if (other) counts[higher] ??= other.start ?? 0;
    }
    for (let deeper = at + 1; deeper < LEVELS; deeper++) {
      const restart = levels[deeper]?.restart;
      if (restart === undefined || (restart && at < restart))
        counts[deeper] = null;
    }
    if (own.kind === "bullet") return own.text;
    if (own.kind === "none" && !own.text.includes("%")) return own.text;
    return own.text.replace(/%([1-9])/g, (_, digit: string) => {
      const index = Number(digit) - 1;
      const other = levels[index];
      const kind = other?.kind ?? "decimal";
      return counted(
        counts[index] ?? other?.start ?? 1,
        own.legal && kind !== "none" ? "decimal" : kind,
      );
    });
  }
}

/** How far the words begin from the start of a list's sign, when a tab goes to them. */
export function gapOf(
  sign: string,
  {
    left,
    first,
    tabs = [],
  }: { left: number; first: number; tabs?: [number, string, string?][] },
  size: number,
  usual: number,
) {
  const start = left + first;
  const stops = tabs.filter(([, kind]) => kind !== "bar").map(([at]) => at);
  if (first < 0) stops.push(left);
  const wide = breadth(sign) * size;
  const beyond = stops.filter((at) => at - start > wide);
  const next = usual * (1 + Math.floor((start + wide) / usual));
  const gap = beyond.length ? Math.min(...beyond) - start : next - start;
  return Math.round(gap * 10) / 10;
}

/** About how wide a sign is, for its size. */
const breadth = (sign: string) =>
  [...sign].reduce(
    (sum, char) =>
      sum +
      (".,:;()[] ijl".includes(char) ? 0.28 : /\p{Lu}/u.test(char) ? 0.7 : 0.5),
    0,
  );

/** Has a number that's drawn say another, in the same letters. */
export function says(one: Element, words: string) {
  const walk = document.createTreeWalker(one, NodeFilter.SHOW_TEXT);
  const texts: Text[] = [];
  while (walk.nextNode()) texts.push(walk.currentNode as Text);
  if (!texts.length) one.append(words);
  texts.forEach((text, at) => (text.data = at ? "" : words));
}

/** A number as a list or a page writes it. */
export function counted(value: number, kind = "decimal"): string {
  const least = Math.max(value, 1);
  switch (kind) {
    case "lowerLetter":
    case "upperLetter": {
      // After z come aa, bb, cc.
      const letter = String.fromCharCode(97 + ((least - 1) % 26));
      const all = letter.repeat(Math.floor((least - 1) / 26) + 1);
      return kind === "upperLetter" ? all.toUpperCase() : all;
    }
    case "lowerRoman":
      return roman(least).toLowerCase();
    case "upperRoman":
      return roman(least);
    case "none":
      return "";
    case "decimalZero":
      return String(value).padStart(2, "0");
    case "numberInDash":
      return `- ${value} -`;
    case "ordinal": {
      const late = value % 100 > 10 && value % 100 < 20;
      return `${value}${(!late && ["", "st", "nd", "rd"][value % 10]) || "th"}`;
    }
    case "cardinalText":
      return capital(spelled(value));
    case "ordinalText": {
      const words = spelled(value);
      const at = words.lastIndexOf("-") + 1;
      const last = words.slice(at);
      const nth = last.endsWith("y") ? `${last.slice(0, -1)}ieth` : `${last}th`;
      return capital(words.slice(0, at) + (ORDER[last] ?? nth));
    }
    case "decimalEnclosedCircle":
    case "decimalEnclosedCircleChinese":
      if (value > 0 && value <= 20)
        return String.fromCharCode(0x2460 + value - 1);
  }
  return String(value);
}

const capital = (words: string) =>
  words.slice(0, 1).toUpperCase() + words.slice(1);

const ROMAN: [number, string][] = [
  [1000, "M"],
  [900, "CM"],
  [500, "D"],
  [400, "CD"],
  [100, "C"],
  [90, "XC"],
  [50, "L"],
  [40, "XL"],
  [10, "X"],
  [9, "IX"],
  [5, "V"],
  [4, "IV"],
  [1, "I"],
];

function roman(value: number) {
  let left = value;
  let out = "";
  for (const [amount, letters] of ROMAN)
    while (left >= amount) {
      out += letters;
      left -= amount;
    }
  return out;
}

const SMALL =
  "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(
    " ",
  );
const TENS =
  "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split(" ");
const ORDER: Record<string, string> = {
  one: "first",
  two: "second",
  three: "third",
  five: "fifth",
  eight: "eighth",
  nine: "ninth",
  twelve: "twelfth",
};

function spelled(value: number): string {
  if (value < 20) return SMALL[Math.max(0, value)]!;
  if (value < 100) {
    const one = value % 10;
    return TENS[Math.floor(value / 10)]! + (one ? `-${SMALL[one]}` : "");
  }
  if (value < 1000) {
    const rest = value % 100;
    const hundreds = `${SMALL[Math.floor(value / 100)]} hundred`;
    return hundreds + (rest ? ` ${spelled(rest)}` : "");
  }
  return String(value);
}
