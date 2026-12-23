import { useEffect, useRef, useState } from "react";
import {
  Highlighter,
  Minus,
  MousePointer2,
  PenLine,
  Plus,
  Type,
} from "lucide-react";
import * as pdfjs from "pdfjs-dist";
import {
  EventBus,
  PDFLinkService,
  PDFViewer,
} from "pdfjs-dist/web/pdf_viewer.mjs";
import "pdfjs-dist/web/pdf_viewer.css";
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { IconButton } from "@/components/app/IconButton";
import { files } from "@/lib/files";
import { spaceLines } from "@/lib/pdfForm";
import type { EditorProps } from "./views";

pdfjs.GlobalWorkerOptions.workerSrc = worker;

const MODES = [
  ["Select and fill in", pdfjs.AnnotationEditorType.NONE, MousePointer2],
  ["Highlight", pdfjs.AnnotationEditorType.HIGHLIGHT, Highlighter],
  ["Add text", pdfjs.AnnotationEditorType.FREETEXT, Type],
  ["Draw", pdfjs.AnnotationEditorType.INK, PenLine],
] as const;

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
  const viewer = useRef<PDFViewer | null>(null);
  const document_ = useRef<pdfjs.PDFDocumentProxy | null>(null);
  const [mode, setMode] = useState<number>(pdfjs.AnnotationEditorType.NONE);
  const [page, setPage] = useState({ at: 1, of: 0 });
  const [failed, setFailed] = useState("");

  useEffect(() => {
    const container = stage.current;
    const inner = holder.current;
    if (!container || !inner) return;
    let cancelled = false;
    const eventBus = new EventBus();
    const links = new PDFLinkService({ eventBus, externalLinkTarget: 2 });
    const view = new PDFViewer({
      container,
      viewer: inner,
      eventBus,
      linkService: links,
      annotationMode: pdfjs.AnnotationMode.ENABLE_FORMS,
      annotationEditorMode: pdfjs.AnnotationEditorType.NONE,
      removePageBorders: false,
    });
    links.setViewer(view);
    viewer.current = view;
    eventBus.on("pagesinit", () => {
      view.currentScaleValue = "page-width";
    });
    eventBus.on("pagechanging", (event: { pageNumber: number }) =>
      setPage((old) => ({ ...old, at: event.pageNumber })),
    );
    eventBus.on(
      "annotationlayerrendered",
      (event: { source: { div?: HTMLElement } }) => {
        if (event.source.div) spaceLines(event.source.div);
      },
    );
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
        document_.current = pdf;
        // pdf.js calls this when a field is filled or a mark is added (typed as null).
        (
          pdf.annotationStorage as unknown as { onSetModified: () => void }
        ).onSetModified = () => onDirty(true);
        view.setDocument(pdf);
        links.setDocument(pdf);
        setPage({ at: 1, of: pdf.numPages });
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
      if (view.pdfDocument && view.currentScaleValue === "page-width")
        view.currentScaleValue = "page-width";
    });
    resize.observe(container);
    return () => {
      cancelled = true;
      resize.disconnect();
      void task.destroy();
      viewer.current = null;
      document_.current = null;
    };
  }, [ref_, info.version, onDirty]);

  useEffect(() => {
    register({
      save: async () => {
        const pdf = document_.current;
        if (!pdf) return null;
        const data = await pdf.saveDocument();
        return files.put(ref_, info.version, data);
      },
    });
    return () => register(null);
  }, [register, ref_, info.version]);

  const choose = (next: number) => {
    const view = viewer.current;
    if (!view) return;
    view.annotationEditorMode = { mode: next };
    setMode(next);
  };
  const zoom = (factor: number) => {
    const view = viewer.current;
    if (!view) return;
    view.currentScale = Math.min(4, Math.max(0.3, view.currentScale * factor));
  };

  return (
    <div className="pdf" data-slot="pdf-view">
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
        <IconButton label="Smaller" onClick={() => zoom(1 / 1.2)}>
          <Minus />
        </IconButton>
        <IconButton label="Larger" onClick={() => zoom(1.2)}>
          <Plus />
        </IconButton>
        <span className="text-xs tabular-nums text-fg-3" aria-live="polite">
          {page.of ? `${page.at} / ${page.of}` : ""}
        </span>
      </div>
      {failed ? (
        <p className="p-5 text-sm text-fg-2" role="alert">
          {failed}
        </p>
      ) : (
        <div className="pdf-frame">
          <div ref={stage} className="pdf-stage">
            <div ref={holder} className="pdfViewer" />
          </div>
        </div>
      )}
    </div>
  );
}
