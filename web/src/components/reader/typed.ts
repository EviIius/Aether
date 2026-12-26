import type { Standing } from "./changes";
import { drawText } from "./paragraphs";
import { rangeIn, selected } from "./lines";

/** Typing on a Word page: what the browser leaves behind that a page doesn't have is put right
 * before it's laid again, and the paragraphs are found as they now stand, to be read back. */

const FOLLOWING = Node.DOCUMENT_POSITION_FOLLOWING;

/** The paragraphs of a document, not those in what floats over it. */
const paragraphsIn = (text: ParentNode) =>
  [...text.querySelectorAll<HTMLElement>("p")].filter(
    (p) => !p.closest(".word-anchor, .word-thing"),
  );

/* Cells. The browser doesn't know them for what they are, as they're drawn in a grid: left alone,
   it joins the words of one with those of the one before. */

const cellOf = (node: Node) =>
  (node instanceof Element ? node : node.parentElement!).closest(".word-cell");

/** What's done here is told as something typed again, by Safari. */
let busy = false;

/** Before something is typed or taken out: words stay in their cell, and a cell without any stays
 * too. Says whether it has been seen to here, and isn't for the browser any more. */
export function kept(event: InputEvent, text: HTMLElement): boolean {
  const { inputType: type, data } = event;
  const at = rangeIn(text);
  if (!at || busy) return false;
  const out = type.startsWith("delete");
  if (at.collapsed) return out && edge(at, text, /Backward$/.test(type));
  const typed = type.startsWith("insert");
  const [from, to] = [at.startContainer, at.endContainer];
  // Typed over several paragraphs at once, words could end up in none.
  const several = typed && paragraphOf(from) !== paragraphOf(to);
  if (cellOf(from) === cellOf(to) && !several && !(out && whole(at)))
    return false;
  clear(text);
  if (type === "insertParagraph") document.execCommand(type);
  else if (typed && data) document.execCommand("insertText", false, data);
  return true;
}

/** Whether all words of the paragraphs a selection begins and ends in are in it. */
function whole(at: Range) {
  const from = paragraphOf(at.startContainer);
  const to = paragraphOf(at.endContainer);
  if (!from || !to) return false;
  const before = document.createRange();
  before.setStart(from, 0);
  before.setEnd(at.startContainer, at.startOffset);
  const after = document.createRange();
  after.setStart(at.endContainer, at.endOffset);
  after.setEnd(to, to.childNodes.length);
  return !filled(before) && !filled(after);
}

/** Whether there are words in something, or a picture. */
const filled = (range: Range) =>
  /[^\n]/.test(range.toString()) ||
  !!range
    .cloneContents()
    .querySelector("img, .word-thing, .word-math, .word-anchor, .word-kept");

const paragraphOf = (node: Node) =>
  (node instanceof Element ? node : node.parentElement!).closest("p");

/** Whether what's before a caret, or after it, is in another cell, or outside of the table. */
function edge(at: Range, text: HTMLElement, back: boolean) {
  const { startContainer: node } = at;
  const own = paragraphOf(node);
  if (!own) return false;
  const rest = document.createRange();
  rest.selectNodeContents(own);
  if (back) rest.setEnd(node, at.startOffset);
  else rest.setStart(node, at.startOffset);
  const left = rest.cloneContents();
  if (left.querySelector("img, [contenteditable]")) return false;
  // A break that a paragraph ends with only gives its last line its height.
  const breaks = (node: ParentNode & Node) =>
    node.querySelectorAll("br").length +
    node.textContent!.split("\n").length -
    1;
  const words = (node: Node) => node.textContent!.replaceAll("\n", "");
  const bare = !words(own) && breaks(own) < 2;
  if (words(left) || breaks(left) > (back && !bare ? 0 : 1)) return false;
  const all = paragraphsIn(text);
  const beside = all[all.indexOf(own) + (back ? -1 : 1)];
  return !beside || cellOf(beside) !== cellOf(own);
}

/** Takes out what's selected: from several cells each by itself, so that they stay. Tables that
 * are selected with something around them go as a whole, as in Word. */
export function clear(text: HTMLElement) {
  const all = rangeIn(text);
  if (!all || all.collapsed) return;
  const selection = getSelection()!;
  busy = true;
  // From the last to the first, so that the others stay where they are.
  for (const part of partsOf(all, text).map(endsOf).reverse()) {
    selection.setBaseAndExtent(...part);
    if (filled(selection.getRangeAt(0))) takeOut(part);
  }
  // Safari forgets then that the next letter is as bold as those that were there.
  if (!selection.isCollapsed) selection.collapseToStart();
  busy = false;
}

/** From where to where. Ranges themselves change with what's taken out, and don't come back. */
type Ends = [Node, number, Node, number];
const endsOf = (range: Range): Ends => [
  range.startContainer,
  range.startOffset,
  range.endContainer,
  range.endOffset,
];

function partsOf(all: Range, text: HTMLElement): Range[] {
  const { startContainer: from, endContainer: to } = all;
  if (cellOf(from) === cellOf(to)) return [all];
  const parts: { cell: Element | null; range: Range }[] = [];
  const tables = new Map<Element, boolean>();
  const add = (cell: Element | null, range: Range) => {
    const last = parts.at(-1);
    if (last?.cell === cell)
      last.range.setEnd(range.endContainer, range.endOffset);
    else parts.push({ cell, range });
  };
  for (const p of paragraphsIn(text)) {
    if (!all.intersectsNode(p) || !p.isContentEditable) continue;
    const part = document.createRange();
    const table = tableOf(p, text);
    if (table && !tables.has(table)) {
      const gone = around(all, table);
      tables.set(table, gone);
      if (gone) {
        part.selectNode(table);
        add(null, part);
      }
    }
    if (table && tables.get(table)) continue;
    part.selectNodeContents(p);
    if (all.compareBoundaryPoints(Range.START_TO_START, part) > 0)
      part.setStart(from, all.startOffset);
    if (all.compareBoundaryPoints(Range.END_TO_END, part) < 0)
      part.setEnd(to, all.endOffset);
    add(cellOf(p), part);
  }
  return parts.map(({ range }) => range);
}

/** The outermost table something is in. */
function tableOf(node: Element, text: HTMLElement) {
  let found: Element | null = null;
  for (
    let at = node.closest(".word-table");
    at && text.contains(at);
    at = at.parentElement!.closest(".word-table")
  )
    found = at;
  return found;
}

/** Whether all of a table is selected, and something else with it. */
function around(all: Range, table: Element) {
  const { startContainer: from, endContainer: to } = all;
  const [begins, ends] = [table.contains(from), table.contains(to)];
  if (begins && ends) return false;
  const rest = document.createRange();
  rest.selectNodeContents(table);
  if (begins) rest.setEnd(from, all.startOffset);
  if (ends) rest.setStart(to, all.endOffset);
  return (!begins && !ends) || !filled(rest);
}

/** Whether the browser takes out what words stand in when they're all taken, as Safari does with
 * cells. It shows the first time. */
let greedy = false;

function takeOut(part: Ends) {
  const own = paragraphOf(part[0]);
  if (!greedy) {
    document.execCommand("delete");
    if (!own || own.isConnected) return;
    document.execCommand("undo");
    greedy = true;
    getSelection()!.setBaseAndExtent(...part);
  }
  // A letter put in its place is taken out by itself.
  document.execCommand("insertText", false, "x");
  document.execCommand("delete");
}

/** Goes to the next cell of a table, or the one before, with its words selected as in Word. Says
 * whether there's one. */
export function toCell(text: HTMLElement, step: 1 | -1): boolean {
  const selection = getSelection();
  const own = selection?.anchorNode && cellOf(selection.anchorNode);
  if (!own || !text.contains(own)) return false;
  const table = own.closest(".word-table")!;
  const cells = [...table.querySelectorAll<HTMLElement>(".word-cell")].filter(
    (cell) =>
      cell.closest(".word-table") === table &&
      cell.querySelector("p:not([contenteditable=false])"),
  );
  const next = cells[cells.indexOf(own as HTMLElement) + step];
  if (!next) return false;
  const words = [
    ...next.querySelectorAll<HTMLElement>("p:not([contenteditable=false])"),
  ].filter((p) => cellOf(p) === next);
  if (!words.length) return false;
  const range = document.createRange();
  range.selectNodeContents(words[0]!);
  const last = words.at(-1)!;
  range.setEnd(last, last.childNodes.length);
  if (!range.toString()) range.collapse(true);
  selection.removeAllRanges();
  selection.addRange(range);
  next.scrollIntoView({ block: "nearest" });
  return true;
}

/** Puts right what typing left behind. */
export function tidy(text: HTMLElement) {
  housed(text);
  split(text);
  tabs(text);
  turns(text);
  links(text);
}

/** Where everything has been taken out, Safari leaves tables without cells, and what's typed then
 * stands in no paragraph: it's put in one, and what's left of the tables goes. */
function housed(text: HTMLElement) {
  const husks = text.querySelectorAll(".word-rows:not(:has(.word-cell))");
  const cell = cellOf(getSelection()?.anchorNode ?? text);
  const boxes = [
    text,
    ...text.querySelectorAll(":scope > .word-run, .word-run > .word-columns"),
  ];
  if (cell && text.contains(cell)) boxes.push(cell);
  const stray = boxes.filter((box) => [...box.childNodes].some(loose));
  if (!text.querySelector("p") && !stray.length && !husks.length) {
    // Nothing at all is left: there's always a place to type.
    const p = paragraph(text, [document.createElement("br")]);
    text.replaceChildren(p);
    getSelection()?.collapse(p, 0);
    return;
  }
  if (!husks.length && !stray.length) return;
  const own = selected(text);
  for (const rows of husks) {
    const table = rows.closest(".word-table")!;
    const words = [...rows.childNodes].filter((one) => one.textContent);
    if (words.length) table.before(paragraph(table.parentElement!, words));
    rows.remove();
    if (!table.querySelector(".word-cell")) table.remove();
  }
  for (const box of stray) {
    for (const made of [...box.childNodes].filter(isMade))
      (made as Element).replaceWith(paragraph(box, [...made.childNodes]));
    let held: Node[] = [];
    for (const node of [...box.childNodes, null]) {
      if (node && loose(node)) {
        held.push(node);
        continue;
      }
      const words = held.some((one) => one.textContent);
      if (words || (held.length && !box.querySelector("p"))) {
        const p = paragraph(box, held);
        if (node) box.insertBefore(p, node);
        else box.append(p);
      } else
        for (const one of held as ChildNode[]) {
          // Nothing but where the caret is.
          const near = node?.nodeName === "P" ? node : box.querySelector("p");
          if ((one as HTMLElement).dataset?.caret === undefined) one.remove();
          else (near as HTMLElement).prepend(one);
        }
      held = [];
    }
  }
  own?.();
}

/** The same for a box on a slide: there's always a paragraph in it, like the first one was. */
export function housedIn(box: HTMLElement) {
  if (box.querySelector("p") && ![...box.childNodes].some(loose)) return;
  const own = selected(box);
  const stray = [...box.childNodes].filter((node) => node.nodeName !== "P");
  const p = document.createElement("p");
  const { first = "", cell } = box.dataset;
  const there = box.querySelector(`[data-id="${CSS.escape(first)}"]`);
  // A copy, or a new cell, is only like the one that has that.
  p.dataset[there || cell !== first ? "like" : "id"] = first;
  box.insertBefore(p, stray[0] ?? box.firstChild);
  p.append(...stray);
  if (!p.textContent && !p.querySelector("br"))
    p.append(document.createElement("br"));
  own?.();
}

/** Puts right what typing left behind in a box on a slide. */
export function tidyIn(box: HTMLElement) {
  housedIn(box);
  tabs(box);
  links(box);
}

/** Words, or a line break, that stand in no paragraph; or in a box the browser made for them. */
const loose = (node: Node) =>
  node instanceof Text ? !!node.data.trim() : isMade(node) || isInline(node);
const isInline = (node: Node) =>
  /^(SPAN|FONT|BR|A|B|I|U|S|EM|STRONG)$/.test(node.nodeName);
const isMade = (node: Node) =>
  node.nodeName === "DIV" && !(node as Element).className;

/** A paragraph for what stands in none. It's the first of its box if that's gone. */
function paragraph(box: Element, words: Node[]) {
  const p = document.createElement("p");
  const { first } = (box as HTMLElement).dataset;
  const root = box.closest(".word-page") ?? box;
  if (first && !root.querySelector(`[data-id="${CSS.escape(first)}"]`))
    p.dataset.id = first;
  p.append(...words);
  return p;
}

/** Enter makes two paragraphs of one, both with everything that was said of it: what's true of
 * only one of them is taken from the other. */
function split(text: HTMLElement) {
  let before: HTMLElement | null = null;
  for (const p of paragraphsIn(text)) {
    const { dataset } = p;
    const twin =
      !!dataset.id && before?.dataset.id === dataset.id && !dataset.rest;
    if (twin) {
      delete dataset.begin;
      delete dataset.turned;
    }
    // One that goes on in the next columns ends its box, and what goes on there begins it.
    if (dataset.parted && p.nextElementSibling) delete dataset.parted;
    const { rest, of } = dataset;
    if (rest && !begins(p)) {
      delete dataset.rest;
      delete dataset.of;
    } else if (rest && before?.dataset.parted !== rest) {
      // Undone, its beginning no longer says so. If that's gone, this is all there is of it.
      if (before && [before.dataset.id, before.dataset.of].includes(of))
        before.dataset.parted = rest;
      else {
        delete dataset.rest;
        delete dataset.of;
        if (of) dataset.id = of;
      }
    }
    before = p;
  }
}

/** Whether something is the first in columns that others go on in. */
function begins(p: HTMLElement) {
  const before = p.previousElementSibling;
  if (before && !before.classList.contains("word-gaps")) return false;
  return p.parentElement!.dataset.goes !== undefined;
}

/** A tab has an element of its own. What's typed beside one lands in there, and one that's
 * pasted has none yet. */
function tabs(text: HTMLElement) {
  const full = [...text.querySelectorAll<HTMLElement>(".word-tab")].filter(
    (tab) => tab.textContent !== "\t",
  );
  const bare: Text[] = [];
  for (const p of paragraphsIn(text)) {
    if (!p.textContent!.includes("\t")) continue;
    const walk = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
    for (let node = walk.nextNode(); node; node = walk.nextNode())
      if (
        node.textContent!.includes("\t") &&
        !node.parentElement!.closest(".word-tab, .word-anchor, .word-thing")
      )
        bare.push(node as Text);
  }
  if (!full.length && !bare.length) return;
  const own = selected(text);
  const redrawn = (nodes: Node[]): Node[] =>
    nodes.map((node) => (node instanceof Text ? drawText(node.data) : node));
  for (const tab of full) tab.replaceWith(...redrawn([...tab.childNodes]));
  for (const node of bare) {
    // The caret's own mark may have cut it in two.
    const { parentElement } = node;
    if (!parentElement) continue;
    for (const piece of [...parentElement.childNodes])
      if (piece instanceof Text && piece.data.includes("\t"))
        piece.replaceWith(...redrawn([piece]));
  }
  own?.();
}

/** The end of a page has an element of its own, too, with a line break in it. What's typed before
 * one lands in there, with Safari in place of that. */
function turns(text: HTMLElement) {
  const torn = [...text.querySelectorAll("[data-break]")].filter(
    ({ childNodes: [first, more] }) => more || first?.nodeName !== "BR",
  );
  if (!torn.length) return;
  const own = selected(text);
  for (const one of torn) {
    one.before(...[...one.childNodes].filter((node) => node.nodeName !== "BR"));
    one.replaceChildren(document.createElement("br"));
  }
  own?.();
}

/** What's typed before or after a link isn't of it. Safari takes only the link from around its words
 * for that, and leaves the other letters in the boxes that make them look like one. */
function links(text: HTMLElement) {
  const boxes = new Map<Element, HTMLElement[]>();
  for (const link of text.querySelectorAll<HTMLElement>("[data-run] a")) {
    let box: Element = link;
    while (box.parentElement!.tagName !== "P") box = box.parentElement!;
    boxes.set(box, [...(boxes.get(box) ?? []), link]);
  }
  if (!boxes.size) return;
  const own = selected(text);
  for (const [box, all] of boxes) {
    const [before, after]: [Node[], Node[]] = [[], []];
    for (let at: Element = all[0]!; at !== box; at = at.parentElement!)
      before.unshift(...siblings(at)[0]);
    for (let at: Element = all.at(-1)!; at !== box; at = at.parentElement!)
      after.push(...siblings(at)[1]);
    box.before(...before);
    box.after(...after);
    const link = all[0]!.cloneNode(false) as HTMLElement;
    for (const one of all) one.replaceWith(...one.childNodes);
    box.replaceWith(link);
    link.append(box);
  }
  own?.();
}

/** What's before something in the same box, and what's after it. */
function siblings(one: ChildNode): [ChildNode[], ChildNode[]] {
  const all = [...one.parentNode!.childNodes];
  const at = all.indexOf(one);
  return [all.slice(0, at), all.slice(at + 1)];
}

/** Word's page ends say nothing any more of what comes after a change; in a table, of all of it.
 * That's where the caret is, or where something has been done `elsewhere`. */
export function forgetTurns(text: HTMLElement, elsewhere?: Element | null) {
  for (const at of [rangeIn(text)?.startContainer, elsewhere]) {
    if (!at || !text.contains(at)) continue;
    const near = at instanceof Element ? at : at.parentElement!;
    const from = tableOf(near, text) ?? near.closest("p");
    if (!from) continue;
    for (const name of ["turn", "turned"])
      for (const mark of text.querySelectorAll<HTMLElement>(`[data-${name}]`))
        if (from.compareDocumentPosition(mark) & FOLLOWING)
          delete mark.dataset[name];
  }
}

/** The paragraphs and tables as they now stand, in their order, each in all its pieces: one that
 * goes on in the columns of the next page is in two. */
export function standing(texts: HTMLElement[]): Standing[] {
  const found: Standing[] = [];
  /** The last paragraph. */
  let last: Standing | null = null;
  for (const text of texts)
    for (const element of text.querySelectorAll<HTMLElement>(
      "p, .word-table",
    )) {
      if (element.closest(".word-anchor, .word-thing")) continue;
      const { rest } = element.dataset;
      const before: HTMLElement | undefined =
        last?.rest?.at(-1) ?? last?.element;
      if (rest && last && before!.dataset.parted === rest) {
        (last.rest ??= []).push(element);
        continue;
      }
      const cell = element.parentElement!.closest<HTMLElement>(".word-cell");
      const one: Standing = { element, container: cell ?? text };
      if (element.tagName === "P") last = one;
      found.push(one);
    }
  return found;
}
