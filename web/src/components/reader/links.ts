import type { WordRun } from "@/lib/files";
import { rangeIn } from "./lines";
import type { Looks } from "./looks";
import { relook } from "./format";
import { isLocked, lengthOf, PLAIN } from "./paragraphs";
import {
  besideIn,
  cut,
  goTo,
  holding,
  isFree,
  parted,
  placeOf,
  type Place,
} from "./shape";

/** Links in the words of a document: where they go, and how one is made, sent somewhere else and
 * taken away. One that's made on the page is called by its address, with a "+" before it, until
 * the file has a name for that. */

/** An address as somebody types it, as one that a link can go to: a page, or somebody's mail or
 * telephone. Nothing if it's none. */
export function addressOf(typed: string): string | null {
  const said = typed.trim();
  if (!said || said.length > 2000 || /[\s<>"]/.test(said)) return null;
  if (/^(https?:\/\/[^/]|mailto:.|tel:.)/i.test(said)) return said;
  if (/^[^@/:]+@[\p{L}\d-]+(\.[\p{L}\d-]+)+$/u.test(said))
    return `mailto:${said}`;
  if (/^[\p{L}\d-]+(\.[\p{L}\d-]+)+(:\d+)?([/?#].*)?$/u.test(said))
    return `https://${said}`;
  return null;
}

/** An address as it's shown: without what every one begins with. */
export const shownAs = (address: string) =>
  address
    .replace(/^(https?:\/\/|mailto:|tel:)/i, "")
    .replace(/^([^/]+)\/$/, "$1");

/** A link in a paragraph: from which letter to which, and where it goes. */
export type Linked = Place & {
  to: number;
  words: string;
  /** To a page or to somebody, or else a place in the document. */
  address: string;
  anchor?: string;
};

/** The link that the caret is in, or that all of what's selected is in. */
export function linkAt(text: HTMLElement, looks: Looks): Linked | null {
  const range = rangeIn(text);
  const from = range && placeOf(range.startContainer, range.startOffset);
  const to = range && placeOf(range.endContainer, range.endOffset);
  if (!from || from.p !== to?.p || isLocked(from.p)) return null;
  const { p } = from;
  const found: (Linked & { name: string })[] = [];
  let at = 0;
  for (const { rid = "", anchor = "", link = "", text = "" } of looks.words(
    p,
  )) {
    const name = rid || anchor;
    const end = at + lengthOf(text);
    const last = found.at(-1);
    if (last?.name === name)
      Object.assign(last, { to: end, words: last.words + text });
    else {
      const address = link.startsWith("#") ? "" : link;
      found.push({ name, p, at, to: end, words: text, address, anchor });
    }
    at = end;
  }
  const own = found.filter(
    (one) => one.name && one.at <= from.at && to.at <= one.to,
  );
  // Between two of them it's the one the caret is in.
  const { startContainer: node } = range;
  const { rid, anchor } =
    (node instanceof HTMLElement ? node : node.parentElement!).closest("a")
      ?.dataset ?? {};
  return own.find(({ name }) => name === (rid || anchor)) ?? own[0] ?? null;
}

/** Letters in a link to an address. Those that weren't in one look now as links do. */
function linked(run: WordRun, address: string, looks: Looks): WordRun {
  const { anchor, ...own } = run;
  const to = { rid: `+${address}`, link: address };
  if (run.kept || run.rid || anchor) return { ...own, ...to };
  const { color: _, ...set } = run.set ?? {};
  return { ...looks.linked(own), ...(run.set && { set }), ...to };
}

/** Does something to the letters of a paragraph from one to another. */
function among(
  { p, at }: Place,
  to: number,
  looks: Looks,
  change: (runs: WordRun[], all: WordRun[]) => WordRun[],
) {
  const all = looks.words(p);
  const [head, rest] = parted(all, at);
  const [own, tail] = parted(rest, to - at);
  looks.draw(p, [...head, ...change(own, all), ...tail]);
}

/** Makes a link of what's selected, or has the one there is go somewhere else. Where nothing is
 * selected `words` are put in as one, and they take the place of those the link had. */
export function setLink(
  text: HTMLElement,
  looks: Looks,
  address: string,
  words = "",
) {
  const here = linkAt(text, looks);
  if (here) {
    const said = words && words !== here.words ? words : "";
    among(here, here.to, looks, (runs) => {
      const [first] = runs;
      const all = said ? [{ ...first, text: said }] : runs;
      return all.map((run) => linked(run, address, looks));
    });
    const { p, at, to } = here;
    return goTo({ p, at: said ? at + lengthOf(said) : to });
  }
  if (rangeIn(text)?.collapsed)
    return putLink(text, looks, address, words || shownAs(address));
  relook(text, looks, (run) => linked(run, address, looks), true);
  getSelection()!.collapseToEnd();
}

/** Puts words in where the caret is that are a link. */
function putLink(
  text: HTMLElement,
  looks: Looks,
  address: string,
  words: string,
) {
  const range = rangeIn(text)!;
  const place = placeOf(range.startContainer, range.startOffset);
  if (!place || !isFree(place.p)) return;
  const { p, at } = place;
  among(place, at, looks, (_, all) => {
    const beside = { as: PLAIN, ...besideIn(all, at), text: words };
    return [linked(beside, address, looks)];
  });
  goTo({ p, at: at + lengthOf(words) });
}

/** Has the words of the link there is be words like those beside them. */
export function unlink(text: HTMLElement, looks: Looks) {
  const here = linkAt(text, looks);
  if (!here) return;
  holding(text, () =>
    among(here, here.to, looks, (runs, all) => {
      const near = besideIn(all, here.at) ?? { as: PLAIN };
      const { b: _b, i: _i, u: _u, s: _s, ...beside } = near;
      return runs.map(({ rid: _, anchor: _a, link: _l, ...run }) => {
        if (run.kept) return run;
        const { text, b, i, s } = run;
        const own = Object.entries({ text, b, i, s });
        return {
          ...beside,
          ...Object.fromEntries(own.filter(([, said]) => said !== undefined)),
        };
      });
    }),
  );
}

const ADDRESS = /^(https?:\/\/|www\.)[^\s]+\.[^\s]+$/i;
const MAIL = /^[\p{L}\d._%+-]+@[\p{L}\d-]+(\.[\p{L}\d-]+)+$/u;

/** An address at the end of some words, and how many letters come after it: what ends a sentence
 * isn't of it, nor a bracket that began before it. */
export function lastAddress(words: string) {
  const [said = ""] = /\S+$/.exec(words) ?? [];
  const from = /^[("'\u201c\u2018[<]*/.exec(said)![0].length;
  let bare = said.slice(from).replace(/[.,;:!?"'\u201d\u2019>\]]+$/, "");
  if (bare.endsWith(")") && !bare.includes("(")) bare = bare.slice(0, -1);
  if (!ADDRESS.test(bare) && !MAIL.test(bare)) return null;
  const address = addressOf(bare);
  return (
    address && { address, words: bare, after: said.length - from - bare.length }
  );
}

/** What a space or Enter makes of an address that was typed before it: a link. */
export function typedLink(
  text: HTMLElement,
  looks: Looks,
): (() => void) | null {
  const range = rangeIn(text);
  const place = range?.collapsed
    ? placeOf(range.startContainer, range.startOffset)
    : null;
  if (!place || !isFree(place.p)) return null;
  const { p, at } = place;
  const [head] = parted(looks.words(p), at);
  const found = lastAddress(head.map((run) => run.text).join(""));
  if (!found) return null;
  const to = at - found.after;
  const from = to - lengthOf(found.words);
  const [, own] = parted(head, from);
  if (own.some((run) => run.rid || run.anchor || run.kept)) return null;
  return () =>
    holding(text, () =>
      among({ p, at: from }, to, looks, (runs) =>
        runs.map((run) => linked(run, found.address, looks)),
      ),
    );
}

/** An address that's pasted is a link: of the words that are selected, or it's put in as one. Says
 * whether it was one. */
export function pasteLink(text: HTMLElement, looks: Looks, pasted: string) {
  const said = pasted.trim();
  if (!/^https?:\/\/\S+$/i.test(said) || !addressOf(said)) return false;
  const range = rangeIn(text);
  const from = range && placeOf(range.startContainer, range.startOffset);
  const to = range && placeOf(range.endContainer, range.endOffset);
  if (!from || !to || !isFree(from.p)) return false;
  if (from.p === to.p && from.at < to.at) setLink(text, looks, said);
  else {
    cut(text, looks, true);
    putLink(text, looks, said, said);
  }
  return true;
}
