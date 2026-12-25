import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Bold,
  ChevronDown,
  Italic,
  Plus,
  Redo2,
  Trash2,
  Underline,
  Undo2,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import {
  files,
  paragraphsOf,
  readerState,
  type SlideOp,
  type SlidesModel,
  type WordRun,
} from "@/lib/files";
import { ask } from "@/lib/ask";
import type { EditorProps } from "./views";
import { drawRuns, mark, markOf, normalize, plainPaste } from "./paragraphs";
import { diffParagraphs } from "./changes";
import { markParagraphs, useLookedAt } from "./marks";
import { useFind, usePageFinder } from "./FindBar";
import { Pill } from "./Pill";
import { useKeptPlace } from "./place";
import { drawSlide, firsts, PT, recount } from "./slide";
import { useSteps } from "./steps";
import { kept, sheltered } from "./typed";
import { near, useSize, Zoom } from "./zoom";

/** The slide to show after the deck reloads (a slide just added or moved). */
let showNext: number | null = null;
/** What can be typed into: a text box, or a cell of a table. */
const WORDS = ":is(.slide-text, .slide-cell)";

/** A PowerPoint deck, slide under slide, each drawn as PowerPoint lays it out and scaled to
 * the space. Click into a text box or a table and type; bold, italic and underline from the
 * bar or the keyboard. Speaker notes show under each slide. */
export default function SlidesView({
  model,
  ref_,
  onDirty,
  register,
  change,
  info,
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
      runs.set(paragraph.id, paragraph.runs);
      original.set(paragraph.id, normalize(paragraph.runs));
      if (paragraph.locked) locked.add(paragraph.id);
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

  const steps = useSteps(
    deck,
    () => [
      ...deck.current!.querySelectorAll<HTMLElement>("[contenteditable=true]"),
    ],
    (where) => {
      where?.scrollIntoView({ block: "nearest" });
      finding.again();
      onDirty(true);
    },
  );
  const { forget, rest, whole } = steps;

  // A box keeps its paragraph when the last word goes, as a cell on a page does.
  useEffect(() => {
    const element = deck.current;
    if (!element) return;
    const before = (event: InputEvent) => {
      const box = (event.target as Element).closest<HTMLElement>(WORDS);
      if (!box || event.isComposing) return;
      whole(event.inputType, () => {
        if (kept(event, box)) event.preventDefault();
      });
    };
    element.addEventListener("beforeinput", before);
    return () => element.removeEventListener("beforeinput", before);
  }, [whole]);

  const drafted = marks?.preview;
  useLayoutEffect(() => {
    const element = deck.current;
    if (!element) return;
    const picture = (part: string) => files.picture(ref_, part);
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
  const follow = () => {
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

  return (
    <div className="slides" data-slot="slides-view">
      {finding.bar}
      {!marks && !finding.bar && (
        <div
          className="reader-tools"
          role="toolbar"
          aria-label="Formatting"
          // Whatever is pressed here, what's selected in the text stays.
          onMouseDown={(event) => event.preventDefault()}
        >
          {(
            [
              ["Bold", "bold", Bold],
              ["Italic", "italic", Italic],
              ["Underline", "underline", Underline],
            ] as const
          ).map(([label, command, Icon]) => (
            <IconButton
              key={command}
              label={label}
              onClick={() => {
                whole(command, () => mark(command));
                onDirty(true);
              }}
            >
              <Icon />
            </IconButton>
          ))}
          {info.editable && (
            <>
              <span className="reader-tools-rule" aria-hidden />
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="slide-menu"
                    disabled={busy}
                  >
                    Slide {current + 1}
                    <ChevronDown aria-hidden />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start">
                  <DropdownMenuItem
                    onSelect={() =>
                      void restructure(
                        { op: "add_slide", after: current },
                        current + 1,
                      )
                    }
                  >
                    <Plus aria-hidden /> New slide after it
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    disabled={current === 0}
                    onSelect={() =>
                      void restructure(
                        { op: "move_slide", slide: current, to: current - 1 },
                        current - 1,
                      )
                    }
                  >
                    <ArrowUp aria-hidden /> Move up
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    disabled={current >= count - 1}
                    onSelect={() =>
                      void restructure(
                        { op: "move_slide", slide: current, to: current + 1 },
                        current + 1,
                      )
                    }
                  >
                    <ArrowDown aria-hidden /> Move down
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    variant="destructive"
                    disabled={count <= 1}
                    onSelect={async () => {
                      if (
                        !(await ask({
                          title: `Delete slide ${current + 1}?`,
                          confirm: "Delete",
                          danger: true,
                        }))
                      )
                        return;
                      void restructure(
                        { op: "delete_slide", slide: current },
                        Math.max(0, current - 1),
                      );
                    }}
                  >
                    <Trash2 aria-hidden /> Delete slide {current + 1}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </>
          )}
          <span className="reader-tools-gap" />
          <IconButton
            label="Undo"
            disabled={!steps.can.undo}
            onClick={() => steps.turn("undo")}
          >
            <Undo2 />
          </IconButton>
          <IconButton
            label="Redo"
            disabled={!steps.can.redo}
            onClick={() => steps.turn("redo")}
          >
            <Redo2 />
          </IconButton>
        </div>
      )}
      <div
        ref={frame}
        className="slides-frame"
        onScroll={follow}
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
          onInput={(event) => {
            const box = (event.target as HTMLElement).closest<HTMLElement>(
              WORDS,
            );
            const first = box && firsts.get(box);
            if (first) sheltered(box, first);
            if (box) recount(box);
            if (box?.matches(".slide-text"))
              box.toggleAttribute("data-empty", !box.textContent?.trim());
            // An empty paragraph shows no sign in front of it.
            for (const paragraph of box?.querySelectorAll("p") ?? [])
              paragraph.toggleAttribute("data-blank", !paragraph.textContent);
            rest();
            onDirty(true);
            finding.again();
          }}
          onPaste={(event) => {
            whole("insertFromPaste", () => plainPaste(event));
            onDirty(true);
          }}
          onKeyDown={(event) => {
            const what = markOf(event);
            if (!what) return;
            event.preventDefault();
            whole(what, () => mark(what));
            onDirty(true);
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
