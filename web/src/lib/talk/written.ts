import { withoutMarks } from "@/lib/citations";
import { sentences, tidy } from "@/lib/speech/passages";

/** An answer while it's written, sentence by sentence: what's said, and what stands in the
 * captions. Most of it is plain speech (server/app/speech/talk.py asks for that), but when he
 * asks for a table, a script or a page, that's shown and not read out. */

export type Sentence = {
  text: string;
  /** Milliseconds of quiet after it. */
  rest: number;
  /** Which paragraph it's in: only sentences of one are said in one go. */
  part: number;
  /** Not the answer's own words: "There's a table on your screen." */
  aside?: boolean;
};

const REST = { sentence: 90, line: 240, paragraph: 340 };
const FENCE = /^\s*(```|~~~)/;
const RULE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/;
const LIST = /^\s*(?:[-*+•]|\d{1,3}[.)])\s+/;
/** The start of a line that may yet become something else than words. */
const UNSURE = /^\s*(?:[-*+•#|`~>_]*|\d{1,3}[.)]?)\s*$/;

/** A sentence as it's read on the screen: without Markdown's signs and source numbers. */
export function plainWords(text: string) {
  return tidy(
    withoutMarks(text)
      .replace(/【[^】]*】/g, "")
      .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/<\/?[a-z][^>]*>/gi, "")
      .replace(/(\*\*|__|~~|`)/g, "")
      .replace(/(^|[\s(“"'])[*_](?=\S)|(?<=\S)[*_](?=$|[\s.,;:!?)”"'])/g, "$1"),
  ).replace(/ +(?=[.,;:!?](?:\s|$))/g, "");
}

const SPOKEN = /[\p{L}\p{N}]/u;

export class Written {
  /** Everything there is to say so far, in order. */
  readonly sentences: Sentence[] = [];
  /** A page that he asked for: it's on the screen, and isn't read out. */
  page = false;
  private at = 0;
  private part = 0;
  private fence = "";
  private table = false;

  /** The answer as it stands now, and whether that's all of it. */
  feed(content: string, done: boolean) {
    for (;;) {
      const rest = content.slice(this.at);
      if (!rest || this.page) return;
      const end = rest.indexOf("\n");
      const whole = end >= 0 || done;
      const line = end >= 0 ? rest.slice(0, end) : rest;
      if (!whole && (UNSURE.test(line) || line.trimStart()[0] === "|")) return;
      const skip = () => (this.at += line.length + (end >= 0 ? 1 : 0));
      if (this.fence) {
        if (!whole) return;
        if (line.trim().startsWith(this.fence)) this.fence = "";
        skip();
        continue;
      }
      if (FENCE.test(line)) {
        this.fence = FENCE.exec(line)![1]!;
        this.note("There's code on your screen.");
        if (!whole) {
          // The rest of its first line says which language it is.
          return void (this.at += line.length);
        }
        skip();
        continue;
      }
      if (line.trimStart()[0] === "|") {
        if (!this.table) this.note("There's a table on your screen.");
        this.table = true;
        skip();
        continue;
      }
      this.table = false;
      if (!line.trim() || RULE.test(line)) {
        if (!whole) return;
        // A list's lines belong together, and so do a paragraph's.
        const last = this.sentences.at(-1);
        if (last && !last.aside) last.rest = REST.paragraph;
        this.part++;
        skip();
        continue;
      }
      if (/^\s*#/.test(line) && !this.sentences.length) {
        this.page = true;
        this.note("I'm writing it out. It's on your screen.");
        return;
      }
      if (!this.words(line, whole)) return;
      skip();
    }
  }

  /** The sentences of a line that are finished. False while its last one isn't. */
  private words(line: string, whole: boolean): boolean {
    const lead = /^\s*(?:#+\s+|(?:>\s*)+|[-*+•]\s+(?:\[[ xX]\]\s+)?)/.exec(
      line,
    );
    const offset = lead ? lead[0].length : 0;
    const text = line.slice(offset);
    const own = LIST.test(line) || /^\s*#/.test(line);
    const parts = sentences(text);
    const ready = whole ? parts : parts.slice(0, -1);
    ready.forEach(([from, to], index) => {
      const said = plainWords(text.slice(from, to));
      if (!SPOKEN.test(said)) return;
      const last = index === parts.length - 1;
      this.sentences.push({
        text: said,
        rest: last && own ? REST.line : REST.sentence,
        part: this.part,
      });
    });
    if (whole) {
      if (own) this.part++;
      return true;
    }
    if (ready.length) this.at += offset + ready.at(-1)![1];
    return false;
  }

  private note(text: string) {
    this.part++;
    this.sentences.push({
      text,
      rest: REST.paragraph,
      part: this.part++,
      aside: true,
    });
  }
}

const LONG = 220; // Characters that are said in one go.

/** What's said next: the first sentence of an answer by itself, so that it's heard soon, then
 * as much of a paragraph as there is. A voice reads two sentences together better. */
export function next(all: Sentence[], from: number): [Sentence, number] | null {
  const first = all[from];
  if (!first) return null;
  let to = from + 1;
  let text = first.text;
  let rest = first.rest;
  while (from > 0 && to < all.length) {
    const one = all[to]!;
    if (one.part !== first.part || one.aside || first.aside) break;
    if (text.length + one.text.length > LONG) break;
    text += ` ${one.text}`;
    rest = one.rest;
    to++;
  }
  return [{ ...first, text, rest }, to];
}
