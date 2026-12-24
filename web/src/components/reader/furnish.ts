import { besideWords, place } from "./beside";
import type { Leaf } from "./flow";
import type { Pages } from "./pages";
import { PT } from "./tabs";
import { drawn, stroke } from "./word";

/** What a sheet has around the text: its border, its header and footer with the number of the
 * page, and the notes at its foot. */

const px = (value: number) => `${+value.toFixed(2)}px`;

const create = (tag: string, name = "") => {
  const element = document.createElement(tag);
  if (name) element.className = name;
  return element;
};

export function furnish(
  pages: Pages,
  leaf: Leaf,
  { total, inside }: { total: number; inside: number },
): HTMLElement[] {
  const { kit, model, sections } = pages;
  const { page, count } = sections[leaf.section]!;
  const { head, foot } = pages.part(leaf.section, leaf.kind);
  const parts = border(pages, leaf);
  const number = (box: HTMLElement) => {
    for (const field of box.querySelectorAll<HTMLElement>("[data-field]")) {
      const last = field.querySelector("span") ?? field;
      const kind = field.dataset.field;
      if (kind === "page") last.textContent = counted(leaf.number, count?.kind);
      else last.textContent = String(kind === "pages" ? total : inside);
    }
  };
  for (const part of [head, foot]) {
    if (!part.childNodes.length) continue;
    const copy = part.cloneNode(true) as HTMLElement;
    number(copy);
    const originals = part.querySelectorAll(".word-anchor");
    copy.querySelectorAll<HTMLElement>(".word-anchor").forEach((mark, at) => {
      const thing = kit.things.get(originals[at]!);
      if (!thing?.at) return;
      if (thing.at.wrap !== "none") return besideWords(mark, thing, kit);
      const box = create("div", "word-thing");
      box.append(drawn(thing, kit));
      number(box);
      const top =
        part === head
          ? parseFloat(head.style.top) - leaf.top
          : leaf.height - leaf.top - leaf.bottom;
      const { x, y } = place(
        thing,
        {
          page,
          number: leaf.number,
          height: leaf.height,
          top: leaf.top,
          bottom: leaf.bottom,
          shift: 0,
        },
        top,
      );
      box.style.left = px(x);
      box.style.top = px(y + leaf.top);
      box.style.zIndex = String(thing.at.behind ? -1 : 0);
      parts.push(box);
    });
    parts.push(copy);
  }
  const noted = leaf.notes.filter((note) => !model.notes?.[note]?.end);
  if (noted.length) {
    const notes = create("div", "word-notes");
    const left = page.left * PT;
    const right = page.right * PT;
    notes.style.cssText = `left:${px(left)};right:${px(right)};bottom:${px(leaf.bottom)}`;
    notes.append(...noted.map((note) => pages.noteBox(note)));
    parts.push(notes);
  }
  return parts;
}

function border({ sections }: Pages, leaf: Leaf): HTMLElement[] {
  const { page, lines } = sections[leaf.section]!;
  if (!lines) return [];
  const box = create("div", "word-border");
  const sides = ["top", "right", "bottom", "left"] as const;
  const insets = sides.map((side) => {
    const line = lines[side];
    if (!line) return 0;
    box.style.setProperty(`border-${side}`, stroke(line));
    const space = line.space ?? 0;
    const margin = side === "top" ? leaf.top / PT : page[side];
    return lines.page ? space : margin - space - line.w;
  });
  box.style.inset = insets.map((inset) => `${inset.toFixed(2)}pt`).join(" ");
  return [box];
}

/** A page's number as its section writes it. */
export function counted(value: number, kind = "decimal") {
  if (kind === "lowerRoman" || kind === "upperRoman") {
    let left = value;
    let out = "";
    for (const [amount, letters] of ROMAN)
      while (left >= amount) {
        out += letters;
        left -= amount;
      }
    return kind === "upperRoman" ? out : out.toLowerCase();
  }
  if (kind === "lowerLetter" || kind === "upperLetter") {
    const letter = String.fromCharCode(97 + ((value - 1) % 26));
    const all = letter.repeat(Math.floor((value - 1) / 26) + 1);
    return kind === "upperLetter" ? all.toUpperCase() : all;
  }
  if (kind === "numberInDash") return `- ${value} -`;
  return String(value);
}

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
