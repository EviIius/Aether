/** Finding words in an open file. */

/** What a view does to find words in its file. */
export type Finder = {
  /** Looks for them: how many there are, and which is shown first. Nothing when that's told later. */
  look: (words: string, again?: boolean) => Found | void;
  /** Shows one of them, coming from the one before it or after it. */
  show: (at: number, by: -1 | 0 | 1) => void;
  /** Takes the marks away. Once one is done, what was shown last is where one goes on. */
  leave: (done: boolean) => void;
};
export type Found = { at: number; all: number };

/** Signs that are typed one way and printed in another. */
const SAME: Record<string, string> = {
  "‘": "'",
  "’": "'",
  "‚": "'",
  "“": '"',
  "”": '"',
  "„": '"',
  "‐": "-",
  "‑": "-",
  "–": "-",
  "—": "-",
  "−": "-",
};
/** Signs that aren't seen: hyphens where a word may break, accents of their own, and others. */
const UNSEEN = /[\u00ad\u0300-\u036f\u200b-\u200d\u2060\ufeff]/;

function same(sign: string) {
  const known = SAME[sign];
  if (known) return known;
  const bare = sign.normalize("NFD")[0]!.toLowerCase();
  return bare.length === 1 ? bare : sign;
}

/** Text as it's looked through: without capitals, accents and kinds of quotes and dashes, and one
 * space for several. `at` is where each of its signs was. */
export function plain(text: string): { text: string; at: number[] | null } {
  const bare = text.replace(/[^ -@[-~]/g, (sign) =>
    /\s/.test(sign) ? " " : same(sign),
  );
  if (!UNSEEN.test(text) && !bare.includes("  "))
    return { text: bare, at: null };
  const at: number[] = [];
  let out = "";
  for (let i = 0; i < text.length; i++) {
    if (UNSEEN.test(text[i]!) || (bare[i] === " " && out.endsWith(" ")))
      continue;
    at.push(i);
    out += bare[i];
  }
  return { text: out, at };
}

/** Where words are in a text: from a sign to the one after them. */
export function places(
  text: string | { text: string; at: number[] | null },
  words: string,
): [from: number, to: number][] {
  const wanted = plain(words).text;
  if (!wanted.trim()) return [];
  const { text: all, at } = typeof text === "string" ? plain(text) : text;
  const found: [number, number][] = [];
  const { length } = wanted;
  for (let i = all.indexOf(wanted); i >= 0; i = all.indexOf(wanted, i + length))
    found.push(at ? [at[i]!, at[i + length - 1]! + 1] : [i, i + length]);
  return found;
}

/* In what's drawn on a page. */

const BLOCK = "p, .word-par, figcaption";

/** The words of a paragraph, which can be in several pieces, and the signs they're in. */
function read(pieces: Element[], skip: string) {
  const nodes: Text[] = [];
  const starts: number[] = [];
  let text = "";
  for (const piece of pieces) {
    const walk = document.createTreeWalker(piece, NodeFilter.SHOW_TEXT);
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
      const { parentElement } = node;
      // What's inside it but a text of its own is looked through by itself.
      if (parentElement!.closest(BLOCK) !== piece) continue;
      if (skip && parentElement!.closest(skip)) continue;
      nodes.push(node as Text);
      starts.push(text.length);
      text += (node as Text).data;
    }
  }
  const put = (place: number, end: boolean) => {
    let n = nodes.length - 1;
    while (n > 0 && (end ? starts[n]! >= place : starts[n]! > place)) n--;
    return [nodes[n]!, place - starts[n]!] as const;
  };
  return {
    text,
    range: (from: number, to: number) => {
      const [startContainer, startOffset] = put(from, false);
      const [endContainer, endOffset] = put(to, true);
      return new StaticRange({
        startContainer,
        startOffset,
        endContainer,
        endOffset,
      });
    },
  };
}

/** All places of some words on a page, in the order they're read. `aside` is what floats over the
 * words of the page: it comes where it stands. */
export function find(
  page: ParentNode,
  words: string,
  { skip = "", hidden = "", aside = "" } = {},
): StaticRange[] {
  const texts: Element[][] = [];
  const floating: Element[][] = [];
  for (const one of page.querySelectorAll<HTMLElement>(BLOCK)) {
    if (skip && one.closest(skip)) continue;
    const to = aside && one.closest(aside) ? floating : texts;
    // One that goes on in the columns of the next page is in two pieces.
    if (one.dataset.rest && to.length) to.at(-1)!.push(one);
    else to.push([one]);
  }
  const look = (all: Element[][]) =>
    all.flatMap((pieces) => {
      const { text, range } = read(pieces, hidden);
      const top = () => pieces[0]!.getBoundingClientRect().top;
      const at = places(text, words);
      return at.length
        ? [{ top: top(), ranges: at.map((one) => range(...one)) }]
        : [];
    });
  const [main, over] = [look(texts), look(floating)];
  over.sort((a, b) => a.top - b.top);
  const found: StaticRange[] = [];
  for (const { top, ranges } of main) {
    while (over.length && over[0]!.top < top)
      found.push(...over.shift()!.ranges);
    found.push(...ranges);
  }
  return [...found, ...over.flatMap(({ ranges }) => ranges)];
}

/** Where on the screen a found place is, line by line. */
export function boxes({
  startContainer,
  startOffset,
  endContainer,
  endOffset,
}: StaticRange) {
  if (!startContainer.isConnected || !endContainer.isConnected) return [];
  const range = document.createRange();
  range.setStart(startContainer, startOffset);
  range.setEnd(endContainer, endOffset);
  return [...range.getClientRects()].filter((box) => box.width > 0.5);
}

/** So many are marked at once. */
const MARKED = 4000;

/** Marks found places without touching what's on the page (::highlight in reader.css). */
export function paint(found: StaticRange[], here: number) {
  if (!CSS.highlights) return;
  const from = Math.max(0, here - MARKED / 2);
  CSS.highlights.set(
    "found",
    new Highlight(...found.slice(from, from + MARKED)),
  );
  const own = found[here];
  const lit = own ? new Highlight(own) : new Highlight();
  lit.priority = 1;
  CSS.highlights.set("found-here", lit);
}

export function unpaint() {
  CSS.highlights?.delete("found");
  CSS.highlights?.delete("found-here");
}
