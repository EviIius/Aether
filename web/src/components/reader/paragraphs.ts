import type { Look, ParagraphOp, WordRun } from "@/lib/files";

/** Editing paragraphs in place (Word pages and slide text boxes): the reader draws the
 * paragraphs as plain DOM inside one contenteditable, the browser does the typing, Enter,
 * Backspace, selection and undo, and on save the paragraphs are read back and compared with
 * what was opened, giving set, insert and delete operations by paragraph id. */

const FONTS: Record<string, string> = {
  calibri: "Calibri, Carlito, 'Like Calibri', system-ui, sans-serif",
  "calibri light":
    "'Calibri Light', Calibri, Carlito, 'Like Calibri', system-ui, sans-serif",
  candara: "Candara, Calibri, Carlito, 'Like Calibri', system-ui, sans-serif",
  corbel: "Corbel, Calibri, Carlito, 'Like Calibri', system-ui, sans-serif",
  cambria: "Cambria, Caladea, Georgia, serif",
  arial: "Arial, Helvetica, sans-serif",
  "arial narrow": "'Arial Narrow', 'Helvetica Neue', Arial, sans-serif",
  helvetica: "Helvetica, Arial, sans-serif",
  "segoe ui": "'Segoe UI', 'Like Aptos', system-ui, sans-serif",
  "times new roman": "'Times New Roman', Times, serif",
  georgia: "Georgia, serif",
  garamond: "Garamond, 'EB Garamond', Georgia, serif",
  aptos: "Aptos, 'Like Aptos', system-ui, sans-serif",
  "aptos display":
    "'Aptos Display', Aptos, 'Like Aptos', system-ui, sans-serif",
  "courier new": "'Courier New', ui-monospace, monospace",
  consolas: "Consolas, ui-monospace, monospace",
  // What Office has and an iPhone doesn't, and what comes nearest there.
  "century gothic": "'Century Gothic', 'Avenir Next', Futura, sans-serif",
  "tw cen mt": "'Tw Cen MT', Futura, 'Avenir Next', sans-serif",
  "gill sans mt": "'Gill Sans MT', 'Gill Sans', sans-serif",
  "franklin gothic book":
    "'Franklin Gothic Book', 'Helvetica Neue', sans-serif",
  "franklin gothic medium":
    "'Franklin Gothic Medium', 'Helvetica Neue', sans-serif",
  "trebuchet ms": "'Trebuchet MS', sans-serif",
  tahoma: "Tahoma, Verdana, sans-serif",
  verdana: "Verdana, sans-serif",
  "lucida sans unicode": "'Lucida Sans Unicode', 'Lucida Grande', sans-serif",
  "palatino linotype": "'Palatino Linotype', Palatino, serif",
  "book antiqua": "'Book Antiqua', Palatino, serif",
  constantia: "Constantia, Georgia, serif",
  "bookman old style": "'Bookman Old Style', Bookman, Georgia, serif",
  "century schoolbook": "'Century Schoolbook', Georgia, serif",
  "goudy old style": "'Goudy Old Style', 'Hoefler Text', Georgia, serif",
  rockwell: "Rockwell, 'American Typewriter', Georgia, serif",
  perpetua: "Perpetua, 'Hoefler Text', Georgia, serif",
};

const SERIF = /roman|serif|garamond|baskerville|bodoni|caslon|didot|palatino/i;

export function fontStack(name?: string) {
  if (!name) return "";
  return (
    FONTS[name.toLowerCase()] ??
    `'${name.replace(/'/g, "")}', ${SERIF.test(name) ? "serif" : "system-ui, sans-serif"}`
  );
}

/** A run's look as CSS (bold, italic and the lines are elements of their own). */
function styleOf(look: Look, scale = 1) {
  const css: string[] = [];
  if (look.color) css.push(`color:${look.color}`);
  if (look.size) css.push(`font-size:${(look.size * scale).toFixed(2)}pt`);
  if (look.font) css.push(`font-family:${fontStack(look.font)}`);
  if (look.hl) css.push(`background:${look.hl}`);
  // Not bold among bold ones, as in a table's heading.
  if (look.b === false) css.push("font-weight:400");
  if (look.i === false) css.push("font-style:normal");
  if (look.caps === "all") css.push("text-transform:uppercase");
  if (look.caps === "small") css.push("font-variant-caps:small-caps");
  if (look.spacing) css.push(`letter-spacing:${look.spacing}pt`);
  return css.join(";");
}

/** Runs as DOM: <b>, <i>, <u> and <s> for the marks Aether writes back, a styled span for
 * the rest, <a data-rid> for links and <img> for pictures. */
export function drawRuns(
  runs: WordRun[],
  picture: (part: string) => string,
  scale = 1,
): DocumentFragment {
  const out = document.createDocumentFragment();
  for (const run of runs) {
    if ("image" in run && run.image !== undefined) {
      if (run.image) {
        const img = document.createElement("img");
        img.src = picture(run.image);
        img.alt = "";
        img.draggable = false;
        img.style.width = `${run.width ?? 0}pt`;
        img.style.maxWidth = "100%";
        // Its place is kept while it loads, so nothing under it moves.
        if (run.width && run.height)
          img.style.aspectRatio = `${run.width} / ${run.height}`;
        out.append(img);
      } else {
        const span = document.createElement("span");
        span.className = "word-missing";
        span.textContent = "[picture]";
        out.append(span);
      }
      continue;
    }
    const text = run.text ?? "";
    if (!text) continue;
    let node: Node = drawText(text);
    const span = document.createElement("span");
    const css = styleOf(run, scale);
    if (css) span.setAttribute("style", css);
    if (run.va) {
      const sup = document.createElement(run.va === "sup" ? "sup" : "sub");
      sup.append(node);
      node = sup;
    }
    span.append(node);
    node = span;
    for (const [flag, tag] of [
      ["s", "s"],
      ["u", "u"],
      ["i", "i"],
      ["b", "b"],
    ] as const) {
      if (run[flag]) {
        const wrap = document.createElement(tag);
        wrap.append(node);
        node = wrap;
      }
    }
    if (run.link || run.rid || run.anchor) {
      const link = document.createElement("a");
      if (run.link && /^(https?:|mailto:|#)/.test(run.link))
        link.setAttribute("href", run.link);
      if (run.rid) link.dataset.rid = run.rid;
      if (run.anchor) link.dataset.anchor = run.anchor;
      link.append(node);
      node = link;
    }
    out.append(node);
  }
  return out;
}

/** A page gives a paragraph without words no height, nor the empty line after a last line
 * break: both need one more break, which `readRuns` leaves out again. */
export function lastLine(paragraph: HTMLElement, runs: WordRun[]) {
  const last = runs.filter((run) => run.text || run.image).pop();
  if (!paragraph.childNodes.length || last?.text?.endsWith("\n"))
    paragraph.append(document.createElement("br"));
}

function drawText(text: string): DocumentFragment {
  const out = document.createDocumentFragment();
  text.split("\n").forEach((line, index) => {
    if (index) out.append(document.createElement("br"));
    if (line) out.append(document.createTextNode(line));
  });
  return out;
}

type Marks = { b: boolean; i: boolean; u: boolean; s: boolean };

function marksOf(node: Node, stop: HTMLElement): Marks {
  const parent = node.parentElement;
  const marks: Marks = { b: false, i: false, u: false, s: false };
  if (parent) {
    const style = getComputedStyle(parent);
    const weight =
      Number(style.fontWeight) || (style.fontWeight === "bold" ? 700 : 400);
    marks.b = weight >= 600;
    marks.i = style.fontStyle === "italic" || style.fontStyle === "oblique";
  }
  for (
    let at = parent;
    at && at !== stop.parentElement;
    at = at.parentElement
  ) {
    const tag = at.tagName;
    const line = at.style.textDecorationLine || at.style.textDecoration || "";
    if (tag === "U" || line.includes("underline")) marks.u = true;
    if (
      tag === "S" ||
      tag === "STRIKE" ||
      tag === "DEL" ||
      line.includes("line-through")
    )
      marks.s = true;
    if (at === stop) break;
  }
  return marks;
}

/** A paragraph's runs as it now stands, with the marks Aether writes back. A paragraph's
 * own bold (a heading) counts as its look, not a mark: the server writes only what
 * differs from the paragraph's style. */
export function readRuns(paragraph: HTMLElement): WordRun[] {
  const runs: WordRun[] = [];
  const push = (text: string, marks: Marks, link: HTMLElement | null) => {
    if (!text) return;
    const run: WordRun = { text };
    if (marks.b) run.b = true;
    if (marks.i) run.i = true;
    if (marks.u) run.u = true;
    if (marks.s) run.s = true;
    if (link?.dataset.rid) run.rid = link.dataset.rid;
    if (link?.dataset.anchor) run.anchor = link.dataset.anchor;
    const last = runs[runs.length - 1];
    if (last && same(last, run)) last.text = (last.text ?? "") + text;
    else runs.push(run);
  };
  const walk = (node: Node) => {
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === Node.TEXT_NODE) {
        const text = (child.textContent ?? "")
          .replace(/\u00a0/g, " ")
          .replace(/\u200b/g, "");
        const link = (child.parentElement?.closest("a") ??
          null) as HTMLElement | null;
        push(
          text,
          marksOf(child, paragraph),
          paragraph.contains(link) ? link : null,
        );
      } else if (child instanceof HTMLBRElement) {
        const link = (child.parentElement?.closest("a") ??
          null) as HTMLElement | null;
        push(
          "\n",
          marksOf(child, paragraph),
          paragraph.contains(link) ? link : null,
        );
      } else if (child instanceof HTMLElement && child.tagName !== "IMG") {
        walk(child);
      }
    }
  };
  walk(paragraph);
  // The browser keeps a line break at the end of a paragraph so it has height: not text.
  const last = runs[runs.length - 1];
  if (last?.text?.endsWith("\n")) {
    last.text = last.text.slice(0, -1);
    if (!last.text) runs.pop();
  }
  return runs;
}

function same(a: WordRun, b: WordRun) {
  return (
    !!a.b === !!b.b &&
    !!a.i === !!b.i &&
    !!a.u === !!b.u &&
    !!a.s === !!b.s &&
    (a.rid ?? "") === (b.rid ?? "") &&
    (a.anchor ?? "") === (b.anchor ?? "")
  );
}

/** Runs as opened, reduced to what readRuns gives back, to tell what changed. */
export function normalize(runs: WordRun[], base: Look = {}): WordRun[] {
  const out: WordRun[] = [];
  for (const run of runs) {
    if (run.image !== undefined || !run.text) continue;
    const item: WordRun = { text: run.text };
    if (run.b ?? base.b) item.b = true;
    if (run.i ?? base.i) item.i = true;
    if (run.u) item.u = true;
    if (run.s) item.s = true;
    if (run.rid) item.rid = run.rid;
    if (run.anchor) item.anchor = run.anchor;
    const last = out[out.length - 1];
    if (last && same(last, item)) last.text = (last.text ?? "") + item.text;
    else out.push(item);
  }
  return out;
}

function equal(a: WordRun[], b: WordRun[]) {
  return (
    a.length === b.length &&
    a.every((run, index) => run.text === b[index].text && same(run, b[index]))
  );
}

/** The changes, paragraph by paragraph. `blocks` are the paragraph elements in the order
 * they now stand, each with the element it sits in (the page, a table cell, a text box);
 * `original` the runs each paragraph id opened with. A paragraph the browser split off
 * carries its neighbour's id: the first keeps the id, the rest are new. */
export function diffParagraphs(
  blocks: { element: HTMLElement; container: Element }[],
  original: Map<string, WordRun[]>,
  locked: Set<string>,
): ParagraphOp[] {
  const ops: ParagraphOp[] = [];
  const seen = new Set<string>();
  const last = new Map<Element, string>();
  const pending = new Map<Element, WordRun[][]>();
  let made = 0;
  for (const { element, container } of blocks) {
    const id = element.dataset.id;
    if (id && original.has(id) && !seen.has(id)) {
      seen.add(id);
      if (!locked.has(id)) {
        const runs = readRuns(element);
        if (!equal(runs, original.get(id) ?? []))
          ops.push({ op: "set", id, runs });
      }
      // New paragraphs that came before the first known one in this container.
      const early = pending.get(container);
      if (early) {
        for (const runs of early)
          ops.push({ op: "insert", before: id, id: `n${++made}`, runs });
        pending.delete(container);
      }
      last.set(container, id);
      continue;
    }
    const runs = readRuns(element);
    const after = last.get(container);
    if (after) {
      const fresh = `n${++made}`;
      ops.push({ op: "insert", after, id: fresh, runs });
      last.set(container, fresh);
    } else {
      pending.set(container, [...(pending.get(container) ?? []), runs]);
    }
  }
  for (const id of original.keys())
    if (!seen.has(id)) ops.push({ op: "delete", id });
  return ops;
}

/** Paste as plain text, so nothing foreign comes into the page. */
export function plainPaste(event: React.ClipboardEvent) {
  event.preventDefault();
  const text = event.clipboardData.getData("text/plain");
  if (text) document.execCommand("insertText", false, text);
}

/** The marks Aether writes back, from the toolbar or the keyboard. */
export function mark(
  command: "bold" | "italic" | "underline" | "strikeThrough",
) {
  document.execCommand("styleWithCSS", false, "false");
  document.execCommand(command);
}
