import type { Source } from "./api";
const code = /(```[\s\S]*?(?:```|$)|`[^`\n]*`)/g;
export function outsideCode(text: string, transform: (t: string) => string) {
  return text
    .split(code)
    .map((p, i) => (i % 2 ? p : transform(p)))
    .join("");
}
export function cited(text: string): Set<number> {
  const ids = new Set<number>();
  outsideCode(text, (part) => {
    for (const match of part.matchAll(/\[(\d+)\](?!\()/g))
      ids.add(Number(match[1]));
    return part;
  });
  return ids;
}
/** The sources an answer has: how many, when they are numbered from 1 without a gap, or
 * their numbers. */
export type Known = number | ReadonlySet<number>;
const has = (known: Known, id: number) =>
  typeof known === "number" ? id >= 1 && id <= known : known.has(id);
export function normalize(text: string, known: Known) {
  return outsideCode(text, (t) => {
    t = t
      .replace(/【(\d+)(?:†[^】]*)?】/g, "[$1]")
      .replace(/\[\^(\d+)\]/g, "[$1]")
      .replace(/\[(?:source|src|s)\s*:?\s*(\d+)\]/gi, "[$1]")
      .replace(/\((?:source|src)\s*:?\s*(\d+)\)/gi, "[$1]")
      .replace(/\[(\d+(?:\s*[,;]\s*\d+)+)\]/g, (_, s: string) =>
        s
          .split(/[,;]/)
          .map((v) => `[${v.trim()}]`)
          .join(""),
      )
      .replace(/\[(\d+)\s*[-–]\s*(\d+)\]/g, (all, a: string, b: string) =>
        +b - +a >= 0 && +b - +a <= 9
          ? Array.from({ length: +b - +a + 1 }, (_, i) => `[${+a + i}]`).join(
              "",
            )
          : all,
      )
      .replace(/\s?\[(\d+)\](?!\()/g, (all, id: string) =>
        has(known, +id) ? all : "",
      );
    for (;;) {
      const next = t.replace(/\[(\d+)\]\[\1\](?!\()/g, "[$1]");
      if (next === t) return t;
      t = next;
    }
  });
}
/** Marks that stand together, "[1][2]", "[1], [2]", and the punctuation right after them. */
const MARKS =
  /([ \t]*)(\[\d+\](?!\()(?:[ \t]*[,;]?[ \t]*\[\d+\](?!\())*)(?:[ \t]*([.,;:!?…]+["'”’)]*))?/g;
/** A mark that is a word of its sentence ("according to [1], …") stays where it is. */
const NOUN =
  /(?:^|[\s(])(?:to|by|per|from|in|see|via|and|or|of|with|at|on|than|like|sources?|both)$/i;
/** "The light is on [1]." ends there: that "on" isn't about the source. */
const SWITCHED =
  /\b(?:is|are|was|were|be|been|being|isn['’]t|it['’]s|turn(?:s|ed)?|switch(?:es|ed)?|leave|left|keep|kept|stays?)\s+on$/i;
/** Nothing but a list's or quote's mark before it on its line. */
const LINE_START = /(?:^|\n)[\s>*+\-#|]*(?:\d+[.)]\s*)?$/;
/** A mark that's still arriving. It waits for the next words, so it never shows as "[1"
 * and doesn't jump behind a full stop. */
const ARRIVING =
  /[ \t]*(?:\[\d+\](?!\()[ \t]*[,;]?[ \t]*)*(?:\[\^?[\d,;\s–-]*|【[^】]*)?$/;

/** Citations as links, which Markdown.tsx shows as the sources' names. A mark goes after
 * the punctuation it was written before, like a footnote's, neighbours share one, and
 * there's one space before it whatever the model wrote. */
export function renderCitations(text: string, known: Known, streaming = false) {
  const parts = normalize(text, known).split(code);
  return parts
    .map((part, index) => {
      if (index % 2) return part;
      if (streaming && index === parts.length - 1)
        part = part.replace(ARRIVING, "");
      return part.replace(
        MARKS,
        (
          _,
          gap: string,
          marks: string,
          stop: string | undefined,
          at: number,
          whole: string,
        ) => {
          const ids = new Set(
            [...marks.matchAll(/\d+/g)].map((match) => match[0]),
          );
          const link = `[cite](#cite-${[...ids].join("-")})`;
          const before = whole.slice(0, at);
          // The space after a list's dash is the list's.
          if (LINE_START.test(before)) return `${gap}${link}${stop ?? ""}`;
          return !stop || (NOUN.test(before) && !SWITCHED.test(before))
            ? ` ${link}${stop ?? ""}`
            : `${stop} ${link}`;
        },
      );
    })
    .join("");
}

/** An answer for the clipboard: its marks mean nothing without the sources. Code keeps its
 * own brackets. */
export function withoutMarks(text: string) {
  return outsideCode(text, (part) => part.replace(/[ \t]*\[\d+\](?!\()/g, ""));
}

const stop = new Set(
  "a an and are as at be by for from has have how in is it its of on or that the this to was were what when where which who why will with did does do about into than then there their they".split(
    " ",
  ),
);
function words(text: string) {
  return new Set(
    (text.toLowerCase().match(/[a-z0-9]+(?:[.,]\d+)*/g) ?? []).filter(
      (w) => (w.length >= 3 || /\d/.test(w)) && !stop.has(w),
    ),
  );
}
/** How much of a sentence a text has; its numbers count more than its words. */
function overlap(query: Set<string>, text: string) {
  const tokens = words(text);
  let score = 0;
  for (const word of query)
    if (tokens.has(word)) score += /\d/.test(word) ? 2 : 1;
  return score;
}

/** A page's text as a person would read it: no Markdown, menus or table rules. */
export function plain(text: string) {
  const lines = text
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/^[ \t]*[|:\- \t]+$/gm, "")
    .replace(/(\*\*|__|`+)/g, "")
    .replace(/(^|[\s(])[*_](?=\S)|(?<=\S)[*_](?=[\s).,;:!?]|$)/gm, "$1")
    .split("\n")
    .map((line) =>
      line
        .replace(/^[\s>]*(?:#{1,6}\s+|[-*•·]\s+)*/, "")
        .replace(/\s#{1,6}\s+/g, " ")
        .replace(/^\s*\|\s*|\s*\|\s*$/g, "")
        .replace(/\s*\|\s*/g, " · ")
        .replace(/\s+/g, " ")
        .trim(),
    )
    .filter(Boolean);
  // "Home", "Sign in", "Weather": a menu's words, when there's real text beside them.
  const real = lines.filter(
    (line) => line.length > 32 || /[.!?…:]$|\d/.test(line),
  );
  return (real.length ? real : lines)
    .map((line) => (/[.!?…:;,]["'”’)]*$/.test(line) ? line : `${line}.`))
    .join(" ")
    .replace(/\.$/, (dot) => (/[.!?…]$/.test(text.trim()) ? dot : ""));
}

const SHOWN = 280;
/** The part of a source that an answer's sentence rests on: the passage that has the most
 * of its words and numbers (`shared` says how much), from the sentence where they begin. */
export function excerpt(source: Source, sentence: string) {
  const query = words(sentence);
  let passage = source.passages[0];
  let top = -1;
  for (const candidate of source.passages) {
    const score =
      overlap(query, candidate.text) / Math.sqrt(candidate.text.length || 1);
    if (score > top) {
      top = score;
      passage = candidate;
    }
  }
  const text = plain(passage?.text ?? "");
  const sentences = text.split(/(?<=[.!?…]["'”’)]*)\s+(?=[\p{Lu}\d"“'(])/u);
  // Each sentence with the one after it, so a figure and its label count together.
  let from = 0;
  let best = 0;
  sentences.forEach((one, index) => {
    const score =
      overlap(query, one) + overlap(query, sentences[index + 1] ?? "") / 2;
    if (score > best) {
      best = score;
      from = index;
    }
  });
  let shown = sentences.slice(from).join(" ");
  // Near the end: show what comes before it too, rather than a line and a half.
  if (shown.length < SHOWN / 2)
    shown = text.slice(-SHOWN).replace(/^\S*\s/, "");
  if (text.length <= SHOWN) shown = text;
  if (shown.length > SHOWN)
    shown = `${shown.slice(0, SHOWN).replace(/[\s,;:·–-]*\S*$/, "") || shown.slice(0, SHOWN - 1)}…`;
  return { passage, text: shown, shared: overlap(query, passage?.text ?? "") };
}
