import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Diff, MessageSquareText } from "lucide-react";
import { toast } from "sonner";
import { IconButton } from "@/components/app/IconButton";
import { Choices } from "@/components/settings/rows";
import { Button } from "@/components/ui/button";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import { ApiError } from "@/lib/api";
import {
  files,
  readerState,
  type WordBlock,
  type WordModel,
  type WordRun,
} from "@/lib/files";
import type { EditorProps } from "./views";
import { diffParagraphs } from "./changes";
import { isKept, normalize, piecesOf } from "./paragraphs";
import { ruled } from "./breaks";
import { useLinks } from "./linked";
import { pasteLink, typedLink } from "./links";
import { fontsFor } from "./fonts";
import { begun } from "./format";
import { cellsIn, dressed, exactly } from "./grid";
import { markParagraphs, useLookedAt } from "./marks";
import { Pages } from "./pages";
import { isPhoto, Photos } from "./photos";
import { dropPicture } from "./pictures";
import { holdTop, useKeptPlace } from "./place";
import { RemarkCard, type OpenRemark } from "./Remarks";
import { PT } from "./tabs";
import { holding, level, paragraphsAt, put, refit, reshape } from "./shape";
import { forgetTurns, standing, tidy, toCell } from "./typed";
import { drawAgain, flat } from "./word";
import { useFind, usePageFinder } from "./FindBar";
import { wholeOf } from "./looks";
import { Pill } from "./Pill";
import { rangeIn } from "./lines";
import { useSteps } from "./steps";
import { cellsOf, laid, widen } from "./tables";
import { useTools } from "./tools";
import { WordColumns } from "./WordColumns";
import { WordLink } from "./WordLink";
import { WordPicture } from "./WordPicture";
import { WordPanel, WordTools } from "./WordTools";
import { near, useSize, Zoom } from "./zoom";

/** Narrower than this there's a choice between the pages and their text alone; narrower than
 * that, as on a phone, it's the text unless pages were asked for. */
const BOTH = 720;
const NARROW = 560;
const CHOICE = "aether-word-pages";
const PAPER = ".word-page[contenteditable=true]";

function wantsPages(): boolean | null {
  try {
    const value = localStorage.getItem(CHOICE);
    return value === null ? null : value === "yes";
  } catch {
    return null;
  }
}

function keepPages(yes: boolean) {
  try {
    localStorage.setItem(CHOICE, yes ? "yes" : "no");
  } catch {
    // Private windows can refuse storage; it holds for this file.
  }
}

/** A Word document on its pages, typed into like Word: its text is drawn from the document's
 * paragraphs and tables with their whole look, and laid on sheets with what's at their top and
 * foot (pages.ts). Locked paragraphs (fields, pictures among the words, tracked changes) show as
 * they are and can't be typed in. On a phone its text alone reflows to the screen, as in Word's
 * mobile view, and a tap shows the pages. */
export default function WordView({
  ref_,
  model,
  onDirty,
  register,
  marks,
}: EditorProps<WordModel>) {
  const frame = useRef<HTMLDivElement>(null);
  const desk = useRef<HTMLDivElement>(null);
  const paper = useRef<HTMLElement | null>(null);
  const pages = useRef<Pages | null>(null);
  const comments = useRef<HTMLButtonElement>(null);
  const still = useReducedMotion();
  const [width, setWidth] = useState(0);
  // Drawn anew after a save, it's looked at as before.
  const [was] = useState(() =>
    readerState.look?.ref === ref_ ? readerState.look : null,
  );
  const [paged, setPaged] = useState(wantsPages);
  const [zoom, setZoom] = useState(was?.zoom);
  const [letters, setLetters] = useState(was?.letters ?? 1);
  const [clean, setClean] = useState(was?.clean ?? false);
  const [place, setPlace] = useState({ page: 1, pages: 0 });
  const [open, setOpen] = useState<OpenRemark | null>(null);
  useEffect(() => {
    readerState.look = { ref: ref_, zoom, letters, clean };
  }, [ref_, zoom, letters, clean]);

  const both = width > 0 && width < BOTH;
  const reflow = both && !(paged ?? width >= NARROW);
  const { original, homes, locked, blocks, tracked, sheet } = useMemo(
    () => read(model),
    [model],
  );
  const fonts = useMemo(
    () => fontsFor(model.blocks, model.styles?.[0]?.look.look.font),
    [model],
  );
  const fit = Math.min(1, Math.max(0.2, (width - (both ? 16 : 32)) / sheet));
  const scale = reflow ? 1 : (zoom ?? fit);

  // Known before the page is first shown, so it doesn't open at another size.
  useLayoutEffect(() => {
    const element = frame.current;
    if (!element) return;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    setWidth(element.clientWidth);
    return () => observer.disconnect();
  }, []);

  /** Lays the text anew: `forget` when its letters are of another size. */
  const lay = useRef((_forget?: boolean) => {});
  const steps = useSteps(
    desk,
    () => pages.current?.texts ?? [],
    (where) => {
      const made = pages.current;
      if (!made) return;
      made.again();
      for (const text of made.texts) tidy(text);
      made.reconcile(true);
      lay.current();
      if (frame.current) follow(frame.current, where);
      again();
      onDirty(true);
      void fitted();
    },
  );
  const { forget, rest, whole } = steps;
  const [photos] = useState(() => new Photos());

  /** All that has changed since the document was opened. */
  const changes = useCallback(
    (made: Pages) =>
      photos.named(
        diffParagraphs(
          standing(made.texts),
          original,
          locked,
          (table) => laid(table, made.kit),
          homes,
        ),
      ),
    [original, homes, locked, photos],
  );

  /** Once rows or columns have come or gone: a style has a look for the first row of a table, or
   * for every second one, and only the server knows which cells that is now. */
  const fitted = useCallback(async () => {
    const made = pages.current;
    if (!made) return;
    const ask = (table: number) =>
      files.table(ref_, { base: model.version, ops: changes(made), table });
    await dressed(made, ask, (table, looks) => {
      const text = table.closest<HTMLElement>(".word-page")!;
      if (pages.current !== made || composing.current) return;
      let other = false;
      holding(text, () => {
        other = exactly(table, looks, made.looks);
      });
      if (!other) return;
      made.reconcile(true);
      lay.current();
      rest();
    });
  }, [changes, model.version, ref_, rest]);

  const drafted = marks?.preview;
  const editable = !marks;
  useLayoutEffect(() => {
    const element = desk.current;
    if (!element) return;
    const picture = (part: string) =>
      photos.url(part) ?? files.picture(ref_, part);
    const made = new Pages(model, picture);
    pages.current = made;
    paper.current = made.paper;
    for (const text of made.texts) {
      text.setAttribute(
        "aria-label",
        `${model.file.name}${editable ? ", editable" : " with the changes"}`,
      );
      text.setAttribute("role", editable ? "textbox" : "document");
      if (!editable) continue;
      text.contentEditable = "true";
      text.tabIndex = 0;
      text.spellcheck = true;
      text.setAttribute("aria-multiline", "true");
    }
    if (drafted)
      markParagraphs(
        made.paper,
        drafted,
        (id) => blocks.get(id)?.runs ?? [],
        (runs, id) => drawAgain(runs, blocks.get(id), made.kit),
      );
    element.replaceChildren(made.paper);
    forget();
    if (editable) document.execCommand("defaultParagraphSeparator", false, "p");
    return () => {
      pages.current = null;
      photos.forget();
    };
  }, [model, ref_, drafted, blocks, editable, forget, photos]);

  /** Whether it has any headings to go to. */
  const [headed, setHeaded] = useState(false);

  /** Where what's seen is, in the document at full size. */
  const seen = useCallback(() => {
    const [element, made] = [frame.current, pages.current];
    if (!element || !made?.count) return;
    const top =
      element.getBoundingClientRect().top + element.clientHeight * 0.4;
    const y = (top - made.paper.getBoundingClientRect().top) / made.scale;
    const [page, all] = [made.at(y), made.reflow ? 0 : made.count];
    setPlace((old) =>
      old.page === page && old.pages === all ? old : { page, pages: all },
    );
  }, []);

  /** The paragraph at the top stays there when everything around it moves. */
  const stay = useRef<(() => void) | null>(null);
  /** It's just been changed from pages to text, or back. */
  const turned = useRef(false);
  const hold = useCallback(() => {
    if (frame.current && paper.current)
      stay.current = holdTop(frame.current, paper.current);
  }, []);

  // As large as it's looked at. Its lines stay as they are, whatever that is.
  const sized = useCallback(() => {
    const [made, element] = [pages.current, desk.current];
    if (!made || !element) return;
    made.scale = scale;
    made.paper.style.transform = scale === 1 ? "" : `scale(${scale})`;
    Object.assign(
      element.style,
      made.reflow
        ? { width: "", height: "" }
        : {
            width: `${made.width * scale}px`,
            height: `${made.height * scale}px`,
          },
    );
  }, [scale]);
  useLayoutEffect(() => {
    lay.current = (forget) => {
      const made = pages.current;
      if (!made) return;
      sized();
      if (forget) made.forget();
      made.lay();
      sized();
      seen();
      setHeaded(!headingsIn(made.paper).next().done);
    };
    sized();
    seen();
  }, [sized, seen]);

  const finding = useFind(
    usePageFinder(frame, paper, {
      skip: ".word-measure, .word-head, .word-foot",
      hidden: clean ? "del" : "",
      aside: ".word-layer",
    }),
  );
  const { again } = finding;

  /** Lays the text on its pages, or as wide as the screen. */
  const wide = reflow ? width : +(width > 0);
  useLayoutEffect(() => {
    const [made, element] = [pages.current, frame.current];
    if (!made || !element || !wide) return;
    made.reflow = reflow;
    made.paper.toggleAttribute("data-clean", clean);
    made.paper.style.setProperty("--letters", reflow ? `${1.1 * letters}` : "");
    lay.current(true);
    stay.current?.();
    stay.current = null;
    if (turned.current && !still)
      desk.current?.animate(
        [{ opacity: 0, transform: "translateY(10px)" }, {}],
        { duration: 280, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" },
      );
    turned.current = false;
    again();
    // Letters that come later are of another width.
    let gone = false;
    void document.fonts?.ready.then(() => !gone && lay.current(true));
    return () => {
      gone = true;
    };
  }, [wide, reflow, clean, letters, model, drafted, again, still]);

  const coming = useRef(0);
  const composing = useRef(false);
  /** The card of a link goes when something is typed. */
  const gone = useRef(() => {});
  const written = useRef(new Set<HTMLElement>());
  /** What was changed without the caret being there. */
  const elsewhere = useRef<Element | null>(null);
  const typed = () => {
    onDirty(true);
    gone.current();
    // The caret may be somewhere else by the time that's seen to.
    for (const text of pages.current?.texts ?? [])
      for (const p of paragraphsAt(text)) written.current.add(p);
    if (composing.current) return;
    cancelAnimationFrame(coming.current);
    coming.current = requestAnimationFrame(() => {
      const made = pages.current;
      if (!made) return;
      for (const text of made.texts) {
        forgetTurns(text, elsewhere.current);
        tidy(text);
        for (const p of written.current)
          if (text.contains(p)) refit(p, text, made.looks);
      }
      written.current.clear();
      elsewhere.current = null;
      const others = made.reconcile();
      lay.current();
      if (frame.current) follow(frame.current);
      rest();
      again();
      tools.look();
      if (others) void fitted();
    });
  };
  useEffect(() => () => cancelAnimationFrame(coming.current), []);
  const phone = useMediaQuery("(max-width: 639px)");
  const tools = useTools({
    ...{ pages, frame, whole, typed, follow, phone, editable },
  });
  const links = useLinks({
    ...{ pages, places: model.places, acts: tools.acts, back: tools.back },
    toPlace: (paragraph) => toPlace(paragraph),
  });
  useLayoutEffect(() => {
    gone.current = links.close;
  });
  const now = useRef(typed);
  useLayoutEffect(() => {
    now.current = typed;
  });
  const chooser = useRef<HTMLInputElement>(null);
  /** Puts pictures in where the caret is. They're there at once, and gone again if the server can't
   * take them. */
  const putIn = async (chosen: File[]) => {
    const made = pages.current;
    const wrong = (error: unknown) =>
      toast.error(
        error instanceof ApiError
          ? error.message
          : "That picture couldn’t be added.",
      );
    const lost = (name: string, error: unknown) => {
      wrong(error);
      const { texts = [], looks } = pages.current ?? {};
      whole("picture", () => {
        for (const text of texts) if (dropPicture(text, looks!, name)) break;
      });
      now.current();
    };
    const photographs = chosen.filter(isPhoto);
    if (chosen.length && !photographs.length)
      toast.error("Only pictures can be put into a document.");
    for (const file of photographs)
      try {
        const { name, size } = await photos.add(file, lost);
        if (pages.current !== made) return;
        tools.acts.picture(name, size);
      } catch (error) {
        wrong(error);
      }
  };
  /** Something dragged over the page: the caret says where it would go. */
  const over = (event: React.DragEvent) => {
    const text = (event.target as Element).closest<HTMLElement>(PAPER);
    if (!editable || !text || !event.dataTransfer.types.includes("Files"))
      return false;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = "copy";
    const at = spotUnder(event.clientX, event.clientY);
    if (!at || !text.contains(at[0])) return true;
    text.focus({ preventScroll: true });
    getSelection()!.collapse(...at);
    return true;
  };
  useEffect(() => {
    const element = desk.current;
    if (!element || !editable) return;
    let within = false;
    const before = (event: InputEvent) => {
      const text = (event.target as Element).closest<HTMLElement>(PAPER);
      const { looks } = pages.current ?? {};
      if (!text || !looks || event.isComposing) return;
      const { inputType: type, data } = event;
      const makes = { insertText: begun, insertParagraph: ruled }[type];
      const sign =
        !within &&
        (data ?? " ") === " " &&
        (makes?.(text, looks) ?? (makes && typedLink(text, looks)));
      if (sign) {
        // First what's typed is there. Then it's a list, a line across the page or a link, and that
        // can be taken back by itself.
        event.preventDefault();
        within = true;
        whole(type, () => document.execCommand(type, false, data ?? undefined));
        within = false;
        whole("format", sign);
        return now.current();
      }
      whole(type, () => {
        if (!reshape(event, text, looks)) return;
        event.preventDefault();
        now.current();
      });
    };
    element.addEventListener("beforeinput", before);
    return () => element.removeEventListener("beforeinput", before);
  }, [editable, whole]);

  const size = useSize(
    frame,
    reflow ? letters : scale,
    (value) => {
      if (!reflow) return setZoom(near(value, fit) ? undefined : value);
      hold();
      setLetters(value);
    },
    reflow ? null : desk,
    reflow
      ? { leap: true, least: 0.7, most: 2.5 }
      : { least: Math.min(0.35, fit), rest: both ? fit : 0 },
  );
  useKeptPlace(frame, ref_, paper, width > 0);
  useLookedAt(paper, marks, width);

  useEffect(() => {
    register({
      save: async ({ version, base, over }) => {
        await photos.ready();
        const made = pages.current;
        if (!made) return null;
        const ops = changes(made);
        if (!ops.length && version === model.version) return null;
        return files.edit(ref_, version, { ops, base, over });
      },
    });
    return () => register(null);
  }, [register, changes, model.version, ref_, photos]);

  /** Goes to a place: gliding if it's near, at once if it's far. */
  const go = (y: number) => {
    const element = frame.current;
    if (!element) return;
    const near = Math.abs(y - element.scrollTop) < 3 * element.clientHeight;
    element.scrollTo({ top: y, behavior: near && !still ? "smooth" : "auto" });
  };
  const downTo = (element: Element) =>
    element.getBoundingClientRect().top -
    frame.current!.getBoundingClientRect().top +
    frame.current!.scrollTop;
  /** The headings as they were when they were asked for: some may just have been written. */
  const heads = useRef<HTMLElement[]>([]);
  const outline = () => {
    const made = pages.current;
    if (!made) return { headings: [] };
    const { top } = frame.current!.getBoundingClientRect();
    const paper = made.paper.getBoundingClientRect().top;
    let here = "0";
    const all = [...headingsIn(made.paper)];
    heads.current = all.map(({ element }) => element);
    const found = all.map(({ element, ...one }, at) => {
      const rect = element.getBoundingClientRect();
      const id = String(at);
      if (rect.top < top + 80) here = id;
      const page = made.at((rect.top - paper) / made.scale + 8);
      return { ...one, id, ...(!made.reflow && { page }) };
    });
    return { headings: found, here };
  };
  /** Goes to a paragraph, and has it stand out for a moment. */
  const toPlace = (element?: HTMLElement) => {
    if (!element?.isConnected) return;
    go(downTo(element) - 24);
    element.dataset.found = "";
    setTimeout(() => delete element.dataset.found, 1600);
  };
  const toHeading = (id: string) => toPlace(heads.current[Number(id)]);
  const toPage = (page: number) => {
    const made = pages.current;
    if (made) go(downTo(made.paper) + made.top(page) * made.scale - 12);
  };

  /** The comments whose words are there, as they follow each other. */
  const order = () => [
    ...new Set(
      [
        ...(paper.current?.querySelectorAll<HTMLElement>(
          ".word-page [data-remark]",
        ) ?? []),
      ].map((words) => Number(words.dataset.remark)),
    ),
  ];
  const showRemark = (index: number, asked: boolean) => {
    const all = paper.current?.querySelectorAll<HTMLElement>("[data-remark]");
    let first: HTMLElement | undefined;
    for (const words of all ?? []) {
      const own = Number(words.dataset.remark) === index;
      words.toggleAttribute("data-open", own);
      if (own) first ??= words;
    }
    if (!first) return setOpen(null);
    if (asked) {
      const element = frame.current!;
      const top = downTo(first);
      const { scrollTop, clientHeight } = element;
      if (top < scrollTop + 40 || top > scrollTop + clientHeight * 0.6)
        element.scrollTop = top - clientHeight * 0.3;
    }
    setOpen({ index, words: first, asked });
  };
  const closeRemark = () => {
    for (const words of paper.current?.querySelectorAll("[data-open]") ?? [])
      words.removeAttribute("data-open");
    setOpen(null);
  };
  const remarks = model.remarks ?? [];

  return (
    <div
      className="word"
      data-slot="word-view"
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !tools.panel) return;
        event.preventDefault();
        tools.toggle();
      }}
    >
      {finding.bar}
      {editable && !finding.bar && (
        <WordTools
          now={tools.now}
          styles={model.styles ?? []}
          fonts={fonts}
          acts={tools.acts}
          phone={phone}
          panel={tools.panel}
          onPanel={tools.toggle}
          can={steps.can}
          turn={steps.turn}
          onLink={links.write}
          onPicture={() => chooser.current?.click()}
        >
          {remarks.length > 0 && (
            <Button
              ref={comments}
              size="sm"
              variant="ghost"
              className="word-comments"
              aria-haspopup="dialog"
              aria-label={
                remarks.length === 1
                  ? "1 comment"
                  : `${remarks.length} comments`
              }
              onClick={() => {
                const [first] = order();
                if (first !== undefined) showRemark(first, true);
              }}
            >
              <MessageSquareText aria-hidden />
              {remarks.length}
            </Button>
          )}
          {tracked && (
            <IconButton
              label="Hide tracked changes"
              aria-pressed={clean}
              onClick={() => {
                hold();
                setClean(!clean);
              }}
            >
              <Diff />
            </IconButton>
          )}
        </WordTools>
      )}
      <div
        ref={frame}
        className="word-frame"
        data-reflow={reflow || undefined}
        data-small={both || undefined}
        // With nothing to type in, the arrow keys still scroll it.
        tabIndex={marks ? 0 : undefined}
        onScroll={seen}
      >
        <div
          ref={desk}
          className="word-desk"
          onInput={typed}
          onCompositionStart={() => (composing.current = true)}
          onCompositionEnd={() => {
            composing.current = false;
            typed();
          }}
          onClick={(event) => {
            const words = (event.target as HTMLElement).closest<HTMLElement>(
              "[data-remark]",
            );
            if (links.press(event)) return;
            if (words && getSelection()?.isCollapsed !== false)
              showRemark(Number(words.dataset.remark), false);
            else if (editable) pick(event.target as HTMLElement);
          }}
          onPaste={(event) => {
            const text = (event.target as Element).closest<HTMLElement>(PAPER);
            const { looks } = pages.current ?? {};
            if (!text || !looks) return;
            event.preventDefault();
            const words = event.clipboardData.getData("text/plain");
            const shots = [...event.clipboardData.files].filter(isPhoto);
            if (!words && shots.length) return void putIn(shots);
            if (words)
              whole(
                "insertFromPaste",
                () => pasteLink(text, looks, words) || put(text, looks, words),
              );
            typed();
          }}
          onKeyDown={(event) => {
            const key = event.key.toLowerCase();
            const text = (event.target as Element).closest<HTMLElement>(PAPER);
            const { looks } = pages.current ?? {};
            // From a picture that's selected to what can be done to it.
            const card =
              key === "tab" && !event.shiftKey && tools.now?.picture
                ? document.querySelector<HTMLElement>(".picture-card button")
                : null;
            if (card) {
              event.preventDefault();
              return card.focus();
            }
            if (key === "tab" && text && looks && !event.altKey) {
              const step = event.shiftKey ? -1 : 1;
              let leveled = false;
              whole("formatIndent", () => {
                leveled = level(text, looks, step);
              });
              // From cell to cell in a table, and after the last to a new row. Elsewhere Shift and
              // Tab leave the page.
              const moved = leveled || toCell(text, step);
              if (!moved && event.shiftKey) return;
              event.preventDefault();
              // The sheet it's in on a phone would go on to what's next in it.
              event.stopPropagation();
              if (leveled) return typed();
              if (moved) return;
              if (cellsIn(text)) return tools.acts.cells("below");
              return whole("insertText", () =>
                document.execCommand("insertText", false, "\t"),
              );
            }
            const held = event.metaKey || event.ctrlKey;
            if (key === "enter" && event.altKey && !held && links.follow())
              return event.preventDefault();
            const asked =
              key === "k" && held && text ? links.write : tools.keyed(event);
            if (!asked) return;
            event.preventDefault();
            asked();
          }}
          onDragEnter={over}
          onDragOver={over}
          onDrop={(event) => {
            if (over(event)) void putIn([...event.dataTransfer.files]);
          }}
        />
        {editable && !reflow && (
          <WordColumns
            frame={frame}
            scale={scale}
            room={(table) => pages.current?.roomOf(table) ?? 0}
            onPull={(table, widths) => {
              whole("table", () => widen(table, widths, true));
              elsewhere.current = table;
              typed();
            }}
          />
        )}
        <WordPicture
          picture={(editable && tools.now?.picture) || null}
          frame={frame}
          scale={reflow ? null : scale}
          phone={phone}
          room={tools.room}
          onSize={(box) => tools.acts.pictured({ box })}
          onWords={(alt) => tools.acts.pictured({ alt })}
          onDelete={tools.acts.takeOut}
          onBack={tools.back}
        />
      </div>
      <input
        ref={chooser}
        type="file"
        accept="image/*"
        multiple
        hidden
        aria-label="Pictures to put in"
        onChange={(event) => {
          const chosen = [...(event.target.files ?? [])];
          event.target.value = "";
          void putIn(chosen);
        }}
      />
      {tools.panel && (
        <WordPanel
          which={tools.panel}
          now={tools.now}
          styles={model.styles ?? []}
          fonts={fonts}
          acts={tools.acts}
          onLink={links.write}
          onPicture={() => chooser.current?.click()}
          onClose={() => tools.toggle()}
        />
      )}
      <Pill
        page={place.page}
        pages={place.pages}
        onFind={finding.open}
        goals={
          headed || place.pages > 1 ? { outline, toHeading, toPage } : undefined
        }
      >
        {both && (
          <Choices
            value={reflow ? "text" : "pages"}
            options={[
              { value: "text", label: "Text" },
              { value: "pages", label: "Pages" },
            ]}
            onChange={(value) => {
              hold();
              turned.current = true;
              keepPages(value === "pages");
              setPaged(value === "pages");
            }}
          />
        )}
        {reflow ? (
          <Zoom zoom={letters} size={size} />
        ) : (
          <Zoom
            zoom={scale}
            size={size}
            usual={fit}
            back={zoom === undefined ? "Show at full size" : "Fit the width"}
            onBack={() => size.to(zoom === undefined ? 1 : fit)}
          />
        )}
      </Pill>
      <WordLink {...links.shown} phone={phone} />
      <RemarkCard
        remarks={remarks}
        people={model.people}
        order={open ? order() : []}
        open={open}
        button={comments}
        onClose={closeRemark}
        onStep={(index) => showRemark(index, true)}
      />
    </div>
  );
}

/** What the view needs to know of a document besides its look. */
function read(model: WordModel) {
  const original = new Map<string, WordRun[]>();
  const homes = new Map<string, string>();
  const blocks = new Map<string, Extract<WordBlock, { type: "p" }>>();
  const locked = new Set<string>();
  let tracked = false;
  const visit = (all: WordBlock[], home?: string) => {
    for (const block of all) {
      if (block.type === "p") {
        blocks.set(block.id, block);
        if (home) homes.set(block.id, home);
        original.set(block.id, normalize(block.runs, block.look, block.id));
        if (block.locked) locked.add(block.id);
        tracked ||= flat(block.runs).some((run) => run.new || run.gone);
      } else
        for (const { name, cell } of cellsOf(block)) visit(cell.blocks, name);
    }
  };
  visit(model.blocks);
  const sections = model.sections ?? [{ page: model.page }];
  const sheet = Math.max(...sections.map(({ page }) => page.width)) * PT;
  return { original, homes, blocks, locked, tracked, sheet };
}

const HEADINGS = `.word-page p:is(${[1, 2, 3].map((level) => `[data-heading="${level}"]`)})`;

/** The headings on some pages: how far down in the contents each is, and what it says. */
function* headingsIn(paper: HTMLElement) {
  for (const element of paper.querySelectorAll<HTMLElement>(HEADINGS)) {
    if (element.dataset.rest !== undefined) continue;
    const said = wholeOf(element).flatMap((piece) => [...piecesOf(piece)]);
    const words = said
      .map(({ node, text }) => (isKept(node) ? saidBy(node) : text))
      .join("")
      .replace(/\s+/g, " ")
      .trim();
    // A whole paragraph that's called a heading isn't one to go to.
    if (!words || words.length > 120) continue;
    const { heading, marker = "" } = element.dataset;
    const sign = marker.replaceAll("\u200e", "").trim();
    const told = [sign, words].filter(Boolean).join(" ");
    yield { element, level: Number(heading), words: told };
  }
}

/** Selects something that's kept among the words when it's pressed: it's one thing. A browser that's
 * asked again goes somewhere else after this, so it's seen to then, unless a key has already gone
 * somewhere else on purpose. */
function pick(at: HTMLElement) {
  const kept = at.closest<HTMLElement>("[data-kept]");
  if (!kept?.parentElement?.isContentEditable) return;
  const choose = () => {
    const box = kept.parentElement;
    if (!box || getSelection()?.isCollapsed === false) return;
    const place = [...box.childNodes].indexOf(kept);
    getSelection()!.setBaseAndExtent(box, place, box, place + 1);
  };
  choose();
  const leave = () => cancelAnimationFrame(coming);
  const coming = requestAnimationFrame(() => {
    removeEventListener("keydown", leave, true);
    choose();
  });
  addEventListener("keydown", leave, { capture: true, once: true });
}

/** The place in the words that's under a point on the screen. */
function spotUnder(x: number, y: number): [Node, number] | null {
  const at = document.caretPositionFromPoint?.(x, y);
  if (at) return [at.offsetNode, at.offset];
  const range = document.caretRangeFromPoint?.(x, y);
  return range && [range.startContainer, range.startOffset];
}

/** What's said of something that's kept: not what was taken out, nor the sign of a note. */
const saidBy = (kept: HTMLElement) =>
  kept.querySelector("del, [data-note]") ? "" : kept.textContent!;

/** Keeps the caret in view: what's typed may have gone on on the next page. Or a paragraph that
 * has changed without one. */
function follow(frame: HTMLElement, where?: Element | null) {
  const rect = where?.isConnected
    ? where.getBoundingClientRect()
    : caretIn(frame);
  if (!rect) return;
  const box = frame.getBoundingClientRect();
  const { top } = rect;
  const bottom = where ? Math.min(rect.bottom, top + 48) : rect.bottom;
  if (bottom > box.bottom - 56) frame.scrollTop += bottom - box.bottom + 96;
  else if (top < box.top + 8) frame.scrollTop += top - box.top - 48;
}

function caretIn(frame: HTMLElement) {
  const range = rangeIn(frame);
  if (!range) return null;
  const { startContainer: at, startOffset: offset } = range;
  // Between two things rather than in words, it's at the one after it.
  const near = at.childNodes[offset] ?? at.lastChild ?? at;
  const element = near instanceof Element ? near : near.parentElement!;
  return range.getClientRects()[0] ?? element.getBoundingClientRect();
}
