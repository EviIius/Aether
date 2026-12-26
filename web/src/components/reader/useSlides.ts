import { useCallback, useLayoutEffect, useRef, useState } from "react";
import type { RefObject } from "react";
import { toast } from "sonner";
import { ApiError } from "@/lib/api";
import {
  files,
  type Slide,
  type SlideSaid,
  type SlidesModel,
} from "@/lib/files";
import type { Opened } from "./deck";
import {
  drawFigure,
  figuresIn,
  nameOf,
  number,
  toldAgain,
  twinOf,
} from "./figures";
import type { SlideLooks } from "./slide-looks";

/** What's done to whole slides: new ones with one of the deck's layouts, copies, others moved or
 * taken away. All of it is on the page at once, and a step to go back through like what's typed. */

type Asked = {
  deck: RefObject<HTMLElement | null>;
  model: SlidesModel;
  opened: Opened;
  looks: () => SlideLooks | undefined;
  picture: (part: string) => string;
  /** A name that nothing new on the page has yet. */
  fresh: () => string;
  whole: (type: string, work: () => void) => void;
  changed: () => void;
  /** Goes to one. */
  show: (index: number) => void;
  still: boolean;
};

/** A slide as it begins with a layout: how it looks, and the levels its texts have. */
type Begun = { name: string; slide: Slide; levels: SlideSaid[][] };

export type What = "copy" | "up" | "down" | "delete";

export function useSlides(asked: Asked) {
  const { deck, model } = asked;
  const usual = () => model.slides.map((_, at) => String(at));
  const [names, setNames] = useState<string[]>(usual);
  const live = useRef(asked);
  useLayoutEffect(() => {
    live.current = asked;
  });
  /** The slides may be other ones now. */
  const sync = useCallback(() => {
    const now = figuresIn(deck.current).map(nameOf);
    setNames((old) => (old.join() === now.join() ? old : now));
  }, [deck]);

  /** The slide of the opened deck that one comes from. */
  const originOf = useCallback((name: string) => {
    const from = live.current.opened.added.get(name);
    return from ? ("like" in from ? from.like : from.after) : name || undefined;
  }, []);

  /** Those that have been asked for, by their layout and the slide they'd come after. */
  const known = useRef(new Map<string, Promise<Begun>>());
  useLayoutEffect(() => known.current.clear(), [asked.opened]);
  /** How slides begin that have these layouts. */
  const begun = useCallback(
    (layouts: string[], beside: string) => {
      const { opened, fresh } = live.current;
      const after = originOf(beside);
      const missing = layouts.filter(
        (one) => !known.current.has(`${one} ${after}`),
      );
      if (missing.length) {
        const ops = missing.map((layout) => ({
          ...{ op: "new_slide" as const, id: fresh() },
          ...{ layout: layout || undefined, after },
        }));
        const { ref, version: base } = opened;
        const told = files.slides(ref, { base, ops });
        ops.forEach(({ id }, at) => {
          const key = `${missing[at]} ${after}`;
          const one = told.then(({ slides, levels }) => ({
            ...{ name: id, slide: slides[id]!, levels },
          }));
          known.current.set(key, one);
          one.catch(() => known.current.delete(key));
        });
      }
      return layouts.map((one) => known.current.get(`${one} ${after}`)!);
    },
    [originOf],
  );

  /** Puts slides in their places as one step, and has them glide there. */
  const settle = (work: () => HTMLElement | null | undefined) => {
    const element = deck.current!;
    const { whole, changed, show, still } = live.current;
    const from = new Map(
      figuresIn(element).map((one) => [one, one.offsetTop] as const),
    );
    let seen: HTMLElement | null | undefined;
    whole("slide", () => {
      seen = work();
      number(element, model.first);
    });
    changed();
    sync();
    if (seen) show(Number(seen.dataset.index));
    if (!still) glide(element, from);
  };

  const queue = useRef(Promise.resolve());
  /** A new slide after one, with a layout's places, or the usual ones. */
  const add = (after: number, layout?: string) => {
    const work = async () => {
      const beside = figuresIn(deck.current)[after];
      const own = beside ? nameOf(beside) : "";
      const { opened, looks, picture, fresh } = live.current;
      const wanted = layout ?? usualAfter(opened.slides.get(own), model) ?? "";
      let begins: Begun;
      try {
        begins = await begun([wanted], own)[0]!;
      } catch (error) {
        const said = error instanceof ApiError && error.message;
        return void toast.error(said || "That slide couldn’t be added.");
      }
      // The deck may have been drawn anew meanwhile.
      if (live.current.opened !== opened || !deck.current) return;
      const name = fresh();
      const slide = toldAgain(begins.slide, begins.name, name);
      const from = { layout: wanted || undefined, after: originOf(own) };
      opened.learn(name, slide, from);
      looks()?.learn(name, slide, begins.levels);
      const figure = drawFigure(name, slide, model.size, picture, true);
      settle(() => {
        if (beside?.isConnected) beside.after(figure);
        else deck.current!.append(figure);
        return figure;
      });
    };
    queue.current = queue.current.then(work);
    return queue.current;
  };

  const act = (at: number, what: What) => {
    const all = figuresIn(deck.current);
    const figure = all[at];
    if (!figure) return;
    if (what === "delete") {
      if (all.length < 2) return;
      const next = all[at + 1] ?? all[at - 1];
      return settle(() => {
        figure.remove();
        return next;
      });
    }
    if (what !== "copy") {
      const other = all[at + (what === "up" ? -1 : 1)];
      if (other) to(at, all.indexOf(other));
      return;
    }
    const { opened, looks, fresh } = live.current;
    const [own, name] = [nameOf(figure), fresh()];
    const slide = toldAgain(opened.slides.get(own)!, own, name);
    // It's like the slide of the opened deck, or begins with the same layout as this one did.
    opened.learn(name, slide, opened.added.get(own) ?? { like: own });
    looks()?.alike(name, slide, own);
    const copy = twinOf(figure, name, fresh);
    settle(() => {
      figure.after(copy);
      return copy;
    });
  };

  /** Puts a slide where another one is now. */
  const to = (from: number, at: number) => {
    const all = figuresIn(deck.current);
    const [figure, other] = [all[from], all[at]];
    if (!figure || !other || figure === other) return;
    settle(() => {
      if (at > from) other.after(figure);
      else other.before(figure);
      return figure;
    });
  };

  return { names, sync, add, act, to, begun };
}

/** The layout that a new slide has if nobody chooses one: the same as the one before it, but after
 * a title or the beginning of a part, that of a title with its content. */
function usualAfter(slide: Slide | undefined, { layouts = [] }: SlidesModel) {
  const own = layouts.find(({ id }) => id === slide?.layout);
  if (!own) return slide ? undefined : layouts[0]?.id;
  if (!["title", "secHead"].includes(own.type)) return own.id;
  const beside = layouts.filter(({ master }) => master === own.master);
  return (beside.find(({ type }) => type === "obj") ?? own).id;
}

/** Those that stand elsewhere now glide there from where they were, and a new one comes up. */
function glide(deck: HTMLElement, from: Map<HTMLElement, number>) {
  for (const figure of figuresIn(deck)) {
    const was = from.get(figure);
    const by = (was ?? 0) - figure.offsetTop;
    const frames =
      was === undefined
        ? [{ opacity: 0, transform: "scale(0.96)" }, {}]
        : by && [{ transform: `translateY(${by}px)` }, {}];
    if (frames)
      figure.animate(frames, {
        duration: 320,
        easing: "cubic-bezier(0.2, 0.8, 0.2, 1)",
      });
  }
}
