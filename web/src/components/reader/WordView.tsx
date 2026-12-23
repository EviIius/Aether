import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Bold,
  Italic,
  Redo2,
  Strikethrough,
  Underline,
  Undo2,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  files,
  type WordBlock,
  type WordModel,
  type WordRun,
} from "@/lib/files";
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

const PT = 4 / 3; // CSS pixels in a point.

/** A Word document as a page, typed into like Word: one editable page, drawn from the
 * document's paragraphs and tables with their look worked out from its styles. Locked
 * paragraphs (fields, pictures, tracked changes) show as they are and can't be typed in. On
 * a phone the page reflows to the screen, as Word's mobile view does. */
export default function WordView({
  ref_,
  model,
  onDirty,
  register,
  marks,
}: EditorProps<WordModel>) {
  const frame = useRef<HTMLDivElement>(null);
  const page = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const reflow = width > 0 && width < 720;
  const pagePx = model.page.width * PT;
  const zoom = reflow ? 1 : Math.min(1, Math.max(0.4, (width - 32) / pagePx));

  const { original, locked, runs } = useMemo(() => {
    const original = new Map<string, WordRun[]>();
    const runs = new Map<string, WordRun[]>();
    const locked = new Set<string>();
    const visit = (blocks: WordBlock[]) => {
      for (const block of blocks) {
        if (block.type === "p") {
          runs.set(block.id, block.runs);
          original.set(block.id, normalize(block.runs));
          if (block.locked) locked.add(block.id);
        } else
          for (const row of block.rows)
            for (const cell of row.cells) visit(cell.blocks);
      }
    };
    visit(model.blocks);
    return { original, locked, runs };
  }, [model]);

  // Known before the page is first shown, so it doesn't open at another size.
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
    const element = page.current;
    if (!element) return;
    const picture = (part: string) => files.picture(ref_, part);
    element.replaceChildren(
      ...model.blocks.map((block) => draw(block, picture)),
    );
    if (drafted)
      markParagraphs(element, drafted, (id) => runs.get(id) ?? [], picture);
  }, [model, ref_, drafted, runs]);
  useKeptPlace(frame, ref_, page);
  useLookedAt(page, marks, width);

  useEffect(() => {
    register({
      save: async () => {
        const element = page.current;
        if (!element) return null;
        const blocks = Array.from(
          element.querySelectorAll<HTMLElement>("p, div.word-p"),
        ).map((paragraph) => ({
          element: paragraph,
          container: paragraph.closest("td") ?? element,
        }));
        const ops = diffParagraphs(blocks, original, locked);
        if (!ops.length) return null;
        return files.edit(ref_, model.version, { ops });
      },
    });
    return () => register(null);
  }, [register, original, locked, model.version, ref_]);

  return (
    <div className="word" data-slot="word-view">
      {!marks && (
        <div className="reader-tools" role="toolbar" aria-label="Formatting">
          {(
            [
              ["Bold", "bold", Bold],
              ["Italic", "italic", Italic],
              ["Underline", "underline", Underline],
              ["Strikethrough", "strikeThrough", Strikethrough],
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
          <span className="reader-tools-gap" />
          <IconButton
            label="Undo"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => document.execCommand("undo")}
          >
            <Undo2 />
          </IconButton>
          <IconButton
            label="Redo"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => document.execCommand("redo")}
          >
            <Redo2 />
          </IconButton>
        </div>
      )}
      <div
        ref={frame}
        className="word-frame"
        data-reflow={reflow || undefined}
        // With nothing to type in, the arrow keys still scroll it.
        tabIndex={marks ? 0 : undefined}
      >
        <div
          className="word-sheet"
          style={
            reflow
              ? {
                  fontFamily: fontStack(model.base.font),
                  fontSize: `${model.base.size}pt`,
                }
              : {
                  width: pagePx,
                  minHeight: model.page.height * PT,
                  padding: `${model.page.top * PT}px ${model.page.right * PT}px ${model.page.bottom * PT}px ${model.page.left * PT}px`,
                  fontFamily: fontStack(model.base.font),
                  fontSize: `${model.base.size}pt`,
                  zoom,
                }
          }
        >
          <div
            ref={page}
            className="word-page"
            contentEditable={!marks}
            suppressContentEditableWarning
            {...(marks
              ? {
                  role: "document",
                  "aria-label": `${model.file.name} with the changes`,
                }
              : {
                  role: "textbox",
                  "aria-multiline": true,
                  "aria-label": `${model.file.name}, editable`,
                })}
            spellCheck={!marks}
            onInput={() => onDirty(true)}
            onPaste={(event) => {
              plainPaste(event);
              onDirty(true);
            }}
            onKeyDown={(event) => {
              const key = event.key.toLowerCase();
              if (!(event.metaKey || event.ctrlKey)) return;
              if (key === "b" || key === "i" || key === "u") {
                event.preventDefault();
                mark(
                  key === "b" ? "bold" : key === "i" ? "italic" : "underline",
                );
                onDirty(true);
              }
            }}
          />
        </div>
      </div>
    </div>
  );
}

function draw(
  block: WordBlock,
  picture: (part: string) => string,
): HTMLElement {
  if (block.type === "table") {
    const table = document.createElement("table");
    table.className = "word-table";
    // Its columns share the width as they do in Word, as far as their words allow.
    const whole = block.widths.reduce((sum, width) => sum + width, 0);
    if (whole > 0) {
      const columns = document.createElement("colgroup");
      for (const width of block.widths) {
        const column = document.createElement("col");
        column.style.width = `${(width / whole) * 100}%`;
        columns.append(column);
      }
      table.append(columns);
    }
    const body = document.createElement("tbody");
    for (const row of block.rows) {
      const tr = document.createElement("tr");
      for (const cell of row.cells) {
        if (cell.merged) continue;
        const td = document.createElement(row.header ? "th" : "td");
        if (cell.span > 1) td.colSpan = cell.span;
        if (cell.fill) td.style.background = cell.fill;
        td.append(...cell.blocks.map((inner) => draw(inner, picture)));
        tr.append(td);
      }
      body.append(tr);
    }
    table.append(body);
    return table;
  }
  const p = document.createElement("p");
  p.dataset.id = block.id;
  if (block.heading) p.dataset.heading = String(block.heading);
  if (block.marker) {
    p.dataset.marker = block.marker;
    p.style.setProperty("--level", String(block.level));
  }
  if (block.locked) {
    p.contentEditable = "false";
    p.dataset.locked = "yes";
    p.title = "Aether can't change this part: edit it in Word.";
  }
  const style = p.style;
  if (block.align) style.textAlign = block.align;
  style.marginTop = `${block.before}pt`;
  style.marginBottom = `${block.after}pt`;
  style.lineHeight = String(Math.max(1, block.line * 1.15));
  if (block.left) style.paddingLeft = `${block.left}pt`;
  if (block.first) style.textIndent = `${block.first}pt`;
  if (block.look.size) style.fontSize = `${block.look.size}pt`;
  if (block.look.font) style.fontFamily = fontStack(block.look.font);
  if (block.look.color) style.color = block.look.color;
  if (block.look.b) style.fontWeight = "700";
  if (block.look.i) style.fontStyle = "italic";
  p.append(drawRuns(block.runs, picture));
  if (!p.childNodes.length) p.append(document.createElement("br"));
  return p;
}
