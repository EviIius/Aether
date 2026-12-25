import { useLayoutEffect, type RefObject } from "react";
import { readerState } from "@/lib/files";
import { rangeIn } from "./lines";

/* After a save, or once drafted changes are applied, a view is drawn anew from the file. It
   stays where it was, and whoever was typing goes on typing. */

type Caret = { paragraph: number; from: number; to: number };
let caret: { ref: string; at: Caret } | null = null;

/** What stands around a document's words, or floats over them. */
const ASIDE =
  ".word-sheets, .word-layer, .word-measure, .word-thing, .word-anchor";

/** The paragraphs of the words themselves, each in all its pieces: one that goes on in the
 * columns of the next page is in two. */
function paragraphs(page: HTMLElement) {
  const found: HTMLElement[][] = [];
  for (const one of page.querySelectorAll<HTMLElement>("p")) {
    if (one.closest(ASIDE)) continue;
    if (one.dataset.rest && found.length) found.at(-1)!.push(one);
    else found.push([one]);
  }
  return found;
}

/** The paragraph the caret is in, and the characters before both of its ends there. */
function caretIn(page: HTMLElement): Caret | null {
  if (page instanceof HTMLTextAreaElement)
    return document.activeElement === page
      ? { paragraph: 0, from: page.selectionStart, to: page.selectionEnd }
      : null;
  const range = page.contains(document.activeElement) ? rangeIn(page) : null;
  if (!range) return null;
  const all = paragraphs(page);
  const paragraph = all.findIndex((pieces) =>
    pieces.some((one) => one.contains(range.startContainer)),
  );
  if (paragraph < 0) return null;
  let from = 0;
  for (const piece of all[paragraph]!) {
    const before = document.createRange();
    before.selectNodeContents(piece);
    const here = piece.contains(range.startContainer);
    if (here) before.setEnd(range.startContainer, range.startOffset);
    from += before.toString().length;
    if (here) break;
  }
  const inside = all[paragraph]!.some((one) =>
    one.contains(range.endContainer),
  );
  return {
    paragraph,
    from,
    to: inside ? from + range.toString().length : from,
  };
}

function putCaret(page: HTMLElement, at: Caret) {
  if (page instanceof HTMLTextAreaElement) {
    page.focus({ preventScroll: true });
    page.setSelectionRange(at.from, at.to);
    return;
  }
  const pieces = paragraphs(page)[at.paragraph];
  if (!pieces) return;
  pieces[0]!
    .closest<HTMLElement>('[contenteditable="true"]')
    ?.focus({ preventScroll: true });
  const range = document.createRange();
  const place = (offset: number, end: boolean) => {
    let left = offset;
    for (const piece of pieces) {
      const walk = document.createTreeWalker(piece, NodeFilter.SHOW_TEXT);
      for (let node = walk.nextNode(); node; node = walk.nextNode()) {
        const length = node.textContent!.length;
        if (left <= length) {
          if (end) range.setEnd(node, left);
          else range.setStart(node, left);
          return;
        }
        left -= length;
      }
    }
    const last = pieces.at(-1)!;
    if (end) range.setEnd(last, last.childNodes.length);
    else range.setStart(pieces[0]!, 0);
  };
  place(at.from, false);
  place(at.to, true);
  const selection = getSelection();
  selection?.removeAllRanges();
  selection?.addRange(range);
}

/** Keeps how far `frame` is scrolled, and the caret in `page`, for the next view of the same
 * file. Used after the view has drawn it, and once it's as high as it will be. */
export function useKeptPlace(
  frame: RefObject<HTMLElement | null>,
  ref: string,
  page?: RefObject<HTMLElement | null>,
  ready = true,
) {
  useLayoutEffect(() => {
    const element = frame.current;
    if (!element || !ready) return;
    const typed = page?.current;
    if (caret?.ref === ref && typed) putCaret(typed, caret.at);
    caret = null;
    const place = readerState.place;
    if (place?.ref === ref) {
      element.scrollTop = place.top;
      element.scrollLeft = place.left;
    }
    const keep = () => {
      readerState.place = {
        ref,
        top: element.scrollTop,
        left: element.scrollLeft,
      };
    };
    element.addEventListener("scroll", keep, { passive: true });
    return () => {
      element.removeEventListener("scroll", keep);
      const at = typed && caretIn(typed);
      caret = at ? { ref, at } : null;
    };
  }, [frame, ref, page, ready]);
}

/** What's at the top of the view stays there while everything around it moves: gives what puts it
 * back. In the middle of a long paragraph, that's as far into it as before. */
export function holdTop(frame: HTMLElement, page: HTMLElement) {
  if (frame.scrollTop < 8) return null;
  const { top } = frame.getBoundingClientRect();
  for (const p of page.querySelectorAll(".word-page p")) {
    const rect = p.getBoundingClientRect();
    if (rect.bottom <= top + 4) continue;
    const into = Math.max(0, (top - rect.top) / rect.height);
    return () => {
      const now = p.getBoundingClientRect();
      const goal = into ? -into * now.height : rect.top - top;
      frame.scrollTop += now.top - frame.getBoundingClientRect().top - goal;
    };
  }
  return null;
}

/** Keeps the caret in view: what's typed may have gone on on the next page. Or a paragraph that
 * has changed without one. */
export function follow(frame: HTMLElement, where?: Element | null) {
  const rect = where?.isConnected
    ? where.getBoundingClientRect()
    : caretRect(frame);
  if (!rect) return;
  const box = frame.getBoundingClientRect();
  const { top } = rect;
  const bottom = where ? Math.min(rect.bottom, top + 48) : rect.bottom;
  if (bottom > box.bottom - 56) frame.scrollTop += bottom - box.bottom + 96;
  else if (top < box.top + 8) frame.scrollTop += top - box.top - 48;
}

function caretRect(frame: HTMLElement) {
  const range = rangeIn(frame);
  if (!range) return null;
  const { startContainer: at, startOffset: offset } = range;
  // Between two things rather than in words, it's at the one after it.
  const near = at.childNodes[offset] ?? at.lastChild ?? at;
  const element = near instanceof Element ? near : near.parentElement!;
  return range.getClientRects()[0] ?? element.getBoundingClientRect();
}
