import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Plus } from "lucide-react";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { files, readerState, type SlidesModel } from "@/lib/files";
import { useUI } from "@/stores/ui";
import type { EditorProps } from "./views";
import type { Box as Cell, Cells } from "./cells";
import { inksOf } from "./colours";
import { ColumnLine } from "./ColumnLine";
import { Opened } from "./deck";
import { forFile } from "./escape";
import { drawFigure, figureOf, figuresIn, nameOf, number } from "./figures";
import { drawRuns } from "./paragraphs";
import { fontsOn } from "./fonts";
import { begun } from "./format";
import { useLinks } from "./linked";
import { pasteLink } from "./links";
import { markParagraphs, useLookedAt } from "./marks";
import { isPhoto, Photos } from "./photos";
import { putPictures } from "./putting";
import { useFind, usePageFinder } from "./FindBar";
import { Pill } from "./Pill";
import { follow, useKeptPlace } from "./place";
import { level, paragraphsAt, put, refit } from "./shape";
import { drawSlide, PT, recount } from "./slide";
import { edgeAt, widen, widthsIn } from "./slide-grid";
import { SlideList, type Listed } from "./SlideList";
import type { AtSlide } from "./SlideMenu";
import { SlideLooks } from "./slide-looks";
import { SlidePanel, SlideTools } from "./SlideTools";
import { FIELDS, useSteps } from "./steps";
import { ThingCard, ThingLayer } from "./ThingLayer";
import { settled, textsIn, thingOf, WORDS } from "./things";
import { tidyIn } from "./typed";
import { typist } from "./typist";
import { useTools, type Extras, type Typing } from "./useTools";
import { useSlides } from "./useSlides";
import { useThings } from "./useThings";
import { WordLink } from "./WordLink";
import { near, useSize, Zoom } from "./zoom";

const OPEN = `${WORDS}[contenteditable=true]`;
/** With so much room, in pixels, the slides are beside the deck in small, too. */
const ROOMY = 860;
/** Whether they're wanted there is remembered. */
const STRIP = "aether-slides-strip";
const remembered = () => {
  try {
    return localStorage.getItem(STRIP) !== "off";
  } catch {
    return true; // Without the browser's storage it's as at first.
  }
};

/** How many rows and columns the cell is over that the caret is in. */
const CELLS: Extras<Typing<SlideLooks>, unknown> = {
  acts: () => ({}),
  seen: (text) => {
    if (
      !text.matches(".slide-cell") ||
      thingOf(text)?.dataset.still !== undefined
    )
      return {};
    const { rowSpan, colSpan } = text as Cell;
    return { cells: [rowSpan, colSpan] };
  },
};

/** The last time a slide was asked for that was gone to: a view that's drawn anew stays where it
 * was. */
let went = 0;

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
 * in the tools over it (SlideTools.tsx) and on the keyboard. What stands on a slide is chosen and
 * pulled (useThings.ts). Speaker notes show under each slide. */
export default function SlidesView({
  model,
  ref_,
  onDirty,
  register,
  marks,
}: EditorProps<SlidesModel>) {
  /** It's only looked at: with changes that aren't made yet, or a sample of a design. */
  const locked = Boolean(marks) || !model.file.editable;
  const root = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const desk = useRef<HTMLDivElement>(null);
  const deck = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [high, setHigh] = useState(0);
  const [roomy, setRoomy] = useState(false);
  const [wanted, setWanted] = useState(remembered);
  const [current, setCurrent] = useState(0);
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
  /** The deck is laid out at its full size, and the desk is as high as it's shown. This says so at
   * once when slides came or went, for what's scrolled to then. */
  const laid = useCallback(() => {
    const { offsetHeight, offsetWidth } = deck.current!;
    const shown = desk.current!.offsetWidth / offsetWidth;
    desk.current!.style.height = `${offsetHeight * shown}px`;
    setHigh(offsetHeight);
  }, []);

  const [photos] = useState(() => new Photos());
  const picture = useCallback(
    (part: string) => photos.url(part) ?? files.picture(ref_, part),
    [photos, ref_],
  );
  const opened = useMemo(() => new Opened(ref_, model), [ref_, model]);

  useLayoutEffect(() => {
    const [all, element] = [root.current, frame.current];
    if (!all || !element) return;
    const look = () => {
      setRoomy(all.clientWidth >= ROOMY);
      setWidth(element.clientWidth);
    };
    const observer = new ResizeObserver(look);
    for (const one of [all, element]) observer.observe(one);
    look();
    const lies = new ResizeObserver(laid);
    lies.observe(deck.current!);
    return () => {
      observer.disconnect();
      lies.disconnect();
    };
  }, [laid]);

  /** What can be typed into, and how that looks. */
  const typing = useRef<Typing<SlideLooks> | null>(null);
  const steps = useSteps(
    deck,
    () => (deck.current ? [deck.current] : []),
    (where) => {
      laid();
      slides.sync();
      where?.scrollIntoView({ block: "nearest" });
      finding.again();
      onDirty(true);
      things.measure();
      tools.look();
      // It may have been taken back before it was known how a table looks.
      void things.dressed();
    },
  );
  const { forget, rest, whole, holding } = steps;
  /** Something stands otherwise now. */
  const changed = () => {
    laid();
    onDirty(true);
    links.close();
    rest();
    finding.again();
    things.measure();
    tools.look();
  };
  const looks = () => typing.current?.looks;
  const phone = useMediaQuery("(max-width: 639px)");
  const things = useThings({
    ...{ deck, frame, scale, size: model.size, opened, picture },
    ...{ whole, holding, changed, looks, editable: !locked, phone },
    shown: setCurrent,
    wrote: (texts) => now.current(texts),
  });
  const { measure } = things;
  const slides = useSlides({
    ...{ deck, model, opened, picture, whole, changed, looks, still },
    fresh: things.named,
    show: (index) => toSlide(index),
  });
  const { names, sync } = slides;
  const count = names.length;

  const composing = useRef(false);
  const written = useRef(new Set<HTMLElement>());
  const typed = (all?: HTMLElement[]) => {
    onDirty(true);
    links.close();
    const { texts = [], looks } = typing.current ?? {};
    // What's written letter by letter, as Japanese is, is the browser's until it's done.
    for (const box of texts)
      for (const p of paragraphsAt(box)) written.current.add(p);
    for (const p of all?.flatMap((box) => [...box.querySelectorAll("p")]) ?? [])
      written.current.add(p);
    if (composing.current || !looks) return;
    const boxes = new Set(
      [...written.current].map((p) => p.closest<HTMLElement>(WORDS)),
    );
    for (const box of texts) {
      const bare =
        !box.querySelector("p") ||
        box.contains(getSelection()?.anchorNode ?? null);
      if (boxes.has(box) || bare) {
        settle(box, looks, written.current);
        settled(thingOf(box)!, scale, picture);
      }
    }
    written.current.clear();
    rest();
    finding.again();
    measure();
    if (frame.current) follow(frame.current);
    tools.look();
  };
  const now = useRef(typed);
  useLayoutEffect(() => {
    now.current = typed;
  });
  /** The texts of what's chosen as a whole. */
  const { current: chosen } = things;
  const meant = useCallback(() => {
    const { all, whole } = chosen.current ?? {};
    return all && whole ? all.flatMap(textsIn) : undefined;
  }, [chosen]);
  const tools = useTools({
    ...{ pages: typing, frame, whole, typed, follow, phone, meant },
    ...{ editable: !locked, extras: CELLS },
  });
  const { look } = tools;
  // The browser says when the caret goes elsewhere, not when something else is chosen.
  useEffect(() => look(), [things.chosen, look]);
  /** Does something to the table that the caret is in, or was in before a menu was opened. */
  const inTable = (what: Cells) => {
    const cell = tools.back();
    if (cell?.matches(".slide-cell")) things.regrid(cell, what);
  };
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
    typing.current = {
      looks: new SlideLooks(model, picture),
      get texts() {
        return [...element.querySelectorAll<HTMLElement>(OPEN)];
      },
    };
    element.replaceChildren(
      ...model.slides.map((slide, at) =>
        drawFigure(String(at), slide, model.size, picture, !locked),
      ),
    );
    number(element, model.first);
    laid();
    sync();
    if (drafted)
      markParagraphs(
        element,
        drafted,
        (id) => opened.runs.get(id) ?? [],
        (some) => drawRuns(some, picture),
      );
    forget();
    measure();
    document.execCommand("defaultParagraphSeparator", false, "p");
    return () => photos.forget();
  }, [
    model,
    picture,
    photos,
    drafted,
    locked,
    opened,
    forget,
    laid,
    measure,
    sync,
  ]);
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
    const all = figuresIn(element);
    const shares = all.map((figure) => {
      const { top, bottom, height } = figure.getBoundingClientRect();
      const high = Math.min(bottom, view.bottom) - Math.max(top, view.top);
      return Math.max(0, high) / Math.max(1, height);
    });
    // Another one has to be seen more than this one.
    let best = Math.min(current, all.length - 1);
    shares.forEach((share, at) => {
      if (share > (shares[best] ?? 0) + 0.01) best = at;
    });
    setCurrent(best);
  };

  const toSlide = (index: number, atOnce = still) => {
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
        !atOnce && Math.abs(down) < 3 * element.clientHeight
          ? "smooth"
          : "auto",
    });
  };

  // A tap on one of its slides in the chat comes here: at once where it's only now opened.
  const tapped = useUI((ui) =>
    ui.reader?.ref === ref_ ? ui.reader.slide : undefined,
  );
  const open = useRef(false);
  useLayoutEffect(() => {
    if (!width) return;
    if (tapped && tapped.key !== went) {
      went = tapped.key;
      laid();
      toSlide(tapped.at, still || !open.current);
    }
    open.current = true;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once for each time it's asked.
  }, [tapped, width]);

  /** The slide that a link goes to which stays in the deck. */
  const slideOf = (a: HTMLElement) => {
    const said = /^#(slide-(\d+)|next|previous|first|last)$/.exec(
      a.getAttribute("href") ?? "",
    );
    if (!said) return null;
    const all = figuresIn(deck.current);
    if (said[2])
      return all.find((one) => nameOf(one) === String(Number(said[2]) - 1));
    const here = all.indexOf(figureOf(a)!);
    const goes = { next: here + 1, previous: here - 1, first: 0 };
    return all.at(goes[said[1] as keyof typeof goes] ?? -1);
  };

  useEffect(() => {
    register({
      save: async ({ version, base, over }) => {
        await photos.ready();
        const element = deck.current;
        if (!element) return null;
        const ops = opened.changes(element, (name) => photos.nameOf(name));
        if (!ops.length && version === model.version) return null;
        return files.edit(ref_, version, { ops, base, over });
      },
    });
    return () => register(null);
  }, [register, opened, ref_, model.version, photos]);

  const chooser = useRef<HTMLInputElement>(null);
  /** The place that a picture is chosen for. */
  const seat = useRef<HTMLElement | null>(null);
  const choosePicture = (into: HTMLElement | null = null) => {
    seat.current = into;
    chooser.current?.click();
  };
  /** Puts pictures on a slide: into a place for one, or where they were let go. They're there at
   * once, and gone again if the server can't take them. */
  const putIn = (
    chosen: File[],
    where?: { target: Element | null; point?: React.DragEvent },
  ) => {
    const { target = null, point: dropped } = where ?? {};
    const under = figureOf(target);
    const slide = under ? Number(under.dataset.index) : current;
    const place = target?.closest(".slide-seat");
    const into = place ? thingOf(place)! : undefined;
    const point = dropped && {
      clientX: dropped.clientX,
      clientY: dropped.clientY,
    };
    const first = deck.current?.firstChild;
    void putPictures(photos, chosen, {
      where: "on a slide",
      put: (name, size) => {
        // Not if the deck has been drawn anew.
        if (deck.current?.firstChild === first)
          things.addPicture(slide, name, size, { point, into });
      },
      lost: things.dropPicture,
    });
  };
  /** What's pasted comes where the caret is, as words only. With nothing to type into it's something
   * new on the slide: a picture, or words in a box of their own. */
  const paste = (event: ClipboardEvent) => {
    const { clipboardData: data } = event;
    const { looks } = typing.current ?? {};
    if (locked || !data || !looks || event.defaultPrevented) return;
    const box = (event.target as Element).closest<HTMLElement>(OPEN);
    const given = !box && things.give(data, current);
    if (given) {
      event.preventDefault();
      // Of another deck's things it's their pictures that can come here.
      if (given !== true) void taken(given).then((file) => putIn([file]));
      return;
    }
    const words = data.getData("text/plain");
    const pictures = [...data.files].filter(isPhoto);
    if (!words && !pictures.length) return;
    event.preventDefault();
    if (!words) return putIn(pictures);
    const text = box ?? things.addText(current);
    if (!text) return;
    whole(
      "insertFromPaste",
      () => pasteLink(text, looks, words) || put(text, looks, words),
    );
    typed();
  };
  /** What's chosen goes on the clipboard, and is cut from its slide if it can be put back. */
  const take = (event: ClipboardEvent) => {
    const { clipboardData: data, type } = event;
    if (locked || !data || !chosen.current?.whole) return;
    event.preventDefault();
    if (things.take(data) && type === "cut") things.drop();
  };
  /** The keys for whole slides: Control and M for a new one, as in PowerPoint and Google Slides, and
   * ⌘⇧D for another like this one. ⌘A is for all that stands on it, unless it's for some words. */
  const keyed = (event: KeyboardEvent) => {
    const key = event.key.toLowerCase();
    const { ctrlKey, metaKey, shiftKey, altKey } = event;
    if (locked || altKey) return;
    if (key === "a" && (ctrlKey || metaKey) && !shiftKey) {
      const figure = deck.current?.children[current];
      const typed = (event.target as Element).closest(FIELDS);
      if (typed || !figure) return;
      event.preventDefault();
      return things.chooseAll(figure);
    }
    const fresh = key === "m" && ctrlKey && !metaKey && !shiftKey;
    const again = key === "d" && (ctrlKey || metaKey) && shiftKey;
    if (!fresh && !again) return;
    event.preventDefault();
    if (fresh) void slides.add(current);
    else slides.act(current, "copy");
  };
  const asked = useRef({ paste, take, keyed });
  useLayoutEffect(() => {
    asked.current = { paste, take, keyed };
  });
  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    const controller = new AbortController();
    const { signal } = controller;
    // Also when nothing has the focus.
    const here = ({ target }: Event) =>
      target === document.body || element.contains(target as Node);
    const near = (event: Event) =>
      here(event) || (event.target as Element).closest(".slides-strip");
    addEventListener(
      "paste",
      (event) => here(event) && asked.current.paste(event),
      { signal },
    );
    addEventListener(
      "keydown",
      (event) => near(event) && asked.current.keyed(event),
      { signal },
    );
    for (const type of ["copy", "cut"] as const)
      element.addEventListener(type, (event) => asked.current.take(event), {
        signal,
      });
    // Safari asks first where nothing is typed into.
    for (const type of ["beforecopy", "beforecut", "beforepaste"])
      element.addEventListener(
        type,
        (event) => chosen.current?.whole && event.preventDefault(),
        { signal },
      );
    return () => controller.abort();
  }, [chosen]);
  const own = names[current] ?? names.at(-1) ?? "";
  const slide: AtSlide = {
    ...{ slide: current, count, layouts: model.layouts ?? [] },
    shape: model.size.width / model.size.height,
    onText: () => things.addText(current),
    onTable: (size) => void things.addTable(current, size),
    onShape: (form) => void things.addShape(current, form),
    onPicture: () => choosePicture(),
    onSlide: (what) => slides.act(current, what),
    onNew: (layout) => void slides.add(current, layout),
    drawn: async (layout) => {
      const [begun] = slides.begun([layout], own);
      return drawSlide((await begun!).slide, model.size, picture, true);
    },
  };
  const strip = roomy && wanted && !locked;
  const toStrip = () => {
    setWanted(!strip);
    try {
      localStorage.setItem(STRIP, strip ? "off" : "on");
    } catch {
      /* It's shown or hidden for this time. */
    }
  };
  const listed: Listed = {
    ...{ names, here: own, shape: slide.shape, still },
    figure: (at) =>
      (deck.current?.children[at] as HTMLElement | undefined) ?? undefined,
    onGo: (at) => {
      things.choose(null);
      toSlide(at);
    },
    ...(!locked && {
      onMove: slides.to,
      onDo: (at, what) =>
        what === "new" ? void slides.add(at) : slides.act(at, what),
    }),
  };
  const linking = !!tools.now && !things.chosen?.whole;
  const fonts = useMemo(() => fontsOn(model), [model]);
  const colors = inksOf(opened.slides.get(own)?.palette);

  return (
    <div
      ref={root}
      className="slides"
      data-slot="slides-view"
      data-strip={strip || undefined}
      data-low={(phone || things.more) && things.chosen?.whole ? "" : undefined}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !tools.panel) return;
        event.preventDefault();
        tools.toggle();
      }}
    >
      <input
        ref={chooser}
        type="file"
        hidden
        multiple
        accept="image/*,.heic,.heif"
        aria-label="Pictures to add"
        onChange={(event) => {
          putIn([...(event.target.files ?? [])], { target: seat.current });
          event.target.value = "";
        }}
      />
      {finding.bar}
      {!locked && !finding.bar && (
        <SlideTools
          {...{ now: tools.now, fonts, colors, acts: tools.acts, phone }}
          at={slide}
          linking={linking}
          panel={tools.panel}
          onPanel={tools.toggle}
          can={steps.can}
          turn={steps.turn}
          onLink={links.write}
          onCells={inTable}
        />
      )}
      <div className="slides-row">
        {strip && (
          <nav className="slides-strip" aria-label="Slides" data-scrolls>
            <SlideList key={model.version} strip {...listed} />
          </nav>
        )}
        <div
          ref={frame}
          className="slides-frame"
          onScroll={seen}
          tabIndex={locked ? 0 : undefined}
          onPointerDown={things.point}
          onMouseDown={things.press}
          onDragOver={(event) => {
            if (locked || !event.dataTransfer.types.includes("Files")) return;
            event.preventDefault();
            event.stopPropagation();
            event.dataTransfer.dropEffect = "copy";
          }}
          onDrop={(event) => {
            const chosen = [...event.dataTransfer.files];
            if (locked || !chosen.length) return;
            event.preventDefault();
            event.stopPropagation();
            putIn(chosen, { target: event.target as Element, point: event });
          }}
        >
          <div
            ref={desk}
            className="slides-desk"
            style={{ width: slidePx * scale, height: high * scale }}
          >
            <div
              ref={deck}
              className="slides-deck"
              data-edits={locked ? undefined : ""}
              data-pulling={things.pulling ? "" : undefined}
              style={
                {
                  ...{ width: slidePx, transform: `scale(${scale})` },
                  "--shown": scale,
                } as React.CSSProperties
              }
              onPointerMove={(event) => {
                if (locked || event.pointerType !== "mouse" || event.buttons)
                  return;
                event.currentTarget.toggleAttribute(
                  "data-grab",
                  things.isGrip(event),
                );
              }}
              onFocus={(event) => {
                things.typing(event.target);
                const figure = (
                  event.target as HTMLElement
                ).closest<HTMLElement>(".slide");
                if (figure) setCurrent(Number(figure.dataset.index));
              }}
              onInput={() => typed()}
              onCompositionStart={() => (composing.current = true)}
              onCompositionEnd={() => {
                composing.current = false;
                typed();
              }}
              onClick={(event) => {
                const asks = (event.target as Element).closest<HTMLElement>(
                  ".slide-seat > button",
                );
                if (asks) choosePicture(asks);
                else links.press(event);
              }}
              onKeyDown={(event) => {
                const box = (event.target as Element).closest<HTMLElement>(
                  OPEN,
                );
                const { looks } = typing.current ?? {};
                const key = event.key.toLowerCase();
                const held = event.metaKey || event.ctrlKey;
                if (!box || !looks) return;
                // Unless that closed a menu.
                const free =
                  !event.isDefaultPrevented() || forFile.has(event.nativeEvent);
                if (key === "escape" && free && !tools.panel) {
                  event.preventDefault();
                  event.stopPropagation();
                  return things.choose(thingOf(box));
                }
                if (key === "tab" && !event.altKey && !held) {
                  const step = event.shiftKey ? -1 : 1;
                  let leveled = false;
                  if (!box.matches(".slide-cell"))
                    whole("formatIndent", () => {
                      leveled = level(box, looks, step);
                    });
                  // From cell to cell in a table, and after the last to a new row. Elsewhere Shift
                  // and Tab leave the box.
                  const cell = box.matches(".slide-cell");
                  const moved = leveled || (cell && toBox(box, step));
                  if (!moved && event.shiftKey) return;
                  event.preventDefault();
                  event.stopPropagation();
                  if (leveled) return typed();
                  if (moved) return;
                  if (cell) return things.regrid(box, "below");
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
          {!locked && (
            <button
              type="button"
              className="slides-more"
              style={{ width: slidePx * scale }}
              onClick={() => void slides.add(count - 1)}
            >
              <Plus aria-hidden />
              New slide
            </button>
          )}
          {!locked && (
            <ColumnLine
              {...{ frame, scale, edgeAt, widthsIn }}
              onPull={(table, widths) => {
                whole("columns", () => widen(table, widths));
                changed();
              }}
            />
          )}
          {!locked && (
            <ThingLayer
              {...{ things, phone }}
              onKeyDown={(event) => {
                if (things.typed(event)) return;
                const asked = things.keyed(event) ?? tools.keyed(event);
                if (!asked) return;
                event.preventDefault();
                event.stopPropagation();
                asked();
              }}
            />
          )}
        </div>
      </div>
      <Pill
        page={current + 1}
        pages={count}
        noun="Slide"
        onFind={finding.open}
        goals={
          count > 1 || strip || (roomy && !locked)
            ? {
                list: (close) => (
                  <SlideList
                    {...listed}
                    onGo={(at) => {
                      close();
                      listed.onGo(at);
                    }}
                  />
                ),
                strip:
                  roomy && !locked
                    ? { shown: strip, onChange: toStrip }
                    : undefined,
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
          linking={linking}
          onLink={links.write}
          onCells={inTable}
          onClose={() => tools.toggle()}
        />
      )}
      {!locked && !tools.panel && <ThingCard {...{ things, phone }} />}
      <WordLink {...links.shown} phone={phone} />
    </div>
  );
}

/** The file of a picture that's shown. */
async function taken({ src, alt }: HTMLImageElement) {
  const data = await (await fetch(src)).blob();
  return new File([data], alt || "Picture", { type: data.type });
}
