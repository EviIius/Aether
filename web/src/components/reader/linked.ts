import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type MouseEvent,
  type RefObject,
} from "react";
import { flushSync } from "react-dom";
import type { WordModel } from "@/lib/files";
import { rangeIn } from "./lines";
import { linkAt } from "./links";
import { isLocked, KEPT } from "./paragraphs";
import type { Pages } from "./pages";
import { paragraphAt } from "./shape";
import type { Acts } from "./WordTools";
import type { OpenLink } from "./WordLink";

/** What's lit while a link is made of it: the browser shows no selection once a field has the
 * focus. */
const LIT = "linking";

/** The link of a document that's open: one that was pressed, or one that's being written. */
export function useLinks({
  pages,
  places = {},
  acts,
  back,
  toPlace,
}: {
  pages: RefObject<Pages | null>;
  places: WordModel["places"];
  acts: Acts;
  /** The text the caret is in, or was in last, with it there again. */
  back: () => HTMLElement | null;
  toPlace: (paragraph: HTMLElement) => void;
}) {
  const [link, setLink] = useState<OpenLink | null>(null);
  const count = useRef(0);
  const open = (one: Omit<OpenLink, "id">) =>
    setLink({ id: ++count.current, ...one });
  const close = useCallback(() => {
    CSS.highlights?.delete(LIT);
    setLink(null);
  }, []);

  /** The paragraph that a link goes to in the document. */
  const placeOf = ({ dataset: { anchor = "" } }: HTMLElement) => {
    const id = places[anchor];
    const at = `.word-page p[data-id="${CSS.escape(id ?? "")}"]`;
    return id ? pages.current?.paper.querySelector<HTMLElement>(at) : null;
  };
  const saidAt = (a: HTMLElement) =>
    placeOf(a)?.textContent?.trim().slice(0, 80);
  const visit = (a: HTMLElement) => {
    const place = placeOf(a);
    const address = a.getAttribute("href") ?? "";
    if (place) toPlace(place);
    else if (/^(https?:|mailto:|tel:)/i.test(address))
      window.open(address, "_blank", "noopener,noreferrer");
  };

  /** A place on the page was pressed. Says whether that was a link: with the key that opens links
   * elsewhere, or where nothing can be typed, it's gone to at once. */
  const press = (event: MouseEvent) => {
    const a = (event.target as Element).closest<HTMLElement>(".word-paper a");
    if (!a) return false;
    event.preventDefault();
    if (!a.isContentEditable || event.metaKey || event.ctrlKey) {
      visit(a);
      return true;
    }
    // Where words were selected, the caret is only there after this.
    const chosen = () => getSelection()?.isCollapsed === false;
    if (!chosen()) show(a);
    else requestAnimationFrame(() => chosen() || !a.isConnected || show(a));
    return true;
  };
  const show = (a: HTMLElement) => {
    const address = a.getAttribute("href") ?? "";
    open({
      mode: "card",
      near: a,
      address: address.startsWith("#") ? "" : address,
      place: saidAt(a),
    });
  };
  /** The link that the caret is in. */
  const at = () => {
    const node = getSelection()?.anchorNode;
    const near = node instanceof Element ? node : node?.parentElement;
    return near?.closest<HTMLElement>(".word-paper a") ?? null;
  };

  /** Has a link be written: the one the caret is in, or a new one. */
  const write = () => {
    const [text, made] = [back(), pages.current];
    const range = text && rangeIn(text);
    const p = text && paragraphAt(text);
    if (!range || !made || !p || isLocked(p)) return;
    const here = linkAt(text, made.looks);
    const own = here && at();
    const all = range.cloneRange();
    const beside = {
      getBoundingClientRect: () =>
        all.getClientRects()[0] ?? p.getBoundingClientRect(),
    };
    if (!all.collapsed && CSS.highlights)
      CSS.highlights.set(LIT, new Highlight(all));
    // What's kept among them can't be written, and without an address there's nothing to write.
    const words = here ? here.words : all.collapsed ? "" : undefined;
    const fixed = words?.includes(KEPT) || here?.anchor;
    open({
      ...{ mode: "form", near: own ?? beside, made: !!here },
      ...{ address: here?.address ?? "", place: own ? saidAt(own) : undefined },
      words: fixed ? undefined : words,
    });
  };

  // It goes when the caret does.
  const near = link?.mode === "card" ? (link.near as HTMLElement) : null;
  useEffect(() => {
    if (!near) return;
    const moved = () => {
      const at = getSelection()?.anchorNode;
      if (!near.isConnected || (at && !near.contains(at))) close();
    };
    document.addEventListener("selectionchange", moved);
    return () => document.removeEventListener("selectionchange", moved);
  }, [near, close]);

  /** Goes on in the text. At once: until it's closed, a sheet holds on to the focus. */
  const then = (act: () => void) => {
    flushSync(close);
    act();
  };
  return {
    close,
    press,
    write,
    /** Goes to where the link leads that the caret is in. Says whether there's one. */
    follow: () => {
      const a = at();
      if (a) visit(a);
      return !!a;
    },
    /** For the card and the form. */
    shown: {
      link,
      onClose: () => then(() => link?.mode === "form" && back()),
      onGo: () => then(() => near && visit(near)),
      onChange: write,
      onRemove: () => then(acts.unlink),
      onWrite: (address: string, words?: string) =>
        then(() => acts.link(address, words)),
    },
  };
}
