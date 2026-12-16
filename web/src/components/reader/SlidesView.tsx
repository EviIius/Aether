import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Bold, Italic, Underline } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  files,
  type SlideParagraph,
  type SlideShape,
  type SlidesModel,
  type WordRun,
} from "@/lib/files";
import type { EditorProps } from "./Reader";
import {
  diffParagraphs,
  drawRuns,
  fontStack,
  mark,
  normalize,
  plainPaste,
} from "./paragraphs";

const PT = 4 / 3;

/** A PowerPoint deck, slide under slide, each drawn as PowerPoint lays it out (text boxes,
 * pictures, fills) and scaled to the space. Click into a text box and type; bold, italic and
 * underline from the bar or the keyboard. Speaker notes show under each slide. */
export default function SlidesView({
  model,
  ref_,
  onDirty,
  register,
}: EditorProps<SlidesModel>) {
  const frame = useRef<HTMLDivElement>(null);
  const deck = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const slidePx = model.size.width * PT;
  const zoom = width ? Math.max(0.2, (width - 24) / slidePx) : 0.5;

  const { original, locked } = useMemo(() => {
    const original = new Map<string, WordRun[]>();
    const locked = new Set<string>();
    for (const slide of model.slides)
      for (const shape of slide.shapes)
        for (const paragraph of shape.paragraphs ?? []) {
          original.set(paragraph.id, normalize(paragraph.runs));
          if (paragraph.locked) locked.add(paragraph.id);
        }
    return { original, locked };
  }, [model]);

  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    setWidth(element.clientWidth);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    const element = deck.current;
    if (!element) return;
    const picture = (part: string) => files.picture(ref_, part);
    element.replaceChildren(
      ...model.slides.map((slide) => {
        const figure = document.createElement("figure");
        figure.className = "slide";
        const surface = document.createElement("div");
        surface.className = "slide-surface";
        surface.style.width = `${slidePx}px`;
        surface.style.height = `${model.size.height * PT}px`;
        surface.style.background = slide.background;
        surface.setAttribute("aria-label", `Slide ${slide.index + 1}`);
        for (const shape of slide.shapes)
          surface.append(drawShape(shape, picture));
        const caption = document.createElement("figcaption");
        caption.className = "slide-caption";
        caption.textContent = `${slide.index + 1}${slide.notes ? ` · ${slide.notes}` : ""}`;
        figure.append(surface, caption);
        return figure;
      }),
    );
  }, [model, ref_, slidePx]);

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
        <span className="ml-auto text-xs text-fg-3">
          {model.slides.length} slide{model.slides.length === 1 ? "" : "s"}
        </span>
      </div>
      <div ref={frame} className="slides-frame">
        <div
          ref={deck}
          className="slides-deck"
          style={{ zoom }}
          onInput={() => onDirty(true)}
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
  if (paragraphs.some((paragraph) => !paragraph.locked)) {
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
