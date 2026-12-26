import type { CellFrame, Dress, TableLooks, WordRun } from "@/lib/files";
import {
  chosenOf,
  isAll,
  spotsOf,
  wider,
  withColumn,
  withoutColumns,
  withoutRows,
  withRow,
  type Box,
  type Cells,
  type Chosen,
  type Row,
} from "./cells";
import { isNew } from "./changes";
import { rangeIn } from "./lines";
import { blocksIn, cellAround, wholeOf, type Looks } from "./looks";
import { saidOf } from "./paragraphs";
import { besideIn, besides, emptied, goTo, isFree, lengthIn } from "./shape";
import { dress, layRows, linesOf, rowsOf, widen, widthsOf } from "./tables";
import type { Kit } from "./word";

/** Rows and columns that are put into a table or taken out of it, and new tables. What's new looks
 * like what it's beside, at once; the server says afterwards how all of it looks by the table's
 * style (`exactly`). */

const ASIDE = ".word-anchor, .word-thing";
const cellOf = (node: Node) =>
  (node instanceof Element ? node : node.parentElement!).closest<Box>(
    ".word-cell",
  );

/** Where the caret is, if that's in a table whose rows and columns can be changed. */
export function chosenIn(text: HTMLElement): Chosen | null {
  const range = rangeIn(text);
  const { commonAncestorContainer: around } = range ?? {};
  const element = around instanceof Element ? around : around?.parentElement;
  const table = element?.closest<HTMLElement>(".word-table");
  if (!table || table.closest(ASIDE) || table.dataset.fixed !== undefined)
    return null;
  const own = (node: Node) => {
    let box = cellOf(node);
    while (box && box.closest(".word-table") !== table)
      box = box.parentElement!.closest<Box>(".word-cell");
    return box;
  };
  const [from, to] = [own(range!.startContainer), own(range!.endContainer)];
  return chosenOf(
    table,
    linesOf(table),
    (box) =>
      box === from ||
      box === to ||
      (!range!.collapsed && range!.intersectsNode(box)),
  );
}

/** How many rows and columns of a table are selected, if they can be changed. */
export function cellsIn(text: HTMLElement): [number, number] | undefined {
  const range = rangeIn(text);
  if (!range?.collapsed) {
    const chosen = chosenIn(text);
    return chosen ? [chosen.rows.length, chosen.columns.length] : undefined;
  }
  // Asked with every letter that's typed: there it's only the cell.
  const cell = cellOf(range.startContainer);
  const table = cell?.closest<HTMLElement>(".word-table");
  if (!cell || !table || table.dataset.fixed !== undefined) return;
  if (!text.contains(table) || table.closest(ASIDE)) return;
  return [cell.rowSpan, cell.colSpan];
}

let made = 0;
const fresh = () => `+${++made}`;

/** What a new row or cell says it's like: the one of the document that this is, or is like. */
const nameOf = (name: string | undefined, like: string | undefined) =>
  name && !isNew(name) ? name : like;

const HAS = ["background", "padding", "writingMode"] as const;
const SIDES = ["top", "right", "bottom", "left"];

/** A new cell that looks like another. */
function another(like: Box, head = false): Box {
  const box = document.createElement(head ? "th" : "td");
  box.className = "word-cell";
  const { cell, like: from, anchor, under, exact } = like.dataset;
  const own = { like: nameOf(cell, from), anchor, under, exact };
  for (const [name, value] of Object.entries(own))
    if (value !== undefined) box.dataset[name] = value;
  box.dataset.cell = fresh();
  for (const name of HAS) box.style[name] = like.style[name];
  for (const side of SIDES)
    for (const name of [`--line-${side}`, `--out-${side}`])
      box.style.setProperty(name, like.style.getPropertyValue(name));
  return box;
}

/** A row that's as high as another. */
function lineLike(like: Row): Row {
  const line = document.createElement("tr");
  const { row, like: from, head: _, ...rest } = like.dataset;
  Object.assign(line.dataset, rest);
  const name = nameOf(row, from);
  if (name) line.dataset.like = name;
  line.style.height = like.style.height;
  return line;
}

/** How what's typed in a cell looks. */
type Words = { like?: string; look?: Dress; runs: WordRun[] };
/** Styles of paragraphs that aren't just text. */
const SPECIAL = /title|quote|caption|toc|list/i;

/** How the first line in a new cell looks: like that of the one it looks like, or as text is here.
 * In a new table (`words`) it's no item of the other one's list. */
function lineFor(like: Box | null, looks: Looks, words?: Words): Words {
  const first = like?.querySelector<HTMLElement>(":scope > p");
  if (!first) return words ?? { runs: [] };
  const { id, like: from } = first.dataset;
  const said = saidOf(first);
  const listed = words && looks.of(first).list;
  const own = isFree(first) ? looks.words(first) : [];
  return {
    like: id ?? from,
    look: listed ? { ...said, ...looks.unlisted(first) } : said,
    runs: emptied(besideIn(own, 0)),
  };
}

function enter(box: Box, { like, look, runs }: Words, looks: Looks) {
  const p = document.createElement("p");
  if (like) p.dataset.like = like;
  if (look) p.dataset.look = JSON.stringify(look);
  box.append(p);
  looks.draw(p, runs);
  return p;
}

/** Puts the new cells where they belong, each with a line in it, and the caret into one. */
function settle(
  { table }: Pick<Chosen, "table">,
  lines: Row[],
  cells: [Box, Box | null][],
  looks: Looks,
  widths?: number[],
  words?: Words,
) {
  // All are read before any is drawn: what's in between would have the browser work out the look
  // of the whole document anew each time.
  const made = cells.map(([, like]) => lineFor(like, looks, words));
  layRows(table, lines);
  if (widths) widen(table, widths, true);
  const all = cells.map(([box], at) => enter(box, made[at]!, looks));
  if (all[0]) goTo({ p: all[0], at: 0 });
}

const MAKING = { row: lineLike, cell: another };

function addRow(chosen: Chosen, below: boolean, looks: Looks) {
  const { lines, cells } = withRow(chosen, below, MAKING);
  settle(chosen, lines, cells, looks);
}

/** The table stays as wide as it was. Where its columns are as wide as their words want, that goes
 * on being so. */
function addColumn(chosen: Chosen, right: boolean, looks: Looks) {
  const { at, own, cells } = withColumn(chosen, right, MAKING);
  const widths = widthsOf(chosen.table);
  const next = widths.some(Boolean) ? wider(widths, at, own) : undefined;
  settle(chosen, chosen.lines, cells, looks, next);
}

function dropRows(chosen: Chosen) {
  const left = withoutRows(chosen);
  layRows(chosen.table, left);
  const near = left[Math.min(Math.min(...chosen.rows), left.length - 1)]!;
  land(near.querySelector<HTMLElement>("p"));
}

/** The other columns stay as wide as they are. */
function dropColumns(chosen: Chosen) {
  const { table, lines, columns } = chosen;
  const widths = widthsOf(table);
  withoutColumns(chosen);
  layRows(table, lines);
  if (widths.some(Boolean))
    widen(
      table,
      widths.filter((_, at) => !columns.includes(at)),
      true,
    );
  const own = Math.min(...columns);
  const near = spotsOf(lines).find(({ column, span }) => column + span >= own);
  land(near?.box.querySelector<HTMLElement>("p"));
}

/** Does it, with those that are selected. */
export function change(text: HTMLElement, looks: Looks, what: Cells) {
  const chosen = chosenIn(text);
  if (!chosen) return;
  if (what === "above" || what === "below")
    addRow(chosen, what === "below", looks);
  else if (what === "left" || what === "right")
    addColumn(chosen, what === "right", looks);
  else if (what === "table" || isAll(chosen, what)) dropTable(chosen);
  else if (what === "rows") dropRows(chosen);
  else dropColumns(chosen);
}

const land = (p?: HTMLElement | null) => p && goTo({ p, at: 0 });

/** Takes a table out, and goes to what comes after it. */
function dropTable({ table }: Pick<Chosen, "table">) {
  const text = table.closest<HTMLElement>(".word-page")!;
  const all = blocksIn(text).filter(
    (one) => one === table || !table.contains(one),
  );
  const at = all.indexOf(table);
  const next = all.slice(at + 1).find((one) => one.tagName === "P");
  const before = all
    .slice(0, at)
    .reverse()
    .find((one) => one.tagName === "P");
  const box = table.parentElement!;
  // On a phone it's in a box of its own, to be moved sideways.
  (box.classList.contains("word-scroll") ? box : table).remove();
  land(next ?? before);
}

/** A table to look like in this document: the last one before a place that has lines, or one after
 * it. One without may only be there to put words side by side. */
function modelFor(p: HTMLElement): HTMLElement | undefined {
  const text = p.closest<HTMLElement>(".word-page")!;
  const all = [
    ...text.querySelectorAll<HTMLElement>(
      ".word-table[data-table]:not([data-fixed], [data-frame])",
    ),
  ].filter((table) => {
    const first = table.querySelector<Box>(".word-cell");
    return (
      !isNew(table.dataset.table) &&
      !table.closest(ASIDE) &&
      !table.parentElement!.closest(".word-table") &&
      !!first &&
      (!!first.style.background ||
        SIDES.some((side) => first.style.getPropertyValue(`--line-${side}`)))
    );
  });
  const before = all.filter(
    (table) =>
      table.compareDocumentPosition(p) & Node.DOCUMENT_POSITION_FOLLOWING,
  );
  return before.at(-1) ?? all[0];
}

/** Puts a new table where a paragraph is: after it, or before it if there's nothing in that. There's
 * always a line after a table, as Word needs one. `room` is how wide the text is. */
export function newTable(
  p: HTMLElement,
  [down, across]: [number, number],
  room: number,
  looks: Looks,
) {
  const model = modelFor(p);
  const usual = looks.model.fresh?.table;
  const table = document.createElement("table");
  const { style, dataset } = table;
  table.className = "word-table";
  dataset.table = fresh();
  if (model) dataset.like = model.dataset.table;
  if (model?.dataset.align) dataset.align = model.dataset.align;
  const from = model?.style.getPropertyValue("--from") ?? `${usual?.left}pt`;
  const left = parseFloat(from) || 0;
  if (left) style.setProperty("--from", from);

  const like = model ? linesOf(model).slice(0, 2) : [];
  const cells: [Box, Box | null][] = [];
  const lines = Array.from({ length: down }, (_, row) => {
    const of = like[Math.min(row, like.length - 1)];
    const line = of ? lineLike(of) : document.createElement("tr");
    for (let column = 0; column < across; column++) {
      const own = of?.cells[Math.min(column, of.cells.length - 1)];
      const box = own ? another(own) : plain(usual?.rows[+!!row]?.[+!!column]);
      line.append(box);
      cells.push([box, own ?? null]);
    }
    return line;
  });

  const { section, begin } = p.dataset;
  if (section) dataset.section = section;
  const words = plainly(p, looks);
  if (!lengthIn(p) && !p.querySelector(".word-anchor")) {
    p.before(table);
    // The page or the section begins with it now.
    if (begin) dataset.begin = begin;
    delete p.dataset.begin;
  } else {
    wholeOf(p).at(-1)!.after(table);
    const all = besides(table);
    const next = all[all.indexOf(table) + 1];
    if (next?.tagName !== "P" || next.dataset.section !== section)
      looks.make(table, "after", [], { look: styled(looks.style()?.id) });
  }
  // Where the words are in line with the text around it, it's wider than that by its edges.
  const wide = left < 0 ? room - 2 * left : room - left;
  const widths = Array.from({ length: across }, () => wide / across);
  settle({ table }, lines, cells, looks, widths, words);
}

/** A cell that's like no other. */
function plain(frame: CellFrame = {}): Box {
  const box = document.createElement("td");
  box.className = "word-cell";
  box.dataset.cell = fresh();
  dress(box, frame);
  return box;
}

const styled = (style?: string): Dress => (style ? { style } : {});

/** What's typed in a new table looks like the text it's put into, unless that's a heading, or an
 * item of a list. */
function plainly(p: HTMLElement, looks: Looks): Words {
  const shape = looks.of(p);
  const style = looks.style(shape.style);
  const { list, heading } = shape;
  if (!style || list || heading || !isFree(p) || SPECIAL.test(style.name))
    return { look: styled(looks.style()?.id), runs: [] };
  const run = besideIn(looks.words(p), lengthIn(p));
  const { as, set, size, font, color } = run ?? {};
  return {
    look: styled(style.id),
    runs: as ? emptied({ as, set, size, font, color }) : [],
  };
}

/* How a table looks by its style: that has a look for its first row, or for every second one, and
   which one of them a cell is in changes with the rows that come and go. */

/** The rows and cells that a table was dressed for last, and the documents that it's asked for. */
const ASKED = new WeakMap<HTMLElement, string>();
const ASKING = new WeakSet<Kit>();

const signOf = (table: HTMLElement) => JSON.stringify(rowsOf(table));

/** The first table on some pages whose rows and cells aren't those that it was dressed for, and
 * which one of all of them it is. */
function changed(texts: HTMLElement[], { grids }: Kit) {
  const all = texts.flatMap((text) =>
    [...text.querySelectorAll<HTMLElement>(".word-table")].filter(
      (table) => !table.closest(ASIDE),
    ),
  );
  for (const [at, table] of all.entries()) {
    const { table: id = "", fixed } = table.dataset;
    if (fixed !== undefined) continue;
    const sign = signOf(table);
    if (sign !== (ASKED.get(table) ?? grids.get(id)))
      return { table, sign, at };
  }
}

/** Asks how tables look whose rows or columns have come or gone, one after the other, and tells
 * it: `ask` is for one of all the tables there are, counted from the first. */
export async function dressed(
  { texts, kit }: { texts: HTMLElement[]; kit: Kit },
  ask: (at: number) => Promise<TableLooks>,
  tell: (table: HTMLElement, looks: TableLooks) => void,
) {
  if (ASKING.has(kit)) return;
  ASKING.add(kit);
  try {
    for (let one = changed(texts, kit); one; one = changed(texts, kit)) {
      const { table, sign, at } = one;
      ASKED.set(table, sign);
      const looks = await ask(at);
      // Changed again in the meantime, it's asked for again.
      if (table.isConnected && signOf(table) === sign) tell(table, looks);
    }
  } catch {
    // It looks like what it's beside. Opened again, it's as its style says.
  } finally {
    ASKING.delete(kit);
  }
}

/** Has a table look as it will in the file, with those that are in it. Says whether that was
 * another look than they had. */
export function exactly(
  table: HTMLElement,
  { tables, unders }: TableLooks,
  looks: Looks,
): boolean {
  const all = [table, ...table.querySelectorAll<HTMLElement>(".word-table")]
    .filter((one) => !one.closest(ASIDE))
    .map((one) => ({ one, lines: linesOf(one) }));
  // It's of another table, or of the same one some time ago.
  const fits =
    all.length === tables.length &&
    all.every(({ lines }, at) => {
      const { rows } = tables[at]!;
      return (
        lines.length === rows.length &&
        lines.every((line, row) => line.cells.length === rows[row]!.length)
      );
    });
  if (!fits) return false;
  const names = looks.learn(unders);
  const others = all.flatMap(({ lines }, at) =>
    lines.flatMap((line, row) =>
      [...line.cells].flatMap((box, cell) => {
        const { under, ...frame } = tables[at]!.rows[row]![cell]!;
        const name = under === undefined ? undefined : names[under];
        const own: CellFrame = { ...frame, under: name };
        const probe = box.cloneNode(false) as Box;
        dress(probe, own);
        return probe.isEqualNode(box.cloneNode(false)) ? [] : [{ box, own }];
      }),
    ),
  );
  // Those in a cell may take a share of its width.
  const wider = all.flatMap(({ one }, at) => {
    const { widths } = tables[at]!;
    const now = widthsOf(one);
    const same = widths.every(
      (width, at) => Math.abs(width - (now[at] ?? 0)) < 0.1,
    );
    return same || one.dataset.widths ? [] : [{ one, widths }];
  });
  if (!others.length && !wider.length) return false;
  const turned = others
    .filter(({ box, own }) => box.dataset.under !== textOf(own.under))
    .flatMap(({ box }) =>
      blocksIn(box).filter(
        (one) => one.tagName === "P" && cellAround(one) === box,
      ),
    );
  looks.turn(turned, () => {
    for (const { box, own } of others) dress(box, own);
  });
  for (const { one, widths } of wider) widen(one, widths);
  for (const { one, lines } of all) layRows(one, lines);
  return true;
}

const textOf = (value?: number) =>
  value === undefined ? undefined : String(value);
