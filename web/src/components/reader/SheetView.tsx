import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent,
  type ReactNode,
} from "react";
import {
  ArrowDownToLine,
  ArrowLeftToLine,
  ArrowRightToLine,
  ArrowUpRight,
  ArrowUpToLine,
  ChevronDown,
  Redo2,
  Rows3,
  Search,
  Trash2,
  Undo2,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ask } from "@/lib/ask";
import {
  files,
  readerState,
  type Cell,
  type GridOp,
  type Sheet,
  type SheetModel,
} from "@/lib/files";
import type { EditorProps } from "./views";
import { fontStack } from "./fonts";
import { useKeptPlace } from "./place";
import {
  SIDE,
  TOP,
  boxOf,
  find,
  forget,
  gridOf,
  letters,
  planned,
  type Box,
  type Plan,
} from "./sheet";
import { SheetPart, kept, plainFont, type RowEdits } from "./SheetCells";
import { drawThing } from "./slide";
import { plain, places, type Finder } from "./find";
import { useFind } from "./FindBar";
import { useSize, Zoom } from "./zoom";

/** A CSV has no letters of its own. */
const PLAIN = { font: "Geist", size: 10 };
/** Where the first cell is, beside the letters and the numbers. */
const CELLS = [SIDE, TOP] as const;
const clamp = (value: number, low: number, high: number) =>
  Math.min(high, Math.max(low, value));

type Spot = { r: number; c: number };
/** What had been typed before a change, or after it, and where that was. */
type Typed = Map<string, string>;
type Step = Spot & { sheet: number; typed: Typed };
/** Cells with the words looked for, and which of them is shown. */
type Hits = { all: [sheet: number, r: number, c: number][]; at: number };
/** The rows and columns drawn: those in view, and some around them. */
type Window = { r1: number; r2: number; c1: number; c2: number };

/** A workbook (or a CSV) as Excel draws it: sheets as tabs, the grid with its fonts, colours,
 * lines, frozen panes, charts and pictures. Click a cell and type, or use the formula bar:
 * Enter moves down, Tab right, the arrow keys move, Delete clears. A formula starts with "="
 * and is worked out when it's saved. Rows and columns come and go at the selected cell. Only
 * what's around the view is drawn, so a sheet of thousands of rows scrolls smoothly. */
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
    sheets.find((item) => item.index === (was?.sheet ?? model.active))?.index ??
      sheets[0]?.index ??
      0,
  );
  const sheet: Sheet | undefined =
    model.sheets.find((item) => item.index === current) ?? sheets[0];
  /** All that's been typed since it was opened, by sheet and cell. */
  const [pending, setPending] = useState<Typed>(new Map());
  /** The same, up to date also while a cell is left in several ways at once. */
  const latest = useRef(pending);
  const [steps, setSteps] = useState<{ past: Step[]; next: Step[] }>({
    past: [],
    next: [],
  });
  const [hits, setHits] = useState<Hits | null>(null);
  // Saved by itself, the workbook comes again worked out, with what had been typed by then.
  const [first] = useState(model);
  const [saves] = useState(() => new Map<string, Typed>());
  /** What's not in it yet, and what still is though it was taken back. */
  const over = useMemo(() => {
    const within = saves.get(model.version);
    if (!within) return pending;
    const over: Typed = new Map();
    for (const [key, value] of pending)
      if (within.get(key) !== value) over.set(key, value);
    for (const key of within.keys())
      if (!pending.has(key)) over.set(key, cellOf(first, key)?.[3] ?? "");
    return over;
  }, [pending, saves, first, model.version]);
  const [selected, setSelected] = useState<Spot>({
    r: was?.r ?? 0,
    c: was?.c ?? 0,
  });
  const [zoom, setZoom] = useState(was?.zoom ?? 1);
  useEffect(() => {
    readerState.cell = { ref: ref_, sheet: current, zoom, ...selected };
  }, [ref_, current, selected, zoom]);
  const [editing, setEditing] = useState<string | null>(null);
  const [choosing, setChoosing] = useState(false);
  const grid = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLInputElement>(null);

  // With drafted changes the sheet is to look at: their cells are marked, not typed in.
  const looking = !!marks;
  const fonts = useFonts(model);
  const base = useMemo(
    () =>
      sheet && fonts >= 0
        ? gridOf(sheet, model.styles, model.plain ?? PLAIN)
        : null,
    [sheet, model.styles, model.plain, fonts],
  );
  const plan = useMemo(() => base && planned(base, zoom), [base, zoom]);
  const [room, setRoom] = useState({ width: 800, height: 600 });
  // What's frozen may not take the whole view, as on a phone.
  const fr = held(plan?.ys, sheet?.frozen[0], room.height - TOP);
  const fc = held(plan?.xs, sheet?.frozen[1], room.width - SIDE);
  const [seen, setSeen] = useState<Window>({ r1: 0, r2: 40, c1: 0, c2: 20 });

  const look = useCallback(() => {
    const element = grid.current;
    if (!element || !plan) return;
    const { xs, ys, rows, cols } = plan;
    const top = element.scrollTop + ys[fr];
    const left = element.scrollLeft + xs[fc];
    const next = {
      r1: clamp(Math.floor(find(ys, top - 360) / 8) * 8, fr, rows - 1),
      r2: Math.min(
        Math.ceil((find(ys, top + element.clientHeight + 360) + 1) / 8) * 8,
        rows - 1,
      ),
      c1: clamp(Math.floor(find(xs, left - 240) / 3) * 3, fc, cols - 1),
      c2: Math.min(
        Math.ceil((find(xs, left + element.clientWidth + 240) + 1) / 3) * 3,
        cols - 1,
      ),
    };
    setSeen((old) =>
      (Object.keys(next) as (keyof Window)[]).every((k) => old[k] === next[k])
        ? old
        : next,
    );
  }, [plan, fr, fc]);
  useLayoutEffect(look, [look, room]);

  const cells = plan?.cells;
  /** What was in a cell before anything was typed there. */
  const there = useCallback(
    (r: number, c: number) =>
      (saves.get(model.version)?.has(`${current}:${r}:${c}`)
        ? cellOf(first, `${current}:${r}:${c}`)
        : cells?.get(`${r}:${c}`))?.[3] ?? "",
    [cells, current, first, saves, model.version],
  );

  useEffect(() => {
    register({
      typing: () => editing !== null,
      save: async ({ version, base, over, last = !base }) => {
        const all = new Map(pending);
        // What's still being typed counts, without Enter first.
        if (editing !== null && last) {
          const at = `${current}:${selected.r}:${selected.c}`;
          if (editing !== there(selected.r, selected.c) || pending.has(at))
            all.set(at, editing);
        }
        if (alike(all, saves.get(version))) return null;
        const edits = Array.from(all, ([key, input]) => {
          const [index, r, c] = key.split(":").map(Number);
          return { sheet: index, cell: `${letters(c)}${r + 1}`, input };
        });
        const saved = await files.edit(ref_, version, { edits, base, over });
        saves.set(saved.version, all);
        return saved;
      },
    });
    return () => register(null);
  }, [register, pending, editing, current, selected, there, ref_, saves]);

  useEffect(() => {
    const element = grid.current;
    if (!element) return;
    const measure = () =>
      setRoom({ width: element.clientWidth, height: element.clientHeight });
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

  // The change being looked at is the selected cell, and a link leads to one.
  const spot =
    marks?.at === undefined ? undefined : marks.preview.places?.[marks.at];
  const centre = useRef<(Spot & { high: number }) | null>(null);
  const goTo = useCallback(
    (index: number, r: number, c: number, high = 0.5) => {
      setCurrent(index);
      setSelected({ r, c });
      centre.current = { r, c, high };
    },
    [],
  );
  useEffect(() => {
    if (!spot) return;
    const [index, r, c] = spot.split(":").map(Number);
    goTo(index, r, c);
  }, [spot, goTo]);
  useEffect(() => {
    const element = grid.current;
    const at = centre.current;
    if (!element || !at || !plan) return;
    centre.current = null;
    const { xs, ys } = plan;
    element.scrollTo({
      top: Math.max(
        0,
        ys[at.r] - ys[fr] - element.clientHeight * at.high + TOP,
      ),
      left: Math.max(0, xs[at.c + 1] + SIDE - element.clientWidth + 24),
    });
  });

  const size = useSize(grid, zoom, setZoom, CELLS);

  const drafted = marks?.preview.cells;
  const edits = useMemo(() => {
    const rows = new Map<number, Parameters<typeof kept>[0]>();
    const row = (r: number) => {
      if (!rows.has(r)) rows.set(r, { typed: [], marks: [] });
      return rows.get(r)!;
    };
    for (const [key, value] of over) {
      const [index, r, c] = key.split(":").map(Number);
      const now = editing !== null && r === selected.r && c === selected.c;
      if (index === sheet?.index && !now) row(r).typed.push([c, value]);
    }
    // What's being typed shows in its cell too, as it's typed.
    if (editing !== null) row(selected.r).typed.push([selected.c, editing]);
    for (const mark of drafted ?? [])
      if (mark.sheet === sheet?.index)
        row(mark.r).marks.push([mark.c, mark.kind]);
    hits?.all.forEach(([index, r, c], at) => {
      if (index === sheet?.index)
        row(r).marks.push([c, at === hits.at ? "here" : "found"]);
    });
    return new Map<number, RowEdits>(
      Array.from(rows, ([r, one]) => [r, kept(one)]),
    );
  }, [over, editing, selected, drafted, hits, sheet?.index]);

  const picture = useCallback(
    (part: string) => files.picture(ref_, part),
    [ref_],
  );

  /** Whether a cell can be seen where the view is. */
  const inView = (r: number, c: number) => {
    const element = grid.current;
    if (!element || !plan) return false;
    const box = boxOf(plan, r, c);
    const top = box.top - plan.ys[fr] - element.scrollTop;
    const left = box.left - plan.xs[fc] - element.scrollLeft;
    const high = element.clientHeight - TOP - plan.ys[fr];
    const wide = element.clientWidth - SIDE - plan.xs[fc];
    return (
      (r < fr || (top >= 0 && top + box.height <= high * 0.6)) &&
      (c < fc || (left >= 0 && left + Math.min(box.width, 60) <= wide))
    );
  };
  const found = useRef<Hits["all"]>([]);
  const finder: Finder = {
    look: (words, again) => {
      const all = sheets.flatMap((one) => cellsWith(one, words, over));
      found.current = all;
      const order = sheets.findIndex((one) => one.index === current);
      const at = all.findIndex(([index, r, c]) => {
        const later = sheets.findIndex((one) => one.index === index) - order;
        return (
          later > 0 ||
          (!later && (r > selected.r || (r === selected.r && c >= selected.c)))
        );
      });
      const first = all.length ? Math.max(0, at) : -1;
      if (again || !all.length) setHits({ all, at: first });
      return { all: all.length, at: first };
    },
    show: (at) => {
      const all = found.current;
      const [index, r, c] = all[at];
      setHits({ all, at });
      if (index === current && inView(r, c)) setSelected({ r, c });
      else goTo(index, r, c, 0.3);
    },
    leave: (done) => {
      setHits(null);
      if (done) grid.current?.focus({ preventScroll: true });
    },
  };
  const finding = useFind(finder);

  if (!sheet || !plan)
    return (
      <p className="p-5 text-sm text-fg-2">
        This workbook has no sheets to show.
      </p>
    );

  const foot = (
    <div className="sheet-foot">
      <div className="sheet-tabs" role="tablist" aria-label="Sheets">
        {sheets.map((item) => (
          <button
            key={item.index}
            type="button"
            role="tab"
            aria-selected={item.index === sheet.index}
            className="sheet-tab"
            data-tinted={!!item.tab || undefined}
            style={
              item.tab
                ? ({ "--tab": item.tab } as React.CSSProperties)
                : undefined
            }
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
      {!looking && (
        <IconButton label="Find" onClick={finding.open}>
          <Search />
        </IconButton>
      )}
      {!sheet.chart && <Zoom zoom={zoom} size={size} />}
    </div>
  );
  const { xs, ys, rows, cols } = plan;
  const key = (r: number, c: number) => `${sheet.index}:${r}:${c}`;
  const typed = (r: number, c: number) => pending.get(key(r, c)) ?? there(r, c);
  const commit = (r: number, c: number, value: string) => {
    const [at, typed] = [key(r, c), latest.current];
    if (value === (typed.get(at) ?? there(r, c))) {
      onDirty(typed.size > 0);
      return;
    }
    const step = { sheet: sheet.index, r, c, typed };
    setSteps(({ past }) => ({ past: [...past.slice(-199), step], next: [] }));
    latest.current = new Map(typed).set(at, value);
    setPending(latest.current);
    onDirty(true);
  };
  /** Back to what was typed before the last change, or on again. */
  const turn = (by: -1 | 1) => {
    const { past, next } = steps;
    const step = (by < 0 ? past : next).at(-1);
    if (!step) return;
    const here = { ...step, typed: latest.current };
    setSteps(
      by < 0
        ? { past: past.slice(0, -1), next: [...next, here] }
        : { past: [...past, here], next: next.slice(0, -1) },
    );
    latest.current = step.typed;
    setPending(step.typed);
    setEditing(null);
    onDirty(step.typed.size > 0);
    // The next key goes into the cell again, not to the button.
    grid.current?.focus({ preventScroll: true });
    if (step.sheet !== sheet.index) return goTo(step.sheet, step.r, step.c);
    setSelected({ r: step.r, c: step.c });
    reveal(step.r, step.c);
  };
  const reveal = (r: number, c: number) => {
    const element = grid.current;
    if (!element) return;
    const box = boxOf(plan, r, c);
    const top = box.top - ys[fr];
    const left = box.left - xs[fc];
    const high = element.clientHeight - TOP - ys[fr];
    const wide = element.clientWidth - SIDE - xs[fc];
    if (r >= fr) {
      if (top < element.scrollTop) element.scrollTop = top;
      else if (top + box.height > element.scrollTop + high)
        element.scrollTop = top + box.height - high;
    }
    if (c >= fc) {
      if (left < element.scrollLeft) element.scrollLeft = left;
      else if (left + box.width > element.scrollLeft + wide)
        element.scrollLeft = left + box.width - wide;
    }
  };
  /** The next cell in a direction: past the merged one it's in, and past hidden ones. */
  const move = (dr: number, dc: number) => {
    const [r1, c1, r2, c2] = plan.inside.get(`${selected.r}:${selected.c}`) ?? [
      selected.r,
      selected.c,
      selected.r,
      selected.c,
    ];
    let r = dr > 0 ? r2 + 1 : dr < 0 ? r1 - 1 : r1;
    let c = dc > 0 ? c2 + 1 : dc < 0 ? c1 - 1 : c1;
    while (dr && r > 0 && r < rows - 1 && ys[r + 1] === ys[r]) r += dr;
    while (dc && c > 0 && c < cols - 1 && xs[c + 1] === xs[c]) c += dc;
    r = clamp(r, 0, rows - 1);
    c = clamp(c, 0, cols - 1);
    const at = plan.inside.get(`${r}:${c}`);
    const next = at ? { r: at[0], c: at[1] } : { r, c };
    setSelected(next);
    reveal(next.r, next.c);
  };
  const pick = (event: PointerEvent<HTMLDivElement>) => {
    const origin = event.currentTarget.firstElementChild!;
    const rect = origin.getBoundingClientRect();
    const r = find(ys, event.clientY - rect.top);
    const c = find(xs, event.clientX - rect.left);
    if (editing !== null) commit(selected.r, selected.c, editing);
    setEditing(null);
    const at = plan.inside.get(`${r}:${c}`);
    setSelected(at ? { r: at[0], c: at[1] } : { r, c });
  };

  /** Rows and columns come and go at the selected cell; what points at them moves along. */
  const restructure = async (op: GridOp["op"], at: number) => {
    const row = op.endsWith("rows");
    if (op.startsWith("delete")) {
      const filled = [...plan.cells.values()].some(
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
        zoom,
        r: row ? at : selected.r,
        c: row ? selected.c : at,
      };
    await change({ edits: [{ sheet: sheet.index, op, at, count: 1 }] });
  };

  /** Follow a link inside the workbook: 'Sheet 2'!B5. */
  const follow = (place: string) => {
    const found =
      /^#?(?:(?:'((?:[^']|'')+)'|([^!']+))!)?\$?([A-Z]{1,3})\$?(\d+)/i.exec(
        place,
      );
    if (!found) return;
    const name = (found[1]?.replace(/''/g, "'") ?? found[2])?.toLowerCase();
    const to = name
      ? model.sheets.find((one) => one.name.toLowerCase() === name)
      : sheet;
    if (!to || to.hidden) return;
    let c = 0;
    for (const char of found[3].toUpperCase())
      c = c * 26 + char.charCodeAt(0) - 64;
    goTo(to.index, Number(found[4]) - 1, c - 1);
  };

  const { r1, r2, c1, c2 } = {
    r1: clamp(seen.r1, fr, rows - 1),
    r2: Math.min(seen.r2, rows - 1),
    c1: clamp(seen.c1, fc, cols - 1),
    c2: Math.min(seen.c2, cols - 1),
  };
  const sel = boxOf(plan, selected.r, selected.c);
  const choices = looking
    ? undefined
    : sheet.choices?.find(([boxes]) =>
        boxes.some(
          ([t, l, b, r]) =>
            t <= selected.r &&
            b >= selected.r &&
            l <= selected.c &&
            r >= selected.c,
        ),
      )?.[1];
  const pane = (
    [top, bottom]: [number, number],
    [left, right]: [number, number],
    name: string,
  ) => {
    const holds = (r: number, c: number) =>
      (fr && r < fr ? "top" : "") + (fc && c < fc ? "left" : "") ===
      { main: "", top: "top", left: "left", corner: "topleft" }[name];
    return (
      bottom >= top &&
      right >= left && (
        <div
          className="sheet-pane"
          data-part={name}
          onPointerDown={pick}
          onDoubleClick={() => bar.current?.focus()}
        >
          <div
            className="sheet-cells"
            style={{
              left: name === "main" || name === "top" ? -xs[fc] : 0,
              top: name === "main" || name === "left" ? -ys[fr] : 0,
            }}
          >
            <SheetPart
              plan={plan}
              r1={top}
              r2={bottom}
              c1={left}
              c2={right}
              edits={edits}
              picture={picture}
              holds={holds}
            />
            <div className="sheet-selected" style={sel} aria-hidden />
            {choices && holds(selected.r, selected.c) && (
              <Choose
                key={key(selected.r, selected.c)}
                box={sel}
                words={choices}
                value={
                  pending.get(key(selected.r, selected.c)) ??
                  cells?.get(`${selected.r}:${selected.c}`)?.[2] ??
                  ""
                }
                open={choosing}
                onOpen={setChoosing}
                onPick={(word) => commit(selected.r, selected.c, word)}
                after={() => grid.current?.focus({ preventScroll: true })}
              />
            )}
          </div>
        </div>
      )
    );
  };
  const heads = (from: number, to: number) => {
    const out: ReactNode[] = [];
    for (let c = from; c <= to; c++)
      if (xs[c + 1] > xs[c])
        out.push(
          <div
            key={c}
            className="sheet-head"
            data-on={c === selected.c || undefined}
            style={{
              left: xs[c] - (from < fc ? -SIDE : xs[fc]),
              width: xs[c + 1] - xs[c],
            }}
          >
            {xs[c + 1] - xs[c] > 9 && letters(c)}
          </div>,
        );
    return out;
  };
  const numbers = (from: number, to: number) => {
    const out: ReactNode[] = [];
    for (let r = from; r <= to; r++)
      if (ys[r + 1] > ys[r])
        out.push(
          <div
            key={r}
            className="sheet-number"
            data-on={r === selected.r || undefined}
            style={{
              top: ys[r] - (from < fr ? -TOP : ys[fr]),
              height: ys[r + 1] - ys[r],
              width: SIDE,
            }}
          >
            {ys[r + 1] - ys[r] > 9 && r + 1}
          </div>,
        );
    return out;
  };

  return (
    <div
      className="sheet"
      data-slot="sheet-view"
      onKeyDown={(event) => {
        // In a field, that's about what's typed there.
        if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
        if (looking || event.target instanceof HTMLInputElement) return;
        const key = event.key.toLowerCase();
        if (key !== "z" && key !== "y") return;
        event.preventDefault();
        turn(key === "y" || event.shiftKey ? 1 : -1);
      }}
    >
      {finding.bar}
      <div className="sheet-bar" hidden={sheet.chart}>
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
        {steps.past.length + steps.next.length > 0 && (
          <span className="sheet-steps">
            <IconButton
              label="Undo"
              disabled={!steps.past.length}
              onClick={() => turn(-1)}
            >
              <Undo2 />
            </IconButton>
            <IconButton
              label="Redo"
              disabled={!steps.next.length}
              onClick={() => turn(1)}
            >
              <Redo2 />
            </IconButton>
          </span>
        )}
        {!looking && (
          <RowsAndColumns selected={selected} restructure={restructure} />
        )}
        {looking && <Was marks={marks} sheet={sheet.index} at={selected} />}
      </div>
      {sheet.truncated && (
        <p className="sheet-note">
          Showing the first {told(sheet)}. The rest stays in the file as it is.
        </p>
      )}
      <div className="sheet-stage">
        <div
          ref={grid}
          className="sheet-grid"
          tabIndex={0}
          // Cells are drawn only where they show, so this is a focusable group the arrow
          // keys move through (a grid role would need every row in the page).
          role="group"
          inert={sheet.chart}
          aria-roledescription="spreadsheet"
          aria-label={`${sheet.name}: cells`}
          onScroll={look}
          onKeyDown={(event) => {
            const { r, c } = selected;
            const keys: Record<string, [number, number]> = {
              ArrowDown: [1, 0],
              ArrowUp: [-1, 0],
              ArrowLeft: [0, -1],
              ArrowRight: [0, 1],
              Enter: [event.shiftKey ? -1 : 1, 0],
              Tab: [0, event.shiftKey ? -1 : 1],
            };
            if (choices && event.altKey && event.key === "ArrowDown") {
              event.preventDefault();
              setChoosing(true);
            } else if (keys[event.key]) {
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
                input?.setSelectionRange(
                  input.value.length,
                  input.value.length,
                );
              });
            }
          }}
        >
          <div
            className="sheet-space"
            style={{
              width: SIDE + xs[cols],
              height: TOP + ys[rows],
              ...plainFont(plan),
            }}
          >
            <div className="sheet-top" style={{ height: TOP + ys[fr] }}>
              <div
                className="sheet-corner"
                data-held={fr > 0 || fc > 0 || undefined}
                style={{ width: SIDE + xs[fc] }}
              >
                {heads(0, fc - 1)}
                {numbers(0, fr - 1)}
                {pane([0, fr - 1], [0, fc - 1], "corner")}
              </div>
              <div
                className="sheet-across"
                style={{ width: xs[cols] - xs[fc] }}
              >
                {heads(c1, c2)}
                {pane([0, fr - 1], [c1, c2], "top")}
              </div>
            </div>
            <div className="sheet-body" style={{ height: ys[rows] - ys[fr] }}>
              <div
                className="sheet-left"
                data-held={fc > 0 || undefined}
                style={{ width: SIDE + xs[fc] }}
              >
                {numbers(r1, r2)}
                {pane([r1, r2], [0, fc - 1], "left")}
              </div>
              <div className="sheet-main" style={{ width: xs[cols] - xs[fc] }}>
                {pane([r1, r2], [c1, c2], "main")}
              </div>
            </div>
          </div>
        </div>
        {sheet.chart && <ChartAlone sheet={sheet} picture={picture} />}
        {editing === null && (
          <Beside
            key={key(selected.r, selected.c)}
            sheet={sheet}
            plan={plan}
            at={selected}
            grid={grid}
            frozen={{ r: fr, c: fc }}
            follow={follow}
          />
        )}
      </div>
      {foot}
    </div>
  );
}

/** Whether the same has been typed; into nothing, nothing. */
const alike = (one: Typed, other: Typed = new Map()) =>
  one.size === other.size &&
  [...one].every(([key, value]) => other.get(key) === value);

/** A workbook's cells by sheet and place, looked for once. */
const byPlace = new WeakMap<SheetModel, Map<string, Cell>>();
function cellOf(model: SheetModel, key: string) {
  let all = byPlace.get(model);
  if (!all) {
    all = new Map(
      model.sheets.flatMap((sheet) =>
        sheet.cells.map((cell): [string, Cell] => [
          `${sheet.index}:${cell[0]}:${cell[1]}`,
          cell,
        ]),
      ),
    );
    byPlace.set(model, all);
  }
  return all.get(key);
}

/** A sheet's cells as they're looked through: what's shown and what's typed in them. */
const read = new WeakMap<Sheet, [r: number, c: number, words: string][]>();

/** The cells of a sheet with some words, row by row. */
function cellsWith(sheet: Sheet, words: string, typed: Typed) {
  if (sheet.chart) return [];
  let cells = read.get(sheet);
  if (!cells) {
    cells = sheet.cells
      // What's in hidden rows and columns couldn't be shown.
      .filter(([r, c]) => sheet.heights[r] !== 0 && sheet.widths[c] !== 0)
      .map(([r, c, shown, put]): [number, number, string] => [
        r,
        c,
        [...new Set([shown, put])].map((one) => plain(one).text).join("\0"),
      ])
      .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    read.set(sheet, cells);
  }
  const all = cells.flatMap(([r, c, text]): Hits["all"] => {
    const now = typed.get(`${sheet.index}:${r}:${c}`);
    const said = now === undefined ? { text, at: null } : now;
    return places(said, words).length ? [[sheet.index, r, c]] : [];
  });
  // Those that were empty in the file.
  const known = new Set(cells.map(([r, c]) => `${r}:${c}`));
  for (const [key, text] of typed) {
    const [index, r, c] = key.split(":").map(Number);
    if (index !== sheet.index || known.has(`${r}:${c}`)) continue;
    if (places(text, words).length) all.push([index, r, c]);
  }
  return typed.size ? all.sort((a, b) => a[1] - b[1] || a[2] - b[2]) : all;
}

/** A sheet that is one chart: as large as there's room for, and not too small to read. */
function ChartAlone({
  sheet,
  picture,
}: {
  sheet: Sheet;
  picture: (part: string) => string;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const paper = useRef<HTMLDivElement>(null);
  const thing = sheet.drawings?.[0];
  useLayoutEffect(() => {
    const room = stage.current;
    const box = paper.current;
    if (!room || !box || !thing) return;
    const drawn = drawThing(thing, picture);
    box.replaceChildren(drawn);
    const wide = (thing.w * 4) / 3;
    const high = (thing.h * 4) / 3;
    const fit = () => {
      const most = Math.min(
        (room.clientWidth - 24) / wide,
        (room.clientHeight - 24) / high,
      );
      const scale = clamp(most, 0.7, 2.5);
      box.style.width = `${wide * scale}px`;
      box.style.height = `${high * scale}px`;
      drawn.style.transform = `scale(${scale})`;
    };
    const observer = new ResizeObserver(fit);
    observer.observe(room);
    fit();
    return () => observer.disconnect();
  }, [thing, picture]);
  return (
    <div
      ref={stage}
      className="sheet-alone"
      tabIndex={0}
      role="group"
      aria-label={`${sheet.name}: a chart`}
    >
      {thing ? (
        <div ref={paper} className="sheet-thing" />
      ) : (
        <p>Nothing on this sheet can be shown here.</p>
      )}
    </div>
  );
}

/** How much of a very large sheet there is to see: "20,000 of 148,312 rows". */
function told({ rows, cols, more }: Sheet) {
  const part = (count: number, of: number | undefined, what: string) =>
    of && `${count.toLocaleString()} of ${of.toLocaleString()} ${what}`;
  const parts = [
    part(rows, more?.rows, "rows"),
    part(cols, more?.cols, "columns"),
  ].filter(Boolean);
  return parts.join(" and ") || `${rows.toLocaleString()} rows`;
}

/** How many rows or columns stay in view: those the sheet freezes, if they leave room. */
function held(edges: Float64Array | undefined, wanted = 0, room: number) {
  if (!edges || !wanted) return 0;
  const count = Math.min(wanted, edges.length - 2);
  return edges[count] <= room * 0.6 ? count : 0;
}

/** Counts up when the fonts of a workbook are there: words are measured with them. */
function useFonts(model: SheetModel) {
  const [ready, setReady] = useState(0);
  const names = useMemo(() => {
    const fonts = model.styles.map((look) => look.font ?? "");
    const all = new Set([(model.plain ?? PLAIN).font, ...fonts]);
    return [...all].filter(Boolean).sort().join("|");
  }, [model]);
  useEffect(() => {
    let here = true;
    void Promise.allSettled(
      names
        .split("|")
        .map((name) => document.fonts.load(`14px ${fontStack(name)}`)),
    ).then((loaded) => {
      if (
        !here ||
        !loaded.some((one) => one.status === "fulfilled" && one.value.length)
      )
        return;
      forget();
      setReady((n) => n + 1);
    });
    return () => {
      here = false;
    };
  }, [names]);
  return ready;
}

/** What's done to the arrow and its menu isn't done to the cells they lie on (React passes a
 * menu's events on to where it was opened from). */
const stay = (event: React.SyntheticEvent) => event.stopPropagation();
const own = {
  onPointerDown: stay,
  onDoubleClick: stay,
  // Saving goes on working.
  onKeyDown: (event: React.KeyboardEvent) => {
    if (!event.ctrlKey && !event.metaKey) stay(event);
  },
};

/** The arrow beside a cell that's filled in from a list, and what there is to choose. */
function Choose({
  box,
  words,
  value,
  open,
  onOpen,
  onPick,
  after,
}: {
  box: Box;
  words: string[];
  value: string;
  open: boolean;
  onOpen: (open: boolean) => void;
  onPick: (word: string) => void;
  after: () => void;
}) {
  const arrow = useRef<HTMLButtonElement>(null);
  const { left, top, width, height } = box;
  // Outside the cell, as in Excel, or inside where the view ends.
  useLayoutEffect(() => {
    const element = arrow.current;
    const view = element?.closest(".sheet-grid")?.getBoundingClientRect();
    if (!element || !view) return;
    element.style.left = `${left + width + 1}px`;
    if (element.getBoundingClientRect().right > view.right - 2)
      element.style.left = `${left + width - 23}px`;
  }, [left, width]);
  return (
    <DropdownMenu open={open} onOpenChange={onOpen}>
      <DropdownMenuTrigger asChild>
        <button
          ref={arrow}
          type="button"
          className="sheet-choose"
          aria-label="Choose from the list"
          style={{ top: top + height - 22 }}
          {...own}
        >
          <ChevronDown aria-hidden />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        className="sheet-choices"
        {...own}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          after();
        }}
      >
        <DropdownMenuRadioGroup value={value} onValueChange={onPick}>
          {words.map((word) => (
            <DropdownMenuRadioItem key={word} value={word}>
              {word}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** What belongs to the selected cell and isn't in it: a note, or where its link leads. */
function Beside({
  sheet,
  plan,
  at,
  grid,
  frozen,
  follow,
}: {
  sheet: Sheet;
  plan: Plan;
  at: Spot;
  grid: React.RefObject<HTMLDivElement | null>;
  frozen: Spot;
  follow: (place: string) => void;
}) {
  const card = useRef<HTMLDivElement>(null);
  const said = sheet.notes?.find(([r, c]) => r === at.r && c === at.c)?.[2];
  const leads = sheet.links?.find(
    ([t, l, b, r]) => t <= at.r && b >= at.r && l <= at.c && r >= at.c,
  )?.[4];
  const shown = !!said || !!leads;
  useLayoutEffect(() => {
    const element = grid.current;
    const box = card.current;
    if (!element || !box || !shown) return;
    const stand = () => {
      const cell = boxOf(plan, at.r, at.c);
      const left =
        SIDE + cell.left - (at.c >= frozen.c ? element.scrollLeft : 0);
      const top = TOP + cell.top - (at.r >= frozen.r ? element.scrollTop : 0);
      const { clientWidth: wide, clientHeight: high } = element;
      const right = left + cell.width + 8;
      const below = top + cell.height + 6;
      const lowest = Math.max(TOP + 6, high - box.offsetHeight - 6);
      const docked = wide < 560;
      box.dataset.docked = String(docked);
      // On a phone it's at the lower end, unless the cell is there. Else beside the cell, so
      // that those under it can still be clicked; or where there's room.
      if (docked) {
        box.style.left = "8px";
        box.style.top = `${below < lowest ? lowest : TOP + 6}px`;
      } else if (right + box.offsetWidth <= wide - 8) {
        box.style.left = `${Math.max(SIDE + 6, right)}px`;
        box.style.top = `${clamp(top, TOP + 6, lowest)}px`;
      } else {
        box.style.left = `${clamp(left, 8, Math.max(8, wide - box.offsetWidth - 8))}px`;
        box.style.top = `${below < lowest ? below : Math.max(TOP + 6, top - box.offsetHeight - 6)}px`;
      }
      box.hidden = top + cell.height < TOP || top > high - 8 || left > wide - 8;
      // What's only to read lets a tap through, unless there's more of it to scroll to.
      box.dataset.still = String(
        !leads && box.scrollHeight <= box.clientHeight,
      );
    };
    stand();
    element.addEventListener("scroll", stand, { passive: true });
    return () => element.removeEventListener("scroll", stand);
  }, [plan, at, grid, frozen.r, frozen.c, shown, leads]);
  if (!shown) return null;
  const inside = leads?.startsWith("#");
  const name = inside
    ? leads!.slice(1).replace(/\$/g, "")
    : leads?.replace(/^(https?:\/\/(www\.)?|mailto:)/, "").replace(/\/$/, "");
  return (
    <div ref={card} className="sheet-beside" role="note">
      {said?.map(([text, who], n) => (
        <p key={n}>
          {who && <b>{who}</b>}
          {text}
        </p>
      ))}
      {leads &&
        (inside ? (
          <button type="button" onClick={() => follow(leads)}>
            <span>{name}</span>
          </button>
        ) : (
          <a href={leads} target="_blank" rel="noreferrer noopener">
            <span>{name}</span>
            <ArrowUpRight aria-hidden />
          </a>
        ))}
    </div>
  );
}

/** What a cell with a drafted change had before. */
function Was({
  marks,
  sheet,
  at,
}: {
  marks: NonNullable<EditorProps<SheetModel>["marks"]>;
  sheet: number;
  at: Spot;
}) {
  const mark = marks.preview.cells?.find(
    (one) => one.sheet === sheet && one.r === at.r && one.c === at.c,
  );
  if (!mark) return null;
  return (
    <span className="sheet-was">
      {mark.before ? `Was ${mark.before}` : "New"}
    </span>
  );
}

function RowsAndColumns({
  selected,
  restructure,
}: {
  selected: Spot;
  restructure: (op: GridOp["op"], at: number) => Promise<void>;
}) {
  const { r, c } = selected;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <IconButton label="Rows and columns">
          <Rows3 />
        </IconButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onSelect={() => void restructure("insert_rows", r)}>
          <ArrowUpToLine aria-hidden /> Insert a row above
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={() => void restructure("insert_rows", r + 1)}
        >
          <ArrowDownToLine aria-hidden /> Insert a row below
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={() => void restructure("insert_columns", c)}
        >
          <ArrowLeftToLine aria-hidden /> Insert a column left
        </DropdownMenuItem>
        <DropdownMenuItem
          onSelect={() => void restructure("insert_columns", c + 1)}
        >
          <ArrowRightToLine aria-hidden /> Insert a column right
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          variant="destructive"
          onSelect={() => void restructure("delete_rows", r)}
        >
          <Trash2 aria-hidden /> Delete row {r + 1}
        </DropdownMenuItem>
        <DropdownMenuItem
          variant="destructive"
          onSelect={() => void restructure("delete_columns", c)}
        >
          <Trash2 aria-hidden /> Delete column {letters(c)}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
