import type { Message } from "./api";

/** A slide as its words say it: what's shown while it's being written, and until the file that's
 * made from it is there. */
export type Sketch = {
  kind: "title" | "part" | "slide";
  title: string;
  lines: { text: string; level: number; sign: string }[];
  rows: string[][];
};

const HEADING = /^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/;
/** What's told to the audience isn't on the slide (server/app/office/outline.py). */
const NOTES =
  /^\s*(?:[-*+]\s+)?[*_]*(?:speaker\s+|presenter\s+)?notes?[*_]*\s*:/i;
const ITEM = /^(\s*)([-*+]|\d{1,3}[.)])\s+(?:\[([ xX])\]\s+)?(.+)$/;
const COUNTED = /^slide\s+\d+\s*(?:[:.)–—-]\s*|$)/i;
const LABEL = /^(?:sub)?title\s*:\s*(?=\S)/i;

/** Whether an answer is the slides of a presentation: it has a heading. A question back has none. */
export const writesSlides = (message: Pick<Message, "files" | "content">) =>
  !!message.files?.includes("pptx") &&
  /^\s{0,3}#{1,6}\s+\S/m.test(message.content);

/** Words without the signs of Markdown and without the numbers of their sources. */
const bare = (text: string) =>
  text
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\s?\[\d{1,3}\](?!\()/g, "")
    .replace(/(\*\*|__|~~|`)/g, "")
    .replace(/(^|[^\w*])[*_](\S(?:.*?\S)?)[*_](?![\w*])/g, "$1$2")
    .trim();

/** The slides of an answer, also of one that isn't finished. */
export function sketches(text: string): Sketch[] {
  const lines = text.split("\n");
  const levels = lines.flatMap((line) => HEADING.exec(line)?.[1]!.length ?? []);
  const rest = levels.slice(1);
  const count = (level: number) => rest.filter((one) => one === level).length;
  // Each slide has a heading of this level, those over it begin the deck and its parts.
  const least = Math.min(...rest.filter((level) => level > 1), 7);
  const own = least < 7 && count(1) <= count(least) ? least : 1;
  const made: Sketch[] = [];
  let [aside, fenced] = [false, false];
  for (const line of lines) {
    if (/^\s{0,3}(```|~~~)/.test(line)) fenced = !fenced;
    const heading = fenced ? null : HEADING.exec(line);
    const slide = made.at(-1);
    if (heading) {
      const level = heading[1]!.length;
      const said = bare(heading[2]!).replace(COUNTED, "").replace(LABEL, "");
      if (!slide || level <= own) {
        aside = false;
        const kind = !slide ? "title" : level < own ? "part" : "slide";
        made.push({ kind, title: said, lines: [], rows: [] });
      } else if (!aside) slide.lines.push({ text: said, level: 0, sign: "" });
      continue;
    }
    if (!slide || fenced || !line.trim() || /^\s*(```|~~~|---+\s*$)/.test(line))
      continue;
    if (NOTES.test(line)) aside = true;
    if (aside) continue;
    if (/^\s*\|/.test(line)) {
      const cells = line
        .trim()
        .replace(/^\||\|$/g, "")
        .split("|")
        .map(bare);
      if (!cells.every((cell) => /^:?-*:?$/.test(cell))) slide.rows.push(cells);
      continue;
    }
    const item = ITEM.exec(line);
    const words = bare(item ? item[4]! : line).replace(LABEL, "");
    if (!words) continue;
    slide.lines.push({
      text: words,
      level: item ? Math.min(Math.floor(item[1]!.length / 2), 2) : 0,
      sign: !item
        ? ""
        : item[3] !== undefined
          ? item[3].trim()
            ? "\u2611\ufe0e"
            : "\u2610"
          : /\d/.test(item[2]!)
            ? item[2]!.replace(")", ".")
            : "•",
    });
  }
  // A second heading that nothing is under goes with the title.
  const [first, second] = made;
  if (first && !first.lines.length && second?.kind === "slide")
    if (!second.lines.length && !second.rows.length) {
      first.lines.push({ text: second.title, level: 0, sign: "" });
      made.splice(1, 1);
    }
  return made;
}
