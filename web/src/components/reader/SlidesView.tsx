import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import {
  files,
  paragraphsOf,
  readerState,
  type SlideOp,
  type SlidesModel,
  type WordRun,
} from "@/lib/files";
import type { EditorProps } from "./views";
import { drawRuns, normalize } from "./paragraphs";
import { diffParagraphs } from "./changes";
import { fontsOn } from "./fonts";
import { begun } from "./format";
import { useLinks } from "./linked";
import { pasteLink } from "./links";
import { markParagraphs, useLookedAt } from "./marks";
import { useFind, usePageFinder } from "./FindBar";
import { Pill } from "./Pill";
import { follow, useKeptPlace } from "./place";
import { level, paragraphsAt, put, refit } from "./shape";
import { drawSlide, PT, recount } from "./slide";
import { SlideLooks } from "./slide-looks";
import { colorsOf, SlidePanel, SlideTools } from "./SlideTools";
import { useSteps } from "./steps";
import { tidyIn } from "./typed";
import { typist } from "./typist";
import { useTools, type Typing } from "./tools";
import { WordLink } from "./WordLink";
import { near, useSize, Zoom } from "./zoom";

/** The slide to show after the deck reloads (a slide just added or moved). */
let showNext: number | null = null;
/** What can be typed into: a text box, or a cell of a table. */
const WORDS = ":is(.slide-text, .slide-cell)";
const OPEN = `${WORDS}[contenteditable=true]`;

/** Puts right what the browser made of what was typed in a box, and what hangs on its words: the
 * numbers in front of its paragraphs, and whether it says what it's for. */
function settle(
  box: HTMLElement,
  looks: SlideLooks,
  written: Set<HTMLElement>,
) {
  tidyIn(box);
  for (const p of written) if (box.contains(p)) refit(p, box, looks);
  recount(box);
  if (box.dataset.prompt)
    box.toggleAttribute("data-empty", !box.textContent?.trim());
  // An empty paragraph shows no sign in front of it.
  for (const p of box.querySelectorAll("p"))
    p.toggleAttribute("data-blank", !p.textContent);
}

/** Goes to the next cell of a table, or the one before, or from box to box on a slide. Says
 * whether there's one. */
function toBox(box: HTMLElement, step: 1 | -1) {
  const all = [
    ...box
      .closest(box.matches(".slide-cell") ? "table" : ".slide-surface")!
      .querySelectorAll<HTMLElement>(OPEN),
  ];
  const next = all[all.indexOf(box) + step];
  if (!next) return false;
  next.focus();
  const range = document.createRange();
  range.selectNodeContents(next);
  if (!range.toString()) range.collapse(true);
  const selection = getSelection()!;
  selection.removeAllRanges();
  selection.addRange(range);
  next.scrollIntoView({ block: "nearest" });
  return true;
}

/** A PowerPoint deck, slide under slide, each drawn as PowerPoint lays it out and scaled to the
 * space. Click into a text box or a table and type; what the words look like, lists and links are
 * in the tools over it (SlideTools.tsx) and on the keyboard. Speaker notes show under each
 * slide. */
export default function SlidesView({
  model,
  ref_,
  onDirty,
  register,
  change,
  marks,
}: EditorProps<SlidesModel>) {
  const frame = useRef<HTMLDivElement>(null);
  const deck = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [current, setCurrent] = useState(() =>
    Math.min(showNext ?? 0, model.slides.length - 1),
  );
  const [busy, setBusy] = useState(false);
  const count = model.slides.length;
  const still = useReducedMotion();
  const slidePx = model.size.width * PT;
  const fit = width ? Math.max(0.1, (width - 24) / slidePx) : 0.5;
  // Drawn anew after a save, it's looked at as before.
  const [zoom, setZoom] = useState(() =>
    readerState.look?.ref === ref_ ? readerState.look.zoom : undefined,
  );
  useEffect(() => {
    readerState.look = { ref: ref_, zoom };
  }, [ref_, zoom]);
  const scale = zoom ?? fit;

  const { original, locked, runs } = useMemo(() => {
    const original = new Map<string, WordRun[]>();
    const runs = new Map<string, WordRun[]>();
    const locked = new Set<string>();
    for (const paragraph of model.slides.flatMap(paragraphsOf)) {
      const { id, end } = paragraph;
      runs.set(id, paragraph.runs);
      // A line without words may say how those will look that come.
      const bare = end && !paragraph.runs.some((run) => run.text);
      original.set(
        id,
        bare
          ? [{ text: "", as: `${id}:0` }]
          : normalize(paragraph.runs, {}, id),
      );
      if (paragraph.locked) locked.add(id);
    }
    return { original, locked, runs };
  }, [model]);

  useLayoutEffect(() => {
    const element = frame.current;
    if (!element) return;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    setWidth(element.clientWidth);
    return () => observer.disconnect();
  }, []);

  /** What can be typed into, and how that looks. */
  const typing = useRef<Typing<SlideLooks> | null>(null);
  const steps = useSteps(
    deck,
    () => typing.current?.texts ?? [],
    (where) => {
      where?.scrollIntoView({ block: "nearest" });
      finding.again();
      onDirty(true);
      tools.look();
    },
  );
  const { forget, rest, whole } = steps;

  const composing = useRef(false);
  const written = useRef(new Set<HTMLElement>());
  const typed = () => {
    onDirty(true);
    links.close();
    const { texts = [], looks } = typing.current ?? {};
    // What's written letter by letter, as Japanese is, is the browser's until it's done.
    for (const box of texts)
      for (const p of paragraphsAt(box)) written.current.add(p);
    if (composing.current || !looks) return;
    const boxes = new Set(
      [...written.current].map((p) => p.closest<HTMLElement>(WORDS)),
    );
    for (const box of texts) {
      const bare =
        !box.querySelector("p") ||
        box.contains(getSelection()?.anchorNode ?? null);
      if (boxes.has(box) || bare) settle(box, looks, written.current);
    }
    written.current.clear();
    rest();
    finding.again();
    if (frame.current) follow(frame.current);
    tools.look();
  };
  const now = useRef(typed);
  useLayoutEffect(() => {
    now.current = typed;
  });
  const phone = useMediaQuery("(max-width: 639px)");
  const tools = useTools({
    ...{ pages: typing, frame, whole, typed, follow, phone },
    editable: !marks,
  });
  const links = useLinks({
    ...{ pages: typing, root: ".slides-deck" },
    ...{ acts: tools.acts, back: tools.back },
    placeOf: (a) => slideOf(a),
    toPlace: (figure) => toSlide(Number(figure.dataset.index)),
  });

  useEffect(() => {
    const element = deck.current;
    if (!element) return;
    const sees = typist({
      ...{ whole, typed: () => now.current() },
      signs: { insertText: begun },
    });
    const before = (event: InputEvent) => {
      const box = (event.target as Element).closest<HTMLElement>(WORDS);
      const { looks } = typing.current ?? {};
      if (box && looks) sees(event, box, looks);
    };
    element.addEventListener("beforeinput", before);
    return () => element.removeEventListener("beforeinput", before);
  }, [whole]);

  const drafted = marks?.preview;
  useLayoutEffect(() => {
    const element = deck.current;
    if (!element) return;
    const picture = (part: string) => files.picture(ref_, part);
    typing.current = {
      looks: new SlideLooks(model, picture),
      get texts() {
        return [...element.querySelectorAll<HTMLElement>(OPEN)];
      },
    };
    element.replaceChildren(
      ...model.slides.map((slide) => {
        const figure = document.createElement("figure");
        figure.className = "slide";
        figure.dataset.index = String(slide.index);
        const caption = document.createElement("figcaption");
        caption.className = "slide-caption";
        const number = document.createElement("b");
        number.textContent = `${slide.index + 1}${slide.hidden ? " · Hidden" : ""}`;
        caption.append(number, slide.notes);
        figure.append(drawSlide(slide, model.size, picture, !drafted), caption);
        return figure;
      }),
    );
    if (drafted)
      markParagraphs(
        element,
        drafted,
        (id) => runs.get(id) ?? [],
        (some) => drawRuns(some, picture),
      );
    forget();
    document.execCommand("defaultParagraphSeparator", false, "p");
    if (showNext !== null) {
      const target = element.querySelector(`[data-index="${showNext}"]`);
      showNext = null;
      // The scroll this causes isn't the person choosing another slide.
      settling.current = performance.now() + 400;
      target?.scrollIntoView({ block: "center" });
    }
  }, [model, ref_, drafted, runs, forget]);
  const size = useSize(
    frame,
    scale,
    (value) => setZoom(near(value, fit) ? undefined : value),
    deck,
    // Smaller than a phone's screen is no use there.
    { least: Math.min(0.25, fit), rest: width < 720 ? fit : 0 },
  );
  useKeptPlace(frame, ref_, deck, width > 0);
  useLookedAt(deck, marks, width);
  const finding = useFind(
    usePageFinder(frame, deck, { hidden: ".slide-caption > b" }),
  );

  // The slide being worked on: the one clicked or typed in, else the one most in view.
  const settling = useRef(0);
  const seen = () => {
    const box = frame.current;
    const element = deck.current;
    if (!box || !element || performance.now() < settling.current) return;
    const view = box.getBoundingClientRect();
    let best = current;
    let most = 0;
    element.querySelectorAll<HTMLElement>(".slide").forEach((figure) => {
      const rect = figure.getBoundingClientRect();
      const seen =
        Math.max(
          0,
          Math.min(rect.bottom, view.bottom) - Math.max(rect.top, view.top),
        ) / Math.max(1, rect.height);
      if (seen > most + 0.01) {
        most = seen;
        best = Number(figure.dataset.index);
      }
    });
    setCurrent(best);
  };

  const toSlide = (index: number) => {
    const element = frame.current;
    const figure = deck.current?.querySelector(`[data-index="${index}"]`);
    if (!element || !figure) return;
    const down =
      figure.getBoundingClientRect().top -
      element.getBoundingClientRect().top -
      16;
    settling.current = performance.now() + 100;
    setCurrent(index);
    element.scrollBy({
      top: down,
      behavior:
        !still && Math.abs(down) < 3 * element.clientHeight ? "smooth" : "auto",
    });
  };

  /** The slide that a link goes to which stays in the deck. */
  const slideOf = (a: HTMLElement) => {
    const said = /^#(slide-(\d+)|next|previous|first|last)$/.exec(
      a.getAttribute("href") ?? "",
    );
    if (!said) return null;
    const here = Number(a.closest<HTMLElement>(".slide")?.dataset.index);
    const goes = { next: here + 1, previous: here - 1, first: 0 };
    const at = said[2]
      ? Number(said[2]) - 1
      : (goes[said[1] as keyof typeof goes] ?? count - 1);
    const figure = `.slide[data-index="${at}"]`;
    return deck.current?.querySelector<HTMLElement>(figure);
  };

  const restructure = async (op: SlideOp, next: number) => {
    setBusy(true);
    showNext = next;
    const done = await change({ ops: [op] });
    if (!done) showNext = null;
    setBusy(false);
  };

  useEffect(() => {
    register({
      save: async ({ version, base, over }) => {
        const element = deck.current;
        if (!element) return null;
        const blocks = Array.from(
          element.querySelectorAll<HTMLElement>(
            `.slide-shape:not([data-fixed]) ${WORDS} p`,
          ),
        ).map((paragraph) => ({
          element: paragraph,
          container: paragraph.closest<HTMLElement>(WORDS) ?? element,
        }));
        const ops = diffParagraphs(blocks, original, locked);
        if (!ops.length && version === model.version) return null;
        return files.edit(ref_, version, { ops, base, over });
      },
    });
    return () => register(null);
  }, [register, original, locked, ref_, model.version]);

  const slide = {
    ...{ slide: current, count, busy },
    onSlide: (op: SlideOp, next: number) => void restructure(op, next),
  };
  const fonts = useMemo(() => fontsOn(model), [model]);
  const colors = colorsOf(model.slides[current]?.palette);

  return (
    <div
      className="slides"
      data-slot="slides-view"
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !tools.panel) return;
        event.preventDefault();
        tools.toggle();
      }}
    >
      {finding.bar}
      {!marks && !finding.bar && (
        <SlideTools
          {...{ now: tools.now, fonts, colors, acts: tools.acts, phone }}
          at={slide}
          panel={tools.panel}
          onPanel={tools.toggle}
          can={steps.can}
          turn={steps.turn}
          onLink={links.write}
        />
      )}
      <div
        ref={frame}
        className="slides-frame"
        onScroll={seen}
        tabIndex={marks ? 0 : undefined}
      >
        <div
          ref={deck}
          className="slides-deck"
          style={{ zoom: scale, width: slidePx }}
          onFocus={(event) => {
            const figure = (event.target as HTMLElement).closest<HTMLElement>(
              ".slide",
            );
            if (figure) setCurrent(Number(figure.dataset.index));
          }}
          onInput={typed}
          onCompositionStart={() => (composing.current = true)}
          onCompositionEnd={() => {
            composing.current = false;
            typed();
          }}
          onClick={(event) => void links.press(event)}
          onPaste={(event) => {
            const box = (event.target as Element).closest<HTMLElement>(WORDS);
            const { looks } = typing.current ?? {};
            if (!box || !looks) return;
            event.preventDefault();
            const words = event.clipboardData.getData("text/plain");
            if (!words) return;
            whole(
              "insertFromPaste",
              () => pasteLink(box, looks, words) || put(box, looks, words),
            );
            typed();
          }}
          onKeyDown={(event) => {
            const box = (event.target as Element).closest<HTMLElement>(OPEN);
            const { looks } = typing.current ?? {};
            const key = event.key.toLowerCase();
            const held = event.metaKey || event.ctrlKey;
            if (!box || !looks) return;
            if (key === "tab" && !event.altKey && !held) {
              const step = event.shiftKey ? -1 : 1;
              let leveled = false;
              if (!box.matches(".slide-cell"))
                whole("formatIndent", () => {
                  leveled = level(box, looks, step);
                });
              // From cell to cell in a table. Elsewhere Shift and Tab leave the box.
              const moved =
                leveled || (box.matches(".slide-cell") && toBox(box, step));
              if (!moved && (event.shiftKey || box.matches(".slide-cell")))
                return;
              event.preventDefault();
              event.stopPropagation();
              if (leveled) return typed();
              if (moved) return;
              return whole("insertText", () =>
                document.execCommand("insertText", false, "\t"),
              );
            }
            // As in PowerPoint, to the next box.
            if (key === "enter" && held && !event.altKey) {
              event.preventDefault();
              return void toBox(box, event.shiftKey ? -1 : 1);
            }
            if (key === "enter" && event.altKey && !held && links.follow())
              return event.preventDefault();
            const asked =
              key === "k" && held ? links.write : tools.keyed(event);
            if (!asked) return;
            event.preventDefault();
            asked();
          }}
        />
      </div>
      <Pill
        page={current + 1}
        pages={count}
        noun="Slide"
        onFind={finding.open}
        goals={
          count > 1
            ? {
                outline: () => ({
                  headings: model.slides.map((slide) => ({
                    id: String(slide.index),
                    level: 1,
                    words: titleOf(slide),
                    page: slide.index + 1,
                  })),
                  here: String(current),
                  picture: (id) =>
                    deck.current?.querySelector(
                      `[data-index="${id}"] > .slide-surface`,
                    ) ?? null,
                  shape: model.size.width / model.size.height,
                }),
                toHeading: (id) => toSlide(Number(id)),
              }
            : undefined
        }
      >
        <Zoom
          zoom={scale}
          size={size}
          usual={fit}
          back={zoom === undefined ? "Show at full size" : "Fit the width"}
          onBack={() => size.to(zoom === undefined ? 1 : fit)}
        />
      </Pill>
      {tools.panel && (
        <SlidePanel
          {...{ now: tools.now, fonts, colors, acts: tools.acts }}
          which={tools.panel}
          at={slide}
          onLink={links.write}
          onClose={() => tools.toggle()}
        />
      )}
      <WordLink {...links.shown} phone={phone} />
    </div>
  );
}

/** What a slide is called in the list: its title, or else its first words. */
function titleOf(slide: SlidesModel["slides"][number]) {
  const said = (shape: (typeof slide.shapes)[number]) =>
    (shape.paragraphs ?? [])
      .map((one) => one.runs.map((run) => run.text ?? "").join(""))
      .join(" ")
      .replace(/\s+/g, " ")
      .trim();
  const own = slide.shapes.filter((shape) => !shape.fixed);
  const title = own.find((one) => /title/i.test(one.placeholder ?? ""));
  const words =
    (title && said(title)) || own.map(said).find(Boolean) || "No words";
  return words.length > 120 ? `${words.slice(0, 117)}…` : words;
}
