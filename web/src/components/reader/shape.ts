import type { Dress, WordRun } from "@/lib/files";
import { isMeant, rangeIn } from "./lines";
import type { Dressing } from "./dressing";
import { blocksIn, cellAround, wholeOf } from "./looks";
import { isKept, isLocked, lengthOf, piecesOf, saidOf } from "./paragraphs";

/** What Enter, Backspace, Delete and Tab do to the paragraphs of a Word document. A browser knows
 * paragraphs as boxes with words in them, and leaves each as it was drawn; here they get the look
 * they'll have in the file. Letters within one are the browser's. */

/** A place in a paragraph, in letters from its start. */
export type Place = { p: HTMLElement; at: number };

export const isTable = (one: Element) => one.tagName !== "P";

/** The paragraph something is in, or the first of its pieces. */
function paragraphOf(node: Node): HTMLElement | null {
  const at = node instanceof Element ? node : node.parentElement;
  const p = at?.closest("p");
  return p && !p.closest(".word-thing, .word-anchor") ? wholeOf(p)[0]! : null;
}

/** How many letters of a paragraph are before a place in the page. One that isn't in it is before
 * all of them, or after. */
function lettersTo(p: HTMLElement, node: Node, offset: number) {
  let sum = 0;
  const at = document.createRange();
  at.setStart(node, offset);
  for (const piece of wholeOf(p))
    for (const one of piecesOf(piece)) {
      if (one.node === node) return sum + lengthOf(one.text.slice(0, offset));
      if (at.comparePoint(one.node, 0) >= 0) return sum;
      sum += lengthOf(one.text);
    }
  return Math.min(sum, lengthIn(p));
}

/** How many letters it has. A break at its very end only gives it its height. */
export function lengthIn(p: HTMLElement) {
  const all = wholeOf(p).flatMap((piece) => [...piecesOf(piece)]);
  const sum = all.reduce((sum, { text }) => sum + lengthOf(text), 0);
  return all.at(-1)?.text === "\n" ? sum - 1 : sum;
}

/** Where a place is in the page: in the words before it, so that what's typed there looks like
 * them. */
function spotAt({ p, at }: Place): [Node, number] {
  let left = at;
  for (const piece of wholeOf(p))
    for (const { node, text } of piecesOf(piece)) {
      const parent = node.parentNode!;
      const index = () => [...parent.childNodes].indexOf(node);
      if (node instanceof Text) {
        const length = lengthOf(text);
        if (left <= length)
          return [node, [...text].slice(0, left).join("").length];
        left -= length;
      } else {
        if (!left) return [parent, index()];
        left--;
      }
    }
  const last = wholeOf(p).at(-1)!;
  return [last, last.childNodes.length];
}

export function goTo(from: Place, to = from) {
  getSelection()!.setBaseAndExtent(...spotAt(from), ...spotAt(to));
}

/** Does something to paragraphs, with the same letters selected after it as before. */
export function holding(text: HTMLElement, work: () => void) {
  if (isMeant(text)) return work();
  const range = rangeIn(text);
  const places = range && [
    placeOf(range.startContainer, range.startOffset),
    placeOf(range.endContainer, range.endOffset),
  ];
  work();
  const [from, to] = places ?? [];
  if (from?.p.isConnected && to?.p.isConnected) goTo(from, to);
}

export function placeOf(node: Node, offset: number): Place | null {
  const p = paragraphOf(node);
  return p && { p, at: lettersTo(p, node, offset) };
}

/** The paragraph the caret is in. */
export function paragraphAt(text: HTMLElement) {
  const range = rangeIn(text);
  return range && paragraphOf(range.startContainer);
}

/** And all of those that something is selected in. */
export function paragraphsAt(text: HTMLElement) {
  const range = rangeIn(text);
  if (!range || range.collapsed) return [paragraphAt(text)].filter((p) => !!p);
  return blocksIn(text).filter(
    (one) => !isTable(one) && range.intersectsNode(one),
  );
}

/** What's selected, if it's one thing that's kept among the words and nothing else. */
export function pickedIn(text: HTMLElement): HTMLElement | null {
  const range = rangeIn(text);
  if (!range || range.collapsed) return null;
  const from = placeOf(range.startContainer, range.startOffset);
  const to = placeOf(range.endContainer, range.endOffset);
  if (!from || from.p !== to?.p || to.at - from.at !== 1) return null;
  let left = from.at;
  for (const piece of wholeOf(from.p))
    for (const { node, text } of piecesOf(piece)) {
      if (!left && isKept(node)) return node;
      left -= lengthOf(text);
      if (left < 0) return null;
    }
  return null;
}

/** Puts right what the browser made of what was typed in a paragraph, wherever the caret is by
 * now: letters look like those that were there, in lines as high as they ask for, and so does a
 * line that has none left. */
export function refit(p: HTMLElement, text: HTMLElement, looks: Dressing) {
  if (!isFree(p)) return;
  if (lengthIn(p)) {
    const last = wholeOf(p).at(-1)!;
    // A caret stands behind something that's kept only if there's a break after it: right after
    // it, not in letters that a browser has made bold along with it.
    const [before, end] = [...piecesOf(last)].slice(-2).map(({ node }) => node);
    if (isKept(end ?? before!)) last.append(document.createElement("br"));
    else if (end?.nodeName === "BR" && isKept(before!)) {
      let box: Node = end;
      while (box.parentNode !== last) box = box.parentNode!;
      if (box !== end) last.replaceChild(end, box);
    }
    const strays = looks.strays(p);
    if (!strays.length && looks.fits(p)) return;
    holding(text, () => {
      looks.adopt(p, strays);
      looks.draw(p, looks.words(p));
    });
    return;
  }
  const run = looks.near.get(p);
  if (!run || p.querySelector("[data-run]")) return;
  const here = paragraphAt(text) === p;
  looks.draw(p, [{ ...run, text: "" }]);
  if (here) goTo({ p, at: 0 });
}

/** How what's typed at a letter will look: like what's before it, if that isn't a link. */
export const besideIn = (words: WordRun[], at: number) => {
  if (words.length === 1 && !words[0]!.text) return words[0];
  const [head, tail] = parted(words, at);
  const plain = ({ rid, anchor, kept }: WordRun) => !rid && !anchor && !kept;
  return head.filter(plain).at(-1) ?? tail.find(plain);
};

/** A line without words, where they'd look like that. */
export const emptied = (run?: WordRun) => (run ? [{ ...run, text: "" }] : []);

/** Does something to the letters of a paragraph from one to another. */
export function reword(
  { p, at }: Place,
  to: number,
  looks: Dressing,
  change: (runs: WordRun[], all: WordRun[]) => WordRun[],
) {
  const all = looks.words(p);
  const [head, rest] = parted(all, at);
  const [own, tail] = parted(rest, to - at);
  looks.draw(p, [...head, ...change(own, all), ...tail]);
}

/** Some runs in two, at a letter. */
export function parted(runs: WordRun[], at: number): [WordRun[], WordRun[]] {
  const [before, after]: [WordRun[], WordRun[]] = [[], []];
  let left = at;
  for (const run of runs) {
    const letters = [...(run.text ?? "")];
    const head = letters.slice(0, Math.max(0, left)).join("");
    const tail = letters.slice(Math.max(0, left)).join("");
    if (head) before.push({ ...run, text: head });
    if (tail) after.push({ ...run, text: tail });
    left -= letters.length;
  }
  return [before, after];
}

/** The paragraphs and tables beside something, in the same cell or outside of all. On a slide each
 * box is by itself. */
export function besides(one: HTMLElement) {
  const box = one.closest<HTMLElement>(".slide-text, .slide-cell");
  if (box) return blocksIn(box);
  const cell = cellAround(one);
  const root = one.closest(".word-paper")!;
  const all = [...root.querySelectorAll<HTMLElement>(".word-page")];
  const texts = cell ? [cell] : all;
  return texts.flatMap(blocksIn).filter((other) => cellAround(other) === cell);
}

/** Takes a paragraph or a table out. If a section began with it, that begins with what's next. */
function gone(one: HTMLElement) {
  const { begin, section } = one.dataset;
  if (begin && !cellAround(one)) {
    const all = besides(one);
    const next = all[all.indexOf(one) + 1];
    if (next && next.dataset.section === section) next.dataset.begin ??= begin;
  }
  for (const piece of isTable(one) ? [one] : wholeOf(one)) {
    const box = piece.parentElement!;
    // On a phone a table is in a box of its own, to be moved sideways.
    if (box.classList.contains("word-scroll")) box.remove();
    else piece.remove();
    if (box.classList.contains("word-columns")) unbox(box);
  }
}

/** Takes columns away that nothing is left in. The first of a section stay while they go on on the
 * next page: what's there comes back to them. */
function unbox(box: HTMLElement) {
  const text = box.closest(".word-page")!;
  const all = [...text.querySelectorAll<HTMLElement>(".word-columns")];
  const goes = (one?: HTMLElement) => one?.dataset.goes !== undefined;
  for (let at = all.indexOf(box); at >= 0; at--) {
    const one = all[at]!;
    if (one.querySelector("p, table")) return;
    if (!goes(one) && goes(all[at + 1])) return;
    one.remove();
    all.splice(at, 1);
    if (!goes(one)) return;
  }
}

/** Sees to what's about to be done to a text where it's about its paragraphs. Says whether that
 * has been done, and isn't for the browser any more. */
export function reshape(
  event: InputEvent,
  text: HTMLElement,
  looks: Dressing,
): boolean {
  const { inputType: type, data } = event;
  if (type === "insertFromDrop") {
    drop(event, text, looks);
    return true;
  }
  const at = rangeIn(text);
  if (!at) return false;
  const place = placeOf(at.startContainer, at.startOffset);
  if (type === "insertText" && data && place && typeAs(place, data, looks))
    return true;
  if (place && !isLocked(place.p)) {
    // Of what's selected, it's the first letter that counts.
    const first = place.at + (at.collapsed ? 0 : 1);
    const run = besideIn(looks.words(place.p), first);
    // One that's just been emptied goes on looking as it did.
    if (run) looks.near.set(place.p, run);
  }
  if (type === "insertParagraph") {
    if (!at.collapsed) cut(text, looks, true);
    return enter(text, looks);
  }
  const out = type.startsWith("delete");
  if (at.collapsed) {
    if (!out) return false;
    if (type.endsWith("Backward")) return back(text, looks);
    return type.endsWith("Forward") && ahead(text, looks);
  }
  if (!several(at, out)) return false;
  if (out) {
    cut(text, looks);
    return true;
  }
  if (!type.startsWith("insert")) return false;
  cut(text, looks, true);
  if (data) document.execCommand("insertText", false, data);
  return true;
}

/** Types the first letters of those that a look was set for. The ones after them are typed beside
 * them, and look like them. Says whether there was one for this place. */
function typeAs({ p, at }: Place, data: string, looks: Dressing) {
  const { typing } = looks;
  looks.typing = undefined;
  if (typing?.p !== p || typing.at !== at || !getSelection()!.isCollapsed)
    return false;
  const { look } = looks.of(p);
  const [bold, italic, under, struck] = MARKS.map((name) =>
    document.queryCommandState(name),
  );
  const { b: _b, i: _i, u: _u, s: _s, ...run } = typing.run;
  const [head, tail] = parted(looks.words(p), at);
  const marks: WordRun = {
    ...(bold !== !!look.b && { b: bold }),
    ...(italic !== !!look.i && { i: italic }),
    ...(under && { u: true }),
    ...(struck && { s: true }),
  };
  looks.draw(p, [...head, { ...run, ...marks, text: data }, ...tail]);
  goTo({ p, at: at + lengthOf(data) });
  return true;
}

/** What's dropped on a text comes as words only, as what's pasted does. */
export function drop(event: InputEvent, text: HTMLElement, looks: Dressing) {
  const [at] = event.getTargetRanges();
  const words = event.dataTransfer?.getData("text/plain");
  if (!at || !words || !text.contains(at.startContainer)) return;
  getSelection()!.collapse(at.startContainer, at.startOffset);
  put(text, looks, words);
}

/** Whether what's selected is more than some letters of a paragraph: the end of a page is, and when
 * it's to be taken out, all of them are, too. */
function several(at: Range, out: boolean) {
  const from = placeOf(at.startContainer, at.startOffset);
  const to = placeOf(at.endContainer, at.endOffset);
  if (!from || !to || from.p !== to.p || isLocked(from.p)) return true;
  const ends = [...from.p.querySelectorAll("[data-break]")];
  if (ends.some((one) => at.intersectsNode(one))) return true;
  return out && !from.at && to.at === lengthIn(from.p);
}

/* Enter. */

/** A new paragraph before another one. The page or the section that began with that begins with
 * this one now. */
export function precede(
  p: HTMLElement,
  looks: Dressing,
  runs: WordRun[],
  what: { like?: string; look?: Dress },
): HTMLElement {
  const fresh = looks.make(p, "before", runs, what);
  const { begin } = p.dataset;
  if (begin) fresh.dataset.begin = begin;
  delete p.dataset.begin;
  return fresh;
}

const MARKS = ["bold", "italic", "underline", "strikeThrough"];
export const marked = () =>
  MARKS.filter((name) => document.queryCommandState(name));

export function enter(text: HTMLElement, looks: Dressing): boolean {
  const range = rangeIn(text);
  const place = range && placeOf(range.startContainer, range.startOffset);
  if (!place || isLocked(place.p)) return false;
  const { p, at } = place;
  const shape = looks.of(p);
  const words = looks.words(p);
  const length = lengthIn(p);
  if (shape.list && !length) {
    // Nothing in it: the list ends here, or goes on a level further out.
    if (!looks.deeper(p, -1)) looks.say(p, looks.unlisted(p));
    goTo({ p, at: 0 });
    return true;
  }
  const next = looks.next(p);
  const like = p.dataset.id ?? p.dataset.like;
  const same = { like, look: saidOf(p) };
  if (at === length && next !== undefined) {
    const fresh = looks.make(p, "after", [], { look: { style: next } });
    goTo({ p: fresh, at: 0 });
  } else if (!at && length) {
    // One without words comes before it.
    precede(p, looks, emptied(besideIn(words, 0)), same);
    goTo({ p, at: 0 });
  } else {
    const typing = marked();
    const [head, tail] = parted(words, at);
    const rest = tail.length ? tail : emptied(besideIn(words, at));
    looks.draw(p, head);
    const fresh = looks.make(p, "after", rest, same);
    goTo({ p: fresh, at: 0 });
    const now = marked();
    for (const name of MARKS)
      if (typing.includes(name) !== now.includes(name))
        document.execCommand(name);
  }
  return true;
}

const LINES = /\r\n?|[\n\f\v\u2028\u2029]/;

/** Puts words where the caret is, or in place of what's selected. Each line of them is a paragraph,
 * as if Enter had been pressed after the one before. */
export function put(text: HTMLElement, looks: Dressing, words: string) {
  const [first = "", ...lines] = words.split(LINES);
  cut(text, looks, true);
  const range = rangeIn(text);
  const place = range && placeOf(range.startContainer, range.startOffset);
  if (!place || isLocked(place.p)) return;
  if (!lines.length)
    return void document.execCommand("insertText", false, first);
  const { p, at } = place;
  const all = looks.words(p);
  const [head, tail] = parted(all, at);
  const beside = besideIn(all, at);
  const next = at === lengthIn(p) ? looks.next(p) : undefined;
  const like = p.dataset.id ?? p.dataset.like;
  const same = { like, look: saidOf(p) };
  const said = next === undefined ? same : { look: { style: next } };
  const own = next === undefined ? beside : undefined;
  const some = (words: WordRun[], run?: WordRun) =>
    words.length ? words : emptied(run);
  looks.draw(
    p,
    some(first ? [...head, { ...beside, text: first }] : head, beside),
  );
  let last = p;
  lines.forEach((line, at) => {
    const rest = at === lines.length - 1 ? tail : [];
    const words = line ? [{ ...own, text: line }, ...rest] : rest;
    last = looks.make(last, "after", some(words, own), said);
  });
  goTo({ p: last, at: lengthOf(lines.at(-1)!) });
}

/* Backspace and Delete, where a paragraph begins and ends. */

/** Takes out the letter beside a caret where that's something that's kept, or the end of a page,
 * or the next one if that isn't seen. Says whether it has been done, or else where the caret is
 * without counting what isn't seen. */
function nip(
  { p, at }: Place,
  step: 1 | -1,
  text: HTMLElement,
  looks: Dressing,
): number | true {
  const special = "[data-kept], [data-break]";
  if (!wholeOf(p).some((one) => one.querySelector(special))) return at;
  const words = looks.words(p);
  const letter = (at: number) =>
    at < 0 ? undefined : parted(parted(words, at)[1], 1)[0][0];
  const from = step < 0 ? at - 1 : at;
  let place = from;
  while (letter(place)?.kept && !letter(place)!.held?.length) place += step;
  const run = letter(place);
  if (run && (run.kept || BREAK.test(run.text ?? "") || place !== from)) {
    goTo({ p, at: place }, { p, at: place + 1 });
    cut(text, looks);
    return true;
  }
  return step < 0 ? place + 1 : place;
}

function back(text: HTMLElement, looks: Dressing): boolean {
  const range = rangeIn(text)!;
  const place = placeOf(range.startContainer, range.startOffset);
  if (!place) return false;
  const at = isLocked(place.p) ? place.at : nip(place, -1, text, looks);
  if (at) return at === true;
  const { p } = place;
  const shape = looks.of(p);
  // First its sign goes, then how far in it is, and then what parts it from the one before.
  const usual = looks.indents(p);
  const plain = shape.left === usual.left && shape.first === usual.first;
  if (shape.list) looks.say(p, { list: null, left: shape.left, first: 0 });
  else if (!plain) looks.say(p, usual);
  else {
    const all = besides(p);
    const before = all[all.indexOf(p) - 1];
    if (before && !isTable(before) && !unbroken(before, looks))
      join(before, p, looks);
    return true;
  }
  goTo({ p, at: 0 });
  return true;
}

function ahead(text: HTMLElement, looks: Dressing): boolean {
  const range = rangeIn(text)!;
  const place = placeOf(range.startContainer, range.startOffset);
  if (!place) return false;
  const at = isLocked(place.p) ? place.at : nip(place, 1, text, looks);
  if (at === true || at < lengthIn(place.p)) return at === true;
  const all = besides(place.p);
  const next = all[all.indexOf(place.p) + 1];
  if (next && !isTable(next)) join(place.p, next, looks);
  return true;
}

/** Where a page ends or a column. */
const BREAK = /[\f\v]$/;

/** Takes the end of a page out of a paragraph that ends with it, and all of one that's nothing
 * else. Says whether there was one. */
function unbroken(p: HTMLElement, looks: Dressing) {
  if (isLocked(p)) return false;
  const words = looks.words(p);
  if (!BREAK.test(words.at(-1)?.text ?? "")) return false;
  const [rest] = parted(words, lengthIn(p) - 1);
  if (rest.length || hangingFrom(p).length)
    looks.draw(p, rest.length ? rest : emptied(words[0]));
  else gone(p);
  return true;
}

/** Makes one paragraph of two. It looks like the first, unless there's nothing in that. One that
 * can't be typed in is selected, to be taken out if that's wanted. */
function join(one: HTMLElement, other: HTMLElement, looks: Dressing) {
  const [locked, open] = isLocked(one) ? [one, other] : [other, one];
  if (isLocked(locked)) {
    if (!lengthIn(open)) gone(open);
    const box = locked.parentElement!;
    const at = [...box.childNodes].indexOf(locked);
    return getSelection()!.setBaseAndExtent(box, at, box, at + 1);
  }
  const length = lengthIn(one);
  if (!length && !hangingFrom(one).length) {
    gone(one);
    return goTo({ p: other, at: 0 });
  }
  const words = [...looks.words(one), ...looks.words(other)];
  one.prepend(...hangingFrom(one), ...hangingFrom(other));
  gone(other);
  looks.draw(one, words);
  goTo({ p: one, at: length });
}

/* What's selected. */

export type Part = {
  one: HTMLElement;
  from: number;
  to: number;
  length: number;
};

/** What's selected, cell by cell: the paragraphs with their letters, and tables that are selected
 * as a whole, with something around them. */
export function partsOf(all: Range, text: HTMLElement): Part[][] {
  const groups = new Map<Element | null, Part[]>();
  let taken: HTMLElement | null = null;
  for (const one of blocksIn(text)) {
    if (taken?.contains(one) || !all.intersectsNode(one)) continue;
    const cell = cellAround(one);
    const part: Part = { one, from: 0, to: 0, length: 0 };
    if (isTable(one)) {
      if (!around(all, one)) continue;
      taken = one;
    } else {
      part.length = lengthIn(one);
      part.from = one.contains(all.startContainer)
        ? lettersTo(one, all.startContainer, all.startOffset)
        : 0;
      part.to = one.contains(all.endContainer)
        ? lettersTo(one, all.endContainer, all.endOffset)
        : part.length;
    }
    const group = groups.get(cell);
    if (group) group.push(part);
    else groups.set(cell, [part]);
  }
  return [...groups.values()];
}

/** Whether all of a table is selected, and something else with it. */
function around(all: Range, table: HTMLElement) {
  const { startContainer: from, endContainer: to } = all;
  const [begins, ends] = [table.contains(from), table.contains(to)];
  if (begins && ends) return false;
  const rest = document.createRange();
  rest.selectNodeContents(table);
  if (begins) rest.setEnd(from, all.startOffset);
  if (ends) rest.setStart(to, all.endOffset);
  return (!begins && !ends) || !rest.toString().trim();
}

/** Takes out what's selected, from each cell by itself so that they stay. When something is to be
 * `typed` in its place, there's a paragraph for that. */
export function cut(text: HTMLElement, looks: Dressing, typed = false) {
  const all = rangeIn(text);
  if (!all || all.collapsed) return;
  let place: Place | undefined;
  for (const group of partsOf(all, text).reverse())
    place = takeOut(group, looks, typed) ?? place;
  if (place) goTo(place);
}

function takeOut(
  group: Part[],
  looks: Dressing,
  typed: boolean,
): Place | undefined {
  const beside = besides(group[0]!.one);
  // Where it ends as another paragraph begins, what parts that one from those before it is
  // selected too, and nothing of its words.
  const end = group.at(-1)!;
  const next =
    group.length > 1 && !end.to && isFree(end.one) && group.pop()!.one;
  const [first, last] = [group[0]!, group.at(-1)!];
  const [before] = parted(wordsOf(first, looks), first.from);
  const [, after] = parted(wordsOf(last, looks), last.to);
  let words = [...before, ...after];
  let stays: HTMLElement | undefined;
  // What's left looks like the first, unless there's nothing of that.
  if (isFree(first.one) && (before.length || !after.length || first === last))
    stays = first.one;
  else if (isFree(last.one)) stays = last.one;
  let joined = stays !== last.one && after.length ? last.one : undefined;
  if (next && !typed) {
    if (before.length) {
      words = [...before, ...looks.words(next)];
      joined = next;
    } else stays = next;
  }
  const out = group
    // One that can't be typed in goes if all of it was selected.
    .filter(
      ({ one, from, to, length }) => !isLocked(one) || (!from && to === length),
    )
    .map(({ one }) => one)
    .filter((one) => one !== stays);
  if (joined && !out.includes(joined)) out.push(joined);
  const at = stays === first.one ? before.reduce(count, 0) : 0;
  if (stays) {
    if (joined) stays.prepend(...hangingFrom(stays), ...hangingFrom(joined));
    if (stays !== next)
      looks.draw(stays, words.length ? words : lineOf(first, looks));
    for (const one of out) gone(one);
    return { p: stays, at };
  }
  // Nothing that was selected can be typed in: it goes on beside it, or in a new one.
  const [low, high] = [beside.indexOf(first.one), beside.indexOf(last.one)];
  const [above, below] = [beside[low - 1], beside[high + 1]];
  const place =
    below && isFree(below)
      ? { p: below, at: 0 }
      : above && isFree(above)
        ? { p: above, at: lengthIn(above) }
        : { p: looks.make(first.one, "before", [], {}), at: 0 };
  for (const one of out) gone(one);
  return place;
}

/** Whether something is a paragraph that can be typed in. */
export const isFree = (one: HTMLElement) => !isTable(one) && !isLocked(one);
const wordsOf = ({ one }: Part, looks: Dressing) =>
  isFree(one) ? looks.words(one) : [];
/** A line without words that goes on looking like those it had. */
const lineOf = (part: Part, looks: Dressing) =>
  emptied(besideIn(wordsOf(part, looks), part.from + 1));
const hangingFrom = (p: HTMLElement) => p.querySelectorAll(".word-anchor");
const count = (sum: number, run: WordRun) => sum + lengthOf(run.text ?? "");

/* Tab. */

/** Has the items of a list that are selected go in or out by a level. A tab within the words of
 * one is a tab. Says whether it was about that. */
export function level(
  text: HTMLElement,
  looks: Dressing,
  step: 1 | -1,
): boolean {
  const range = rangeIn(text);
  const from = range && placeOf(range.startContainer, range.startOffset);
  const to = range && placeOf(range.endContainer, range.endOffset);
  if (!from || !to || cellAround(from.p) || (from.p === to.p && from.at))
    return false;
  const items = blocksIn(text).filter(
    (one) => range.intersectsNode(one) && isFree(one) && looks.leveled(one),
  );
  if (!items.length) return false;
  holding(text, () => {
    for (const p of items) looks.deeper(p, step);
  });
  return true;
}
