import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDownToLine,
  ArrowLeftToLine,
  ArrowRightToLine,
  ArrowUpToLine,
  Rows3,
  Trash2,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ask } from "@/lib/ask";
import {
  files,
  readerState,
  type Cell,
  type GridOp,
  type SheetModel,
} from "@/lib/files";
import type { EditorProps } from "./views";
import { useKeptPlace } from "./place";

const ROW = 26; // Height of a row, px.
const COL = 96; // Width of a column without its own, px.
const HEAD = 44; // Width of the row numbers.

function letters(index: number) {
  let out = "";
  let n = index + 1;
  while (n) {
    const rest = (n - 1) % 26;
    out = String.fromCharCode(65 + rest) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

/** Offsets of each row or column, from their sizes, for finding what's on screen. */
function offsets(count: number, size: (index: number) => number) {
  const out = new Float64Array(count + 1);
  for (let i = 0; i < count; i++) out[i + 1] = out[i] + size(i);
  return out;
}

function find(edges: Float64Array, at: number) {
  let low = 0;
  let high = edges.length - 2;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (edges[mid] <= at) low = mid;
    else high = mid - 1;
  }
  return Math.max(0, low);
}

/** A workbook (or a CSV) as Excel draws it: sheets as tabs, the grid with its column
 * widths, merged cells, number formats, bold and fills. Click a cell and type, or use the
 * formula bar: Enter moves down, Tab right, the arrow keys move, Delete clears. A formula
 * starts with "=" and is worked out when it's saved. Rows and columns come and go at the
 * selected cell. Only what's on screen is drawn, so a sheet of thousands of rows scrolls
 * smoothly. */
export default function SheetView({
  model,
  ref_,
  onDirty,
  register,
  marks,
  change,
}: EditorProps<SheetModel>) {
  const sheets = model.sheets.filter((sheet) => !sheet.hidden);
  // Drawn anew after a save, it's on the same sheet and cell.
  const [was] = useState(() =>
    readerState.cell?.ref === ref_ ? readerState.cell : null,
  );
  const [current, setCurrent] = useState(
    sheets.find((item) => item.index === was?.sheet)?.index ??
      sheets[0]?.index ??
      0,
  );
  const sheet =
    model.sheets.find((item) => item.index === current) ?? sheets[0];
  const [pending, setPending] = useState<Map<string, string>>(new Map());
  const [selected, setSelected] = useState({ r: was?.r ?? 0, c: was?.c ?? 0 });
  useEffect(() => {
    readerState.cell = { ref: ref_, sheet: current, ...selected };
  }, [ref_, current, selected]);
  const [editing, setEditing] = useState<string | null>(null);
  const [scroll, setScroll] = useState({
    top: 0,
    left: 0,
    width: 800,
    height: 600,
  });
  const grid = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLInputElement>(null);

  const rows = Math.max((sheet?.rows ?? 0) + 30, 80);
  const cols = Math.max((sheet?.cols ?? 0) + 6, 26);
  const cells = useMemo(() => {
    const map = new Map<string, Cell>();
    for (const cell of sheet?.cells ?? [])
      map.set(`${cell[0]}:${cell[1]}`, cell);
    return map;
  }, [sheet]);
  const { spans, covered } = useMemo(() => {
    const spans = new Map<string, [number, number]>();
    const covered = new Set<string>();
    for (const [r1, c1, r2, c2] of sheet?.merged ?? []) {
      spans.set(`${r1}:${c1}`, [r2 - r1 + 1, c2 - c1 + 1]);
      for (let r = r1; r <= r2; r++)
        for (let c = c1; c <= c2; c++)
          if (r !== r1 || c !== c1) covered.add(`${r}:${c}`);
    }
    return { spans, covered };
  }, [sheet]);
  // With drafted changes the sheet is to look at: their cells are marked, not typed in.
  const looking = !!marks;
  const marked = useMemo(
    () =>
      new Map(
        (marks?.preview.cells ?? [])
          .filter((mark) => mark.sheet === sheet?.index)
          .map((mark) => [`${mark.r}:${mark.c}`, mark]),
      ),
    [marks?.preview, sheet],
  );
  const xs = useMemo(
    () => offsets(cols, (c) => sheet?.widths[String(c)] ?? COL),
    [cols, sheet],
  );
  const ys = useMemo(
    () => offsets(rows, (r) => sheet?.heights[String(r)] ?? ROW),
    [rows, sheet],
  );

  useEffect(() => {
    register({
      save: async () => {
        const all = new Map(pending);
        // What's still being typed counts, without Enter first.
        if (editing !== null) {
          const at = `${current}:${selected.r}:${selected.c}`;
          const there = cells.get(`${selected.r}:${selected.c}`)?.[3] ?? "";
          if (editing !== there || pending.has(at)) all.set(at, editing);
        }
        if (!all.size) return null;
        const edits = Array.from(all, ([key, input]) => {
          const [index, r, c] = key.split(":").map(Number);
          return { sheet: index, cell: `${letters(c)}${r + 1}`, input };
        });
        return files.edit(ref_, model.version, { edits });
      },
    });
    return () => register(null);
  }, [
    register,
    pending,
    editing,
    current,
    selected,
    cells,
    ref_,
    model.version,
  ]);

  useEffect(() => {
    const element = grid.current;
    if (!element) return;
    const measure = () =>
      setScroll((old) => ({
        ...old,
        width: element.clientWidth,
        height: element.clientHeight,
      }));
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, []);

  useKeptPlace(grid, ref_);
  // Whoever goes through the cells by keyboard goes on after a save.
  useLayoutEffect(() => {
    const element = grid.current;
    if (was?.typing) element?.focus({ preventScroll: true });
    return () => {
      const box = element?.closest(".sheet");
      if (readerState.cell)
        readerState.cell.typing = !!box?.contains(document.activeElement);
    };
  }, [was]);

  // The change being looked at is the selected cell.
  const spot =
    marks?.at === undefined ? undefined : marks.preview.places?.[marks.at];
  useEffect(() => {
    if (!spot) return;
    const [index, r, c] = spot.split(":").map(Number);
    setCurrent(index);
    setSelected({ r, c });
    centre.current = { r, c };
  }, [spot]);
  const centre = useRef<{ r: number; c: number } | null>(null);
  useEffect(() => {
    const element = grid.current;
    const at = centre.current;
    if (!element || !at) return;
    centre.current = null;
    element.scrollTo({
      top: Math.max(0, ys[at.r] - element.clientHeight / 2 + ROW),
      left: Math.max(0, xs[at.c + 1] + HEAD - element.clientWidth + 24),
    });
  });

  if (!sheet)
    return (
      <p className="p-5 text-sm text-fg-2">
        This workbook has no sheets to show.
      </p>
    );

  const key = (r: number, c: number) => `${sheet.index}:${r}:${c}`;
  const typed = (r: number, c: number) =>
    pending.get(key(r, c)) ?? cells.get(`${r}:${c}`)?.[3] ?? "";
  const commit = (r: number, c: number, value: string) => {
    if (
      value === (cells.get(`${r}:${c}`)?.[3] ?? "") &&
      !pending.has(key(r, c))
    ) {
      onDirty(pending.size > 0);
      return;
    }
    setPending((old) => new Map(old).set(key(r, c), value));
    onDirty(true);
  };
  const move = (dr: number, dc: number) => {
    setSelected((old) => {
      const next = {
        r: Math.min(rows - 1, Math.max(0, old.r + dr)),
        c: Math.min(cols - 1, Math.max(0, old.c + dc)),
      };
      reveal(next.r, next.c);
      return next;
    });
  };
  const reveal = (r: number, c: number) => {
    const element = grid.current;
    if (!element) return;
    const top = ys[r];
    const bottom = ys[r + 1] + ROW;
    const left = xs[c];
    const right = xs[c + 1] + HEAD;
    if (top < element.scrollTop) element.scrollTop = top;
    else if (bottom > element.scrollTop + element.clientHeight)
      element.scrollTop = bottom - element.clientHeight;
    if (left < element.scrollLeft) element.scrollLeft = left;
    else if (right > element.scrollLeft + element.clientWidth)
      element.scrollLeft = right - element.clientWidth;
  };

  /** Rows and columns come and go at the selected cell; what points at them moves along. */
  const restructure = async (op: GridOp["op"], at: number) => {
    const row = op.endsWith("rows");
    if (op.startsWith("delete")) {
      const filled = [...cells.values()].some(
        (cell) => cell[row ? 0 : 1] === at && cell[3] !== "",
      );
      const name = row ? `row ${at + 1}` : `column ${letters(at)}`;
      if (
        filled &&
        !(await ask({
          title: `Delete ${name}?`,
          text: "What's in it goes too, and a formula that points at it shows an error.",
          confirm: "Delete",
          danger: true,
        }))
      )
        return;
    }
    if (op.startsWith("insert"))
      readerState.cell = {
        ref: ref_,
        sheet: sheet.index,
        r: row ? at : selected.r,
        c: row ? selected.c : at,
      };
    await change({ edits: [{ sheet: sheet.index, op, at, count: 1 }] });
  };

  const firstRow = find(ys, scroll.top);
  const lastRow = Math.min(rows - 1, find(ys, scroll.top + scroll.height) + 1);
  const firstCol = find(xs, scroll.left);
  const lastCol = Math.min(cols - 1, find(xs, scroll.left + scroll.width) + 1);
  const shown: React.ReactNode[] = [];
  for (let r = firstRow; r <= lastRow; r++) {
    for (let c = firstCol; c <= lastCol; c++) {
      const id = `${r}:${c}`;
      if (covered.has(id)) continue;
      const cell = cells.get(id);
      // What's being typed shows in its cell too, as it's typed.
      const edit =
        editing !== null && r === selected.r && c === selected.c
          ? editing
          : pending.get(key(r, c));
      const span = spans.get(id);
      const style = cell ? (model.styles[cell[4]] ?? {}) : {};
      const text = edit ?? cell?.[2] ?? "";
      const formula =
        (edit ?? cell?.[3] ?? "").startsWith("=") &&
        (edit !== undefined || !cell?.[2]);
      const numeric =
        cell && (cell[5] === "n" || cell[5] === "f") && edit === undefined;
      const mark = marked.get(id);
      if (!text && !style.fill && !formula && !mark) continue;
      shown.push(
        <div
          key={id}
          className="sheet-cell"
          data-formula={formula || undefined}
          data-edited={edit !== undefined || undefined}
          data-mark={mark?.kind}
          style={{
            left: xs[c],
            top: ys[r],
            width: (span ? xs[c + span[1]] : xs[c + 1]) - xs[c],
            height: (span ? ys[r + span[0]] : ys[r + 1]) - ys[r],
            fontWeight: style.b ? 700 : undefined,
            fontStyle: style.i || formula ? "italic" : undefined,
            textDecoration: style.u ? "underline" : undefined,
            color: style.color,
            background: style.fill,
            textAlign: style.align ?? (numeric ? "right" : "left"),
            whiteSpace: style.wrap ? "normal" : "pre",
          }}
        >
          {formula && !cell?.[2] ? (edit ?? cell?.[3]) : text}
        </div>,
      );
    }
  }
  const lines: React.ReactNode[] = [];
  for (let c = firstCol; c <= lastCol; c++)
    lines.push(
      <i key={`c${c}`} style={{ left: xs[c + 1] - 1, width: 1, bottom: 0 }} />,
    );
  for (let r = firstRow; r <= lastRow; r++)
    lines.push(
      <i key={`r${r}`} style={{ top: ys[r + 1] - 1, height: 1, right: 0 }} />,
    );
  const sel = {
    left: xs[selected.c],
    top: ys[selected.r],
    width: xs[selected.c + 1] - xs[selected.c],
    height: ys[selected.r + 1] - ys[selected.r],
  };

  return (
    <div className="sheet" data-slot="sheet-view">
      <div className="sheet-bar">
        <span className="sheet-where" aria-label="Selected cell">
          {letters(selected.c)}
          {selected.r + 1}
        </span>
        <input
          ref={bar}
          className="sheet-input"
          aria-label={`Contents of ${letters(selected.c)}${selected.r + 1}`}
          value={editing ?? typed(selected.r, selected.c)}
          placeholder={looking ? "Empty" : "Type a value or =formula"}
          readOnly={looking}
          onFocus={() =>
            setEditing((now) => now ?? typed(selected.r, selected.c))
          }
          onChange={(event) => {
            setEditing(event.target.value);
            onDirty(true);
          }}
          onBlur={() => {
            if (editing !== null) commit(selected.r, selected.c, editing);
            setEditing(null);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === "Tab") {
              event.preventDefault();
              if (editing !== null) commit(selected.r, selected.c, editing);
              setEditing(null);
              move(event.key === "Enter" ? 1 : 0, event.key === "Tab" ? 1 : 0);
              grid.current?.focus();
            } else if (event.key === "Escape") {
              setEditing(null);
              onDirty(pending.size > 0);
              grid.current?.focus();
            }
          }}
        />
        {!looking && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <IconButton label="Rows and columns">
                <Rows3 />
              </IconButton>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem
                onSelect={() => void restructure("insert_rows", selected.r)}
              >
                <ArrowUpToLine aria-hidden /> Insert a row above
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() => void restructure("insert_rows", selected.r + 1)}
              >
                <ArrowDownToLine aria-hidden /> Insert a row below
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() => void restructure("insert_columns", selected.c)}
              >
                <ArrowLeftToLine aria-hidden /> Insert a column left
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() =>
                  void restructure("insert_columns", selected.c + 1)
                }
              >
                <ArrowRightToLine aria-hidden /> Insert a column right
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                variant="destructive"
                onSelect={() => void restructure("delete_rows", selected.r)}
              >
                <Trash2 aria-hidden /> Delete row {selected.r + 1}
              </DropdownMenuItem>
              <DropdownMenuItem
                variant="destructive"
                onSelect={() => void restructure("delete_columns", selected.c)}
              >
                <Trash2 aria-hidden /> Delete column {letters(selected.c)}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        )}
        {looking && marked.has(`${selected.r}:${selected.c}`) && (
          <span className="sheet-was">
            {marked.get(`${selected.r}:${selected.c}`)!.before
              ? `Was ${marked.get(`${selected.r}:${selected.c}`)!.before}`
              : "New"}
          </span>
        )}
      </div>
      {sheet.truncated && (
        <p className="sheet-note">
          Showing the first {sheet.rows.toLocaleString()} rows and{" "}
          {sheet.cols.toLocaleString()} columns. The rest stays in the file as
          it is.
        </p>
      )}
      <div
        ref={grid}
        className="sheet-grid"
        tabIndex={0}
        // Cells are drawn only where they show, so this is a focusable group the arrow
        // keys move through (a grid role would need every row in the page).
        role="group"
        aria-roledescription="spreadsheet"
        aria-label={`${sheet.name}: cells`}
        onScroll={(event) => {
          const element = event.currentTarget;
          setScroll({
            top: element.scrollTop,
            left: element.scrollLeft,
            width: element.clientWidth,
            height: element.clientHeight,
          });
        }}
        onKeyDown={(event) => {
          const { r, c } = selected;
          const keys: Record<string, [number, number]> = {
            ArrowDown: [1, 0],
            ArrowUp: [-1, 0],
            ArrowLeft: [0, -1],
            ArrowRight: [0, 1],
            Enter: [1, 0],
            Tab: [0, event.shiftKey ? -1 : 1],
          };
          if (keys[event.key]) {
            event.preventDefault();
            move(...keys[event.key]);
          } else if (looking) {
            return;
          } else if (event.key === "Delete" || event.key === "Backspace") {
            event.preventDefault();
            commit(r, c, "");
          } else if (event.key === "F2") {
            event.preventDefault();
            bar.current?.focus();
          } else if (
            event.key.length === 1 &&
            !event.metaKey &&
            !event.ctrlKey &&
            !event.altKey
          ) {
            // Typing replaces the cell, as in Excel: the formula bar takes it from here.
            event.preventDefault();
            setEditing(event.key);
            onDirty(true);
            bar.current?.focus();
            requestAnimationFrame(() => {
              const input = bar.current;
              input?.setSelectionRange(input.value.length, input.value.length);
            });
          }
        }}
      >
        <div
          className="sheet-space"
          style={{ width: xs[cols] + HEAD, height: ys[rows] + ROW }}
        >
          <div
            className="sheet-top"
            style={{ width: xs[cols] + HEAD, height: ROW }}
          >
            <div
              className="sheet-corner"
              style={{ width: HEAD, height: ROW }}
            />
            <div className="sheet-heads" style={{ width: xs[cols] }}>
              {Array.from(
                { length: lastCol - firstCol + 1 },
                (_, i) => firstCol + i,
              ).map((c) => (
                <div
                  key={c}
                  className="sheet-head"
                  data-on={c === selected.c || undefined}
                  style={{ left: xs[c], width: xs[c + 1] - xs[c] }}
                >
                  {letters(c)}
                </div>
              ))}
            </div>
          </div>
          <div className="sheet-body" style={{ height: ys[rows] }}>
            <div className="sheet-numbers" style={{ width: HEAD }}>
              {Array.from(
                { length: lastRow - firstRow + 1 },
                (_, i) => firstRow + i,
              ).map((r) => (
                <div
                  key={r}
                  className="sheet-number"
                  data-on={r === selected.r || undefined}
                  style={{ top: ys[r], height: ys[r + 1] - ys[r] }}
                >
                  {r + 1}
                </div>
              ))}
            </div>
            <div
              className="sheet-cells"
              style={{ width: xs[cols], height: ys[rows] }}
              onPointerDown={(event) => {
                const rect = event.currentTarget.getBoundingClientRect();
                const r = find(ys, event.clientY - rect.top);
                const c = find(xs, event.clientX - rect.left);
                if (editing !== null) commit(selected.r, selected.c, editing);
                setEditing(null);
                setSelected({ r, c });
              }}
              onDoubleClick={() => bar.current?.focus()}
            >
              <div className="sheet-lines" aria-hidden>
                {lines}
              </div>
              {shown}
              <div className="sheet-selected" style={sel} aria-hidden />
            </div>
          </div>
        </div>
      </div>
      {sheets.length > 0 && (
        <div className="sheet-tabs" role="tablist" aria-label="Sheets">
          {sheets.map((item) => (
            <button
              key={item.index}
              type="button"
              role="tab"
              aria-selected={item.index === sheet.index}
              className="sheet-tab"
              onClick={() => {
                setCurrent(item.index);
                setSelected({ r: 0, c: 0 });
                grid.current?.scrollTo({ top: 0, left: 0 });
              }}
            >
              {item.name}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
