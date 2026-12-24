import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Highlighter,
  MousePointer2,
  PenLine,
  Redo2,
  Type,
  Undo2,
} from "lucide-react";
import * as pdfjs from "pdfjs-dist";
import {
  EventBus,
  FindState,
  PDFFindController,
  PDFLinkService,
  PDFViewer,
} from "pdfjs-dist/web/pdf_viewer.mjs";
import "pdfjs-dist/web/pdf_viewer.css";
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { IconButton } from "@/components/app/IconButton";
import { files, readerState } from "@/lib/files";
import { spaceLines } from "@/lib/pdfForm";
import type { Finder } from "./find";
import { useFind } from "./FindBar";
import { Pill, type Heading } from "./Pill";
import type { EditorProps } from "./views";
import { near, useSize, Zoom } from "./zoom";

pdfjs.GlobalWorkerOptions.workerSrc = worker;

const MODES = [
  ["Select and fill in", pdfjs.AnnotationEditorType.NONE, MousePointer2],
  ["Highlight", pdfjs.AnnotationEditorType.HIGHLIGHT, Highlighter],
  ["Add text", pdfjs.AnnotationEditorType.FREETEXT, Type],
  ["Draw", pdfjs.AnnotationEditorType.INK, PenLine],
] as const;

/** So long after a line another one still belongs to it. */
const DRAWN = 900;

/** What's being drawn goes on being that. */
const stay = (event: React.MouseEvent) => event.preventDefault();

type Open = {
  view: PDFViewer;
  bus: EventBus;
  links: PDFLinkService;
  pdf?: pdfjs.PDFDocumentProxy;
};
type Entry = Heading & { page?: number; dest: string | unknown[] };

/** A page as wide as there's room for, and not much larger than it is on paper. */
function widthOf({ view }: Open) {
  const page = view.getPageView(view.currentPageNumber - 1) as
    { width: number; scale: number } | undefined;
  const { clientWidth } = view.container;
  if (!page || !clientWidth) return 1;
  const room = clientWidth - (clientWidth < 720 ? 16 : 40);
  return Math.min(1.25, (room * page.scale) / page.width);
}

/** A PDF in Mozilla's pdf.js, the engine Firefox reads PDFs with: crisp pages at any size,
 * text to select and copy, form fields to fill in, and highlights, text and drawings to add.
 * Saving writes them into the PDF itself (the original stays as it was). */
export default function PdfView({
  ref_,
  info,
  onDirty,
  register,
}: EditorProps<null>) {
  const stage = useRef<HTMLDivElement>(null);
  const holder = useRef<HTMLDivElement>(null);
  const open = useRef<Open | null>(null);
  const [mode, setMode] = useState<number>(pdfjs.AnnotationEditorType.NONE);
  const [page, setPage] = useState({ at: 1, of: 0 });
  const [scale, setScale] = useState(1);
  const [{ fit, narrow }, setRoom] = useState({ fit: 1, narrow: false });
  /** As wide as there's room for, whatever that comes to be. */
  const fitted = useRef(true);
  const [contents, setContents] = useState<Entry[]>([]);
  const [steps, setSteps] = useState({ undo: false, redo: false });
  const [failed, setFailed] = useState("");

  const finder = useMemo((): Finder => {
    let wanted = "";
    const ask = (more: object) =>
      open.current?.bus.dispatch("find", {
        source: null,
        type: "",
        query: wanted,
        caseSensitive: false,
        entireWord: false,
        highlightAll: true,
        findPrevious: false,
        matchDiacritics: false,
        ...more,
      });
    return {
      // How many there are is told as the pages are looked through (below).
      look: (words) => {
        wanted = words;
        ask({});
      },
      show: (_at, by) => {
        if (by) ask({ type: "again", findPrevious: by < 0 });
      },
      leave: () => open.current?.bus.dispatch("findbarclose", { source: null }),
    };
  }, []);
  const finding = useFind(finder);
  const { tell } = finding;

  useEffect(() => {
    const container = stage.current;
    const inner = holder.current;
    if (!container || !inner) return;
    let cancelled = false;
    const bus = new EventBus();
    const links = new PDFLinkService({
      eventBus: bus,
      externalLinkTarget: 2,
      // Going to a heading doesn't change how large the page is.
      ignoreDestinationZoom: true,
    });
    const view = new PDFViewer({
      container,
      viewer: inner,
      eventBus: bus,
      linkService: links,
      findController: new PDFFindController({
        eventBus: bus,
        linkService: links,
        delay: 0,
      }),
      annotationMode: pdfjs.AnnotationMode.ENABLE_FORMS,
      annotationEditorMode: pdfjs.AnnotationEditorType.NONE,
      removePageBorders: false,
    });
    links.setViewer(view);
    const here: Open = { view, bus, links };
    open.current = here;
    const refit = () => {
      const wide = widthOf(here);
      setRoom({ fit: wide, narrow: container.clientWidth < 720 });
      if (fitted.current) view.currentScale = wide;
    };
    bus.on("pagesinit", () => {
      // Drawn anew after a save, it's looked at as before.
      const [place, look] = [readerState.place, readerState.look];
      const zoom = look?.ref === ref_ ? look.zoom : undefined;
      fitted.current = zoom === undefined;
      refit();
      if (zoom !== undefined) view.currentScale = zoom;
      const known = place?.ref === ref_ ? place : null;
      container.scrollTop = known?.top ?? 0;
      container.scrollLeft = known?.left ?? 0;
    });
    bus.on("scalechanging", (event: { scale: number }) => {
      setScale(event.scale);
      readerState.look = {
        ref: ref_,
        zoom: fitted.current ? undefined : event.scale,
      };
    });
    bus.on("pagechanging", (event: { pageNumber: number }) =>
      setPage((old) => ({ ...old, at: event.pageNumber })),
    );
    bus.on(
      "annotationlayerrendered",
      (event: { source: { div?: HTMLElement } }) => {
        if (event.source.div) spaceLines(event.source.div);
      },
    );
    bus.on(
      "editingstateschanged",
      ({
        details,
      }: {
        details: {
          hasSomethingToUndo?: boolean;
          hasSomethingToRedo?: boolean;
        };
      }) =>
        setSteps({
          undo: !!details.hasSomethingToUndo,
          redo: !!details.hasSomethingToRedo,
        }),
    );
    type Counted = { matchesCount: { current: number; total: number } };
    const count = ({ matchesCount: { current, total } }: Counted) => {
      if (total) tell({ at: current - 1, all: total });
    };
    bus.on("updatefindmatchescount", count);
    bus.on("updatefindcontrolstate", (event: Counted & { state: number }) => {
      if (event.state === FindState.NOT_FOUND) tell({ at: -1, all: 0 });
      else count(event);
    });
    const task = pdfjs.getDocument({
      url: files.content(ref_, info.version),
      standardFontDataUrl: "/pdfjs/standard_fonts/",
      wasmUrl: "/pdfjs/wasm/",
      useWasm: false,
      enableXfa: false,
    });
    task.promise.then(
      (pdf) => {
        if (cancelled) return;
        here.pdf = pdf;
        // pdf.js calls this when a field is filled or a mark is added (typed as null).
        (
          pdf.annotationStorage as unknown as { onSetModified: () => void }
        ).onSetModified = () => onDirty(true);
        view.setDocument(pdf);
        links.setDocument(pdf);
        setPage({ at: 1, of: pdf.numPages });
        void contentsOf(pdf).then((found) => !cancelled && setContents(found));
      },
      (problem: unknown) => {
        if (!cancelled)
          setFailed(
            problem instanceof Error && /password/i.test(problem.message)
              ? "This PDF is password-protected."
              : "This PDF couldn't be opened.",
          );
      },
    );
    const resize = new ResizeObserver(() => {
      if (view.pdfDocument && view.getPageView(0)) refit();
    });
    resize.observe(container);
    const keep = () => {
      if (view.pagesCount)
        readerState.place = {
          ref: ref_,
          top: container.scrollTop,
          left: container.scrollLeft,
        };
    };
    container.addEventListener("scroll", keep, { passive: true });
    return () => {
      cancelled = true;
      resize.disconnect();
      container.removeEventListener("scroll", keep);
      void task.destroy();
      open.current = null;
    };
  }, [ref_, info.version, onDirty, tell]);

  // Lines are pdf.js's own until one goes elsewhere: they'd not be saved, nor taken back. So
  // after a moment without another line, those there are belong to the file.
  const drawing = mode === pdfjs.AnnotationEditorType.INK;
  const finish = useCallback(() => {
    if (document.activeElement?.closest(".annotationEditorLayer"))
      stage.current?.focus({ preventScroll: true });
  }, []);
  useEffect(() => {
    register({
      save: async ({ version }) => {
        const pdf = open.current?.pdf;
        if (!pdf) return null;
        finish();
        const data = await pdf.saveDocument();
        return files.put(ref_, version, data);
      },
    });
    return () => register(null);
  }, [register, ref_, info.version, finish]);

  const size = useSize(
    stage,
    scale,
    (value, [x, y]) => {
      const here = open.current;
      if (!here?.pdf) return;
      const { view } = here;
      fitted.current = near(value, widthOf(here));
      if (fitted.current) view.currentScale = widthOf(here);
      else
        view.updateScale({
          scaleFactor: value / view.currentScale,
          origin: [x, y],
          // Drawn crisp once it stays as large.
          drawingDelay: 250,
        });
    },
    null,
    { least: Math.min(0.25, fit), most: 4, rest: narrow ? fit : 0 },
  );
  const choose = (next: number) => {
    const view = open.current?.view;
    if (!view?.pdfDocument) return;
    view.annotationEditorMode = { mode: next };
    setMode(next);
  };
  const turn = (name: "undo" | "redo") =>
    open.current?.bus.dispatch("editingaction", { source: null, name });
  const marking = mode !== pdfjs.AnnotationEditorType.NONE;

  useEffect(() => {
    const element = stage.current;
    if (!element || !drawing) return;
    let pause = 0;
    let begun = false;
    const down = (event: PointerEvent) => {
      clearTimeout(pause);
      begun = !!(event.target as Element).closest(".annotationEditorLayer");
    };
    const up = () => {
      if (!begun) return;
      begun = false;
      onDirty(true);
      clearTimeout(pause);
      pause = window.setTimeout(finish, DRAWN);
    };
    element.addEventListener("pointerdown", down, true);
    addEventListener("pointerup", up);
    return () => {
      clearTimeout(pause);
      element.removeEventListener("pointerdown", down, true);
      removeEventListener("pointerup", up);
    };
  }, [drawing, finish, onDirty]);

  return (
    <div className="pdf" data-slot="pdf-view">
      {finding.bar}
      {!finding.bar && (
        <div className="reader-tools" role="toolbar" aria-label="PDF tools">
          {MODES.map(([label, value, Icon]) => (
            <IconButton
              key={value}
              label={label}
              aria-pressed={mode === value}
              onClick={() => choose(value)}
            >
              <Icon />
            </IconButton>
          ))}
          <span className="reader-tools-gap" />
          {(marking || steps.undo || steps.redo) && (
            <>
              <IconButton
                label="Undo"
                disabled={!steps.undo}
                onMouseDown={stay}
                onClick={() => turn("undo")}
              >
                <Undo2 />
              </IconButton>
              <IconButton
                label="Redo"
                disabled={!steps.redo}
                onMouseDown={stay}
                onClick={() => turn("redo")}
              >
                <Redo2 />
              </IconButton>
            </>
          )}
        </div>
      )}
      {failed ? (
        <p className="p-5 text-sm text-fg-2" role="alert">
          {failed}
        </p>
      ) : (
        <div className="pdf-frame">
          <div
            ref={stage}
            className="pdf-stage"
            tabIndex={-1}
            // Also what's typed into a text that's only just been put there.
            onInput={() => onDirty(true)}
          >
            <div ref={holder} className="pdfViewer" />
          </div>
          {page.of > 0 && (
            <Pill
              page={page.at}
              pages={page.of}
              onFind={finding.open}
              goals={
                page.of > 1 || contents.length
                  ? {
                      outline: () => ({
                        headings: contents,
                        here: contents
                          .filter((one) => (one.page ?? Infinity) <= page.at)
                          .at(-1)?.id,
                      }),
                      toHeading: (id) => {
                        const one = contents.find((entry) => entry.id === id);
                        if (one)
                          void open.current?.links.goToDestination(one.dest);
                      },
                      toPage: (number) => {
                        const view = open.current?.view;
                        if (view) view.currentPageNumber = number;
                      },
                    }
                  : undefined
              }
            >
              <Zoom
                zoom={scale}
                size={size}
                usual={fit}
                back={near(scale, fit) ? "Show at full size" : "Fit the width"}
                onBack={() => size.to(near(scale, fit) ? 1 : fit)}
              />
            </Pill>
          )}
        </div>
      )}
    </div>
  );
}

/** The contents a PDF brings with it, up to three deep, each with its page. */
async function contentsOf(pdf: pdfjs.PDFDocumentProxy): Promise<Entry[]> {
  type Item = { title: string; dest: string | unknown[] | null; items: Item[] };
  const entries: Entry[] = [];
  const add = (items: Item[], level: number) => {
    for (const { title, dest, items: inside } of items) {
      const words = title.replace(/\s+/g, " ").trim();
      if (dest && words && entries.length < 600)
        entries.push({ id: String(entries.length), level, words, dest });
      if (level < 3) add(inside, level + 1);
    }
  };
  // One that leads nowhere has no number beside it.
  const paged = async (entry: Entry) => {
    const { dest } = entry;
    const [at] =
      (typeof dest === "string" ? await pdf.getDestination(dest) : dest) ?? [];
    type Page = Parameters<typeof pdf.getPageIndex>[0];
    if (typeof at === "number") entry.page = at + 1;
    else if (at) entry.page = (await pdf.getPageIndex(at as Page)) + 1;
  };
  const outline = await pdf.getOutline().catch(() => null);
  add((outline ?? []) as Item[], 1);
  await Promise.allSettled(entries.map(paged));
  return entries;
}
