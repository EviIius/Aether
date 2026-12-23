import { useEffect, useRef, type RefObject } from "react";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import type { FilePiece, FilePreview } from "@/lib/file-drafts";
import type { WordRun } from "@/lib/files";
import { drawRuns } from "./paragraphs";

/** A file as its drafted changes would leave it: what the views mark, and where to look. */
export type Marks = {
  preview: FilePreview;
  /** The change being looked at. */
  at?: number;
};

/** A paragraph's runs from one place in its text to another. Pictures have no text: they stay
 * with what follows them. */
function cut(runs: WordRun[], from: number, to: number): WordRun[] {
  const out: WordRun[] = [];
  let at = 0;
  for (const run of runs) {
    if (run.image !== undefined) {
      if (at >= from && at < to) out.push(run);
      continue;
    }
    const text = run.text ?? "";
    const low = Math.max(from, at);
    const high = Math.min(to, at + text.length);
    if (low < high) out.push({ ...run, text: text.slice(low - at, high - at) });
    at += text.length;
  }
  return out;
}

/** A changed paragraph: its words as they'll look, the new ones marked, and what goes struck
 * through where it was. */
export function drawMarked(
  runs: WordRun[],
  pieces: FilePiece[],
  picture: (part: string) => string,
): DocumentFragment {
  const out = document.createDocumentFragment();
  let at = 0;
  pieces.forEach((piece, index) => {
    if (piece.kind === "out") {
      const gone = document.createElement("del");
      gone.textContent = piece.text;
      out.append(gone);
      return;
    }
    const last = !pieces.slice(index + 1).some((next) => next.kind !== "out");
    const end = last ? Infinity : at + piece.text.length;
    const words = drawRuns(cut(runs, at, end), picture);
    at += piece.text.length;
    if (piece.kind === "same") return out.append(words);
    const fresh = document.createElement("ins");
    fresh.append(words);
    out.append(fresh);
  });
  return out;
}

/** Marks on the paragraphs a view has drawn (each with its `data-id`), and the ones that go
 * put back struck through, where they stood. */
export function markParagraphs(
  page: HTMLElement,
  { marks = [], gone = [] }: FilePreview,
  runs: (id: string) => WordRun[],
  picture: (part: string) => string,
) {
  const find = (id: string) =>
    page.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"]`);
  for (const mark of marks) {
    const paragraph = find(mark.id);
    if (!paragraph) continue;
    paragraph.dataset.mark = mark.new ? "new" : "changed";
    paragraph.dataset.change = mark.changes.join(" ");
    if (mark.pieces.length)
      paragraph.replaceChildren(
        drawMarked(runs(mark.id), mark.pieces, picture),
      );
  }
  const last = new Map<string, HTMLElement>();
  for (const one of gone) {
    const beside = find((one.after ?? one.before)!);
    if (!beside) continue;
    const ghost = document.createElement("p");
    ghost.dataset.mark = "gone";
    ghost.dataset.change = String(one.change);
    // It stands as its neighbour does, without its sign.
    ghost.style.cssText = beside.style.cssText;
    const words = document.createElement("del");
    words.textContent = one.text;
    ghost.append(words);
    if (one.after) {
      (last.get(one.after) ?? beside).after(ghost);
      last.set(one.after, ghost);
    } else beside.before(ghost);
  }
}

/** The change being looked at comes into view and lights up: at once when the file opens,
 * gliding from one to the next after that. A view that's sized by its width says how wide it
 * is (0 until that's known), and the change stays in view as that changes. */
export function useLookedAt(
  page: RefObject<HTMLElement | null>,
  marks: Marks | undefined,
  width = 1,
) {
  const still = useReducedMotion();
  const last = useRef<{ preview: FilePreview; at: number } | null>(null);
  const left = useRef(false); // Scrolled on by hand since.
  const at = marks?.at;
  const drawn = marks?.preview;
  const sized = width > 0;
  useEffect(() => {
    const element = page.current;
    if (!element || !sized) return;
    const leave = () => (left.current = true);
    element.addEventListener("wheel", leave, { passive: true });
    element.addEventListener("touchmove", leave, { passive: true });
    return () => {
      element.removeEventListener("wheel", leave);
      element.removeEventListener("touchmove", leave);
    };
  }, [page, sized]);
  useEffect(() => {
    const element = page.current;
    if (!element || !drawn || at === undefined || !width) return;
    const before = last.current;
    const resized = before?.preview === drawn && before.at === at;
    if (resized && left.current) return;
    for (const lit of element.querySelectorAll("[data-looked]"))
      lit.removeAttribute("data-looked");
    // Its own words, or where it would be when it's left out.
    const place = drawn.places?.[at];
    const found =
      element.querySelector<HTMLElement>(`[data-change~="${at}"]`) ??
      (place &&
        element.querySelector<HTMLElement>(`[data-id="${CSS.escape(place)}"]`));
    if (!found) return;
    found.dataset.looked = "yes";
    found.scrollIntoView({
      block: "center",
      behavior: before && !resized && !still ? "smooth" : "auto",
    });
    last.current = { preview: drawn, at };
    left.current = false;
  }, [page, drawn, at, still, width]);
}
