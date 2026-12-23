import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Bold,
  Italic,
  Plus,
  Trash2,
  Underline,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  files,
  type SlideOp,
  type SlideParagraph,
  type SlideShape,
  type SlidesModel,
  type WordRun,
} from "@/lib/files";
import { ask } from "@/lib/ask";
import type { EditorProps } from "./views";
import {
  diffParagraphs,
  drawRuns,
  fontStack,
  mark,
  normalize,
  plainPaste,
} from "./paragraphs";
import { markParagraphs, useLookedAt } from "./marks";
import { useKeptPlace } from "./place";

const PT = 4 / 3;
/** The slide to show after the deck reloads (a slide just added or moved). */
let showNext: number | null = null;
const PROMPTS: Record<string, string> = {
  title: "Click to add title",
  ctrTitle: "Click to add title",
  subTitle: "Click to add subtitle",
  body: "Click to add text",
};

/** A PowerPoint deck, slide under slide, each drawn as PowerPoint lays it out (text boxes,
 * pictures, fills) and scaled to the space. Click into a text box and type; bold, italic and
 * underline from the bar or the keyboard. Speaker notes show under each slide. */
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
  const slidePx = model.size.width * PT;
  const zoom = width ? Math.max(0.2, (width - 24) / slidePx) : 0.5;

  const { original, locked, runs } = useMemo(() => {
    const original = new Map<string, WordRun[]>();
    const runs = new Map<string, WordRun[]>();
    const locked = new Set<string>();
    for (const slide of model.slides)
      for (const shape of slide.shapes)
        for (const paragraph of shape.paragraphs ?? []) {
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
        const surface = document.createElement("div");
        surface.className = "slide-surface";
        surface.style.width = `${slidePx}px`;
        surface.style.height = `${model.size.height * PT}px`;
        surface.style.background = slide.background;
        surface.setAttribute("aria-label", `Slide ${slide.index + 1}`);
        for (const shape of slide.shapes)
          surface.append(drawShape(shape, picture, !drafted));
        const caption = document.createElement("figcaption");
        caption.className = "slide-caption";
        caption.textContent = `${slide.index + 1}${slide.notes ? ` · ${slide.notes}` : ""}`;
        figure.append(surface, caption);
        return figure;
      }),
    );
    if (drafted)
      markParagraphs(element, drafted, (id) => runs.get(id) ?? [], picture);
    if (showNext !== null) {
      const target = element.querySelector(`[data-index="${showNext}"]`);
      showNext = null;
      // The scroll this causes isn't the person choosing another slide.
      settling.current = performance.now() + 400;
      target?.scrollIntoView({ block: "center" });
    }
  }, [model, ref_, slidePx, drafted, runs]);
  useKeptPlace(frame, ref_, deck);
  useLookedAt(deck, marks, width);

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

  const restructure = async (op: SlideOp, next: number) => {
    setBusy(true);
    showNext = next;
    const done = await change({ ops: [op] });
    if (!done) showNext = null;
    setBusy(false);
  };

  useEffect(() => {
    register({
      save: async () => {
        const element = deck.current;
        if (!element) return null;
        const blocks = Array.from(
          element.querySelectorAll<HTMLElement>(".slide-text p"),
        ).map((paragraph) => ({
          element: paragraph,
          container: paragraph.closest(".slide-text") ?? element,
        }));
        const ops = diffParagraphs(blocks, original, locked);
        if (!ops.length) return null;
        return files.edit(ref_, model.version, { ops });
      },
    });
    return () => register(null);
  }, [register, original, locked, ref_, model.version]);

  return (
    <div className="slides" data-slot="slides-view">
      {!marks && (
        <div className="reader-tools" role="toolbar" aria-label="Formatting">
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
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                mark(command);
                onDirty(true);
              }}
            >
              <Icon />
            </IconButton>
          ))}
          {info.editable && (
            <>
              <span className="reader-tools-rule" aria-hidden />
              <IconButton
                label={`New slide after slide ${current + 1}`}
                disabled={busy}
                onClick={() =>
                  void restructure(
                    { op: "add_slide", after: current },
                    current + 1,
                  )
                }
              >
                <Plus />
              </IconButton>
              <IconButton
                label={`Move slide ${current + 1} up`}
                disabled={busy || current === 0}
                onClick={() =>
                  void restructure(
                    { op: "move_slide", slide: current, to: current - 1 },
                    current - 1,
                  )
                }
              >
                <ArrowUp />
              </IconButton>
              <IconButton
                label={`Move slide ${current + 1} down`}
                disabled={busy || current >= count - 1}
                onClick={() =>
                  void restructure(
                    { op: "move_slide", slide: current, to: current + 1 },
                    current + 1,
                  )
                }
              >
                <ArrowDown />
              </IconButton>
              <IconButton
                label={`Delete slide ${current + 1}`}
                disabled={busy || count <= 1}
                onClick={async () => {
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
                <Trash2 />
              </IconButton>
            </>
          )}
          <span className="ml-auto text-xs whitespace-nowrap text-fg-3 tabular-nums">
            {current + 1} / {count}
          </span>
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
          style={{ zoom }}
          onFocus={(event) => {
            const figure = (event.target as HTMLElement).closest<HTMLElement>(
              ".slide",
            );
            if (figure) setCurrent(Number(figure.dataset.index));
          }}
          onInput={(event) => {
            const box = (event.target as HTMLElement).closest<HTMLElement>(
              ".slide-text",
            );
            if (box)
              box.toggleAttribute("data-empty", !box.textContent?.trim());
            onDirty(true);
          }}
          onPaste={(event) => {
            plainPaste(event);
            onDirty(true);
          }}
        />
      </div>
    </div>
  );
}

function drawShape(
  shape: SlideShape,
  picture: (part: string) => string,
  editable: boolean,
): HTMLElement {
  const box = document.createElement("div");
  box.className = `slide-shape slide-${shape.type}`;
  const style = box.style;
  style.left = `${shape.x * PT}px`;
  style.top = `${shape.y * PT}px`;
  style.width = `${shape.w * PT}px`;
  style.height = `${shape.h * PT}px`;
  if (shape.rotate) style.transform = `rotate(${shape.rotate}deg)`;
  if (shape.fill) style.background = shape.fill;
  if (shape.border) style.outline = `1px solid ${shape.border}`;
  if (shape.type === "picture") {
    if (shape.image) {
      const img = document.createElement("img");
      img.src = picture(shape.image);
      img.alt = "";
      img.draggable = false;
      box.append(img);
    }
    return box;
  }
  if (shape.type === "other") {
    box.dataset.label = shape.label ?? "";
    return box;
  }
  box.classList.add("slide-text");
  box.dataset.anchor = shape.anchor ?? "top";
  const paragraphs = shape.paragraphs ?? [];
  const prompt = PROMPTS[shape.placeholder ?? ""];
  if (prompt) {
    box.dataset.prompt = prompt;
    if (
      paragraphs.every((paragraph) => !paragraph.runs.some((run) => run.text))
    )
      box.toggleAttribute("data-empty", true);
    box.style.fontSize = `${paragraphs[0]?.size ?? 18}pt`;
    if (paragraphs[0]?.bullet) box.toggleAttribute("data-bulleted", true);
    box.style.textAlign = paragraphs[0]?.align ?? "left";
  }
  if (editable && paragraphs.some((paragraph) => !paragraph.locked)) {
    box.contentEditable = "true";
    box.spellcheck = true;
    box.setAttribute("role", "textbox");
    box.setAttribute("aria-multiline", "true");
    box.setAttribute(
      "aria-label",
      shape.placeholder === "title" ? "Slide title" : "Text box",
    );
  }
  for (const paragraph of paragraphs)
    box.append(drawParagraph(paragraph, picture));
  return box;
}

function drawParagraph(
  paragraph: SlideParagraph,
  picture: (part: string) => string,
) {
  const p = document.createElement("p");
  p.dataset.id = paragraph.id;
  if (paragraph.locked) {
    p.contentEditable = "false";
    p.dataset.locked = "yes";
  }
  if (paragraph.bullet)
    p.dataset.bullet = paragraph.bullet === "#" ? "•" : paragraph.bullet;
  p.style.textAlign = paragraph.align;
  p.style.fontSize = `${paragraph.size}pt`;
  p.style.marginLeft = `${paragraph.level * 24}pt`;
  const runs = paragraph.runs.map((run) => ({
    ...run,
    font: run.font ? run.font : undefined,
  }));
  p.append(drawRuns(runs, picture));
  if (!p.childNodes.length) p.append(document.createElement("br"));
  if (runs[0]?.font) p.style.fontFamily = fontStack(runs[0].font);
  return p;
}
