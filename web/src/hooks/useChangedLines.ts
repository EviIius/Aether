import { useEffect, useRef, type RefObject } from "react";

const BLOCKS = "p, li, td, th, h1, h2, h3, h4";
const spaced = (text: string) => text.replace(/\s+/g, " ").trim();

/** Every line an answer shows, and what tells it from the others: a cell by its row and
 * column, a heading without its number. */
export function linesOf(root: HTMLElement): Map<HTMLElement, string> {
  const found = new Map<HTMLElement, string>();
  for (const element of root.querySelectorAll<HTMLElement>(BLOCKS)) {
    if (element.querySelector("p")) continue;
    const own = spaced(
      [...element.childNodes]
        .filter(
          (node) =>
            !(node instanceof HTMLElement && node.matches("ul, ol, table")),
        )
        .map((node) => node.textContent ?? "")
        .join(""),
    );
    if (!own) continue;
    const row = element.closest("tr");
    const at =
      row && element instanceof HTMLTableCellElement
        ? `${spaced(row.cells[0]?.textContent ?? "")}|${element.cellIndex}|`
        : "";
    found.set(
      element,
      at + (/^H\d$/.test(element.tagName) ? own.replace(/^[\d.]+ /, "") : own),
    );
  }
  return found;
}

/** Lines that changed in a finished answer (changes to notes that he applied or took back)
 * light up once, each when it's first seen: the card he applies them on is further down. */
export function useChangedLines(
  box: RefObject<HTMLElement | null>,
  text: string,
  /** Still being written, or nothing he can change. */
  off: boolean,
) {
  const before = useRef<{ text: string; lines: Set<string> } | null>(null);
  useEffect(() => {
    const root = box.current;
    if (!root) return;
    if (off) {
      before.current = null;
      return;
    }
    const now = linesOf(root);
    const was = before.current;
    before.current = { text, lines: new Set(now.values()) };
    if (!was || was.text === text) return;
    const seen = new IntersectionObserver(
      (entries) => {
        for (const { target, isIntersecting } of entries)
          if (isIntersecting && target instanceof HTMLElement) {
            seen.unobserve(target);
            target.dataset.changed = "seen";
          }
      },
      { rootMargin: "-8% 0px", threshold: 0.5 },
    );
    const done = (event: AnimationEvent) => {
      if (event.animationName === "changed-line" && event.target)
        delete (event.target as HTMLElement).dataset.changed;
    };
    root.addEventListener("animationend", done);
    for (const [element, line] of now)
      if (!was.lines.has(line)) {
        element.dataset.changed = "";
        seen.observe(element);
      }
    return () => {
      seen.disconnect();
      root.removeEventListener("animationend", done);
      for (const element of root.querySelectorAll<HTMLElement>(
        "[data-changed]",
      ))
        delete element.dataset.changed;
    };
  }, [box, text, off]);
}
