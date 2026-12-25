import { rectsOf } from "./lines";

/** Rows that go on on the next page: in each of their cells the lines go around the end of the
 * page, as the text does outside the table. */

/** From where to where there's no page, from the top of the rows it's asked of. */
export type Gap = [number, number];

/** Rows up to so high aren't parted: four or five lines. */
export const SHORT = 90;
/** The least of a row that a page ends with. */
export const LEAST = 40;

const px = (value: number) => `${+value.toFixed(2)}px`;

const create = (name = "") => {
  const element = document.createElement("div");
  if (name) element.className = name;
  return element;
};

/** Parts some rows of a table at the gaps, or puts them together again when there's none. */
export function carve(rows: HTMLElement, gaps: Gap[], scale: number) {
  for (const cut of rows.querySelectorAll(".word-cut")) cut.remove();
  rows.toggleAttribute("data-parted", !!gaps.length);
  if (!gaps.length) return;
  // A row begins where the one before it ends, with what has been cut in there.
  for (const row of rows.querySelectorAll<HTMLElement>(":scope > tr"))
    for (const cell of row.querySelectorAll<HTMLElement>(":scope > .word-cell"))
      carveCell(cell, rows, gaps, scale);
}

function carveCell(
  cell: HTMLElement,
  rows: HTMLElement,
  gaps: Gap[],
  scale: number,
) {
  // Asked each time: Chrome scrolls along when something over what's seen gets higher.
  const y = (top: number) => (top - rows.getBoundingClientRect().top) / scale;
  const css = getComputedStyle(cell);
  const start =
    y(cell.getBoundingClientRect().top) + (parseFloat(css.paddingTop) || 0);
  const ahead = gaps.filter(([, end]) => end > start + 1);
  if (!ahead.length) return;
  const cut = create("word-cut");
  cut.contentEditable = "false";
  cut.style.setProperty("--before", css.paddingLeft);
  cut.style.setProperty("--behind", css.paddingRight);
  cell.prepend(cut);
  let last = start;
  const keepOff = ([top, end]: Gap) => {
    const skip = create();
    skip.style.height = px(Math.max(0, top - last));
    const gap = create();
    gap.style.height = px(end - Math.max(top, last));
    cut.append(skip, gap);
    last = end;
  };
  const inside = [
    ...cell.querySelectorAll<HTMLElement>(":scope > .word-table > .word-rows"),
  ];
  if (!inside.length) return ahead.forEach(keepOff);
  // Rows of a table in it that stand across the end of a page are parted themselves.
  const parted = new Map<HTMLElement, Gap[]>();
  for (const [top, end] of ahead) {
    let foot = top;
    const across = inside.find((one) => {
      const rect = one.getBoundingClientRect();
      const [high, low] = [y(rect.top), y(rect.bottom)];
      // Those that only just reach the end of the page stay on it. The gap has to begin under
      // them, or they'd go under it as a whole.
      if (low > top && low <= top + 1) foot = Math.max(foot, low);
      return (
        high < top - LEAST &&
        low > top + 1 &&
        low - high > SHORT &&
        one.dataset.whole === undefined
      );
    });
    if (!across) {
      keepOff([foot, end]);
      continue;
    }
    const high = y(across.getBoundingClientRect().top);
    const all = [
      ...(parted.get(across) ?? []),
      [top - high, end - high] as Gap,
    ];
    parted.set(across, all);
    carve(across, all, scale);
  }
}

/** Whether rows are still parted where they should be: with more words over them, those of a table
 * in a cell are further down, and so are those that go on from others. */
export function stands(rows: HTMLElement, gaps: Gap[], scale: number) {
  if (rows.children.length < 2 && !rows.querySelector(".word-table"))
    return true;
  const from = rows.getBoundingClientRect().top;
  const y = (top: number) => (top - from) / scale;
  const cells = rows.querySelectorAll<HTMLElement>(":scope > tr > .word-cell");
  return [...cells].every((cell) => {
    if (!cell.firstElementChild?.classList.contains("word-cut")) {
      const { top } = cell.getBoundingClientRect();
      return !gaps.some(([, end]) => end > y(top) + 20);
    }
    const parts = cell.querySelectorAll(".word-cut > :nth-child(even)");
    return [...parts].every((part) => {
      const at = y(part.getBoundingClientRect().bottom);
      return gaps.some(([, end]) => Math.abs(end - at) < 1);
    });
  });
}

/** How far down the words of some rows go. The rows go on to the end of the last gap, even when
 * most of what was in them has been taken out. */
export function wordsTo(rows: HTMLElement, scale: number) {
  const { top } = rows.getBoundingClientRect();
  const ends = [...rows.querySelectorAll("p")].map(
    (p) => p.getBoundingClientRect().bottom,
  );
  return (Math.max(top, ...ends) - top) / scale;
}

/** Has a gap begin with the line that's across its top. Safari only asks whether the letters of a
 * paragraph would fit over it, and some of its lines are higher than that. */
export function clear(rows: HTMLElement, scale: number) {
  const cuts = [...rows.querySelectorAll<HTMLElement>(".word-cut")];
  // Where one gap begins says which lines are at the next.
  for (let at = 1; cuts.some((cut) => cut.children[at]); at += 2) {
    const off = cuts.map((cut) => {
      const top = cut.children[at]?.getBoundingClientRect().top;
      return top === undefined ? 0 : across(cut.parentElement!, top) / scale;
    });
    cuts.forEach((cut, one) => {
      if (!off[one]) return;
      const [skip, gap] = [cut.children[at - 1]!, cut.children[at]!];
      longer(skip as HTMLElement, -off[one]);
      longer(gap as HTMLElement, off[one]);
    });
  }
}

const longer = ({ style }: HTMLElement, by: number) =>
  (style.height = px(Math.max(0, parseFloat(style.height) + by)));

/** How much of a line in a cell is over a height that it reaches beyond. */
function across(cell: HTMLElement, height: number) {
  let most = 0;
  for (const p of cell.querySelectorAll<HTMLElement>(":scope > p")) {
    const { top, bottom } = p.getBoundingClientRect();
    if (top > height - 1 || bottom < height + 2) continue;
    for (const line of rectsOf(p))
      if (line.top < height - 1 && line.bottom > height + 2)
        most = Math.max(most, height - line.top);
  }
  return most;
}
