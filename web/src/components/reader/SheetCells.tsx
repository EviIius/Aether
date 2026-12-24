import { memo, useLayoutEffect, useRef, type CSSProperties } from "react";
import type { CellLine, CellLook, SheetThing } from "@/lib/files";
import { fontStack } from "./paragraphs";
import { drawThing } from "./slide";
import { SheetIcon } from "./SheetIcon";
import {
  borders,
  boxOf,
  fontOf,
  grounds,
  lineStyle,
  lineWidth,
  mergedLook,
  wordsOf,
  written,
  type Box,
  type Grid,
  type Lines,
  type Plan,
  type Written,
} from "./sheet";

/* The cells of a sheet in view, drawn from what sheet.ts works out. Everything stands at its
   place on the sheet; what a pane shows of it is up to SheetView.tsx. Grounds lie under all
   lines, and lines under all words, whichever row they're in (sheet.css). */

const place = ({ left, top, width, height }: Box): CSSProperties => ({
  left,
  top,
  width,
  height,
});

const side = (line?: CellLine) =>
  line ? `${lineWidth(line)}px ${lineStyle(line[0])} ${line[1]}` : undefined;

function Border({ lines }: { lines: Lines }) {
  const { l, r, t, b, dd, du } = lines.border;
  const across = (line: CellLine, from: string, to: string) => (
    <line
      x1="0"
      y1={from}
      x2="100%"
      y2={to}
      stroke={line[1]}
      strokeWidth={lineWidth(line)}
    />
  );
  return (
    <>
      <i
        className="sheet-line"
        style={{
          ...place(lines),
          borderLeft: side(l),
          borderRight: side(r),
          borderTop: side(t),
          borderBottom: side(b),
        }}
      />
      {(dd || du) && (
        <svg className="sheet-line" style={place(lines)} aria-hidden>
          {dd && across(dd, "0", "100%")}
          {du && across(du, "100%", "0")}
        </svg>
      )}
    </>
  );
}

const JUSTIFY = {
  left: "flex-start",
  center: "center",
  right: "flex-end",
  justify: "flex-start",
};

function decorated(look: CellLook) {
  const lines = [look.u && "underline", look.s && "line-through"];
  const kind = look.double ? " double" : "";
  return lines.some(Boolean)
    ? lines.filter(Boolean).join(" ") + kind
    : undefined;
}

function letters(look: CellLook, grid: Grid, zoom: number): CSSProperties {
  const small = look.script ? 0.65 : 1;
  return {
    fontFamily: look.font ? fontStack(look.font) : undefined,
    fontSize:
      look.size || look.script
        ? ((look.size ?? grid.plain.size) * 4 * zoom * small) / 3
        : undefined,
    fontWeight: look.b === undefined ? undefined : look.b ? 700 : 400,
    fontStyle: look.i === undefined ? undefined : look.i ? "italic" : "normal",
    textDecoration: decorated(look),
    color: look.color,
    verticalAlign: look.script
      ? look.script === "sup"
        ? "super"
        : "sub"
      : undefined,
  };
}

/** One cell's words, with its bar and its icon. */
function Words({
  one,
  plan,
  edited,
  mark,
}: {
  one: Written;
  plan: Plan;
  edited?: boolean;
  mark?: string;
}) {
  const { look, more, align } = one;
  const { zoom } = plan;
  const { bar } = more;
  const box = one.over ? { ...one.box, ...one.over } : one.box;
  const pad = (look.indent ?? 0) * 9 * zoom;
  const turn = look.turn;
  const style: CSSProperties = {
    ...place(box),
    ...letters(look, plan, zoom),
    justifyContent: one.gap ? "space-between" : JUSTIFY[align],
    alignItems:
      look.valign === "top"
        ? "flex-start"
        : look.valign === "center"
          ? "center"
          : undefined,
    textAlign: look.wrap || turn ? align : undefined,
    paddingLeft: align !== "right" ? 3 * zoom + pad : undefined,
    paddingRight: align === "right" ? 4 * zoom + pad : undefined,
    color: more.c ?? look.color,
  };
  if (one.squeeze)
    style.fontSize =
      ((look.size ?? plan.plain.size) * 4 * zoom * one.squeeze) / 3;
  return (
    <div
      className="sheet-cell"
      data-wrap={look.wrap || undefined}
      data-leaning={
        (turn && turn !== 255 && Math.abs(turn) !== 90) || undefined
      }
      data-formula={one.formula || undefined}
      data-edited={edited || undefined}
      data-mark={mark}
      style={style}
    >
      {bar && (
        <span
          className="sheet-meter"
          data-flat={bar.flat || undefined}
          data-back={bar.back || undefined}
          style={
            {
              left: `${bar.from}%`,
              width: `${bar.to - bar.from}%`,
              "--meter": bar.color,
              boxShadow: bar.edge && `inset 0 0 0 1px ${bar.edge}`,
            } as CSSProperties
          }
        />
      )}
      {bar?.axis !== undefined && (
        <span className="sheet-axis" style={{ left: `${bar.axis}%` }} />
      )}
      {more.icon && <SheetIcon icon={more.icon} />}
      {one.gap ? (
        <>
          <span>{one.gap[0]}</span>
          <span>{one.gap[1]}</span>
        </>
      ) : turn ? (
        <Turned turn={turn} one={one} plan={plan} />
      ) : more.runs && !one.formula ? (
        <span>
          {more.runs.map(([text, own], n) => (
            <span key={n} style={letters(own, plan, zoom)}>
              {look.wrap ? text : text.replace(/\n/g, "")}
            </span>
          ))}
        </span>
      ) : (
        one.text && <span>{one.text}</span>
      )}
    </div>
  );
}

function Turned({
  turn,
  one: { text, look, align, box },
  plan,
}: {
  turn: number;
  one: Written;
  plan: Plan;
}) {
  if (turn === 255)
    return (
      <span className="sheet-turned" data-stacked>
        {text}
      </span>
    );
  if (Math.abs(turn) === 90)
    return (
      <span
        className="sheet-turned"
        style={turn > 0 ? { rotate: "180deg" } : undefined}
      >
        {text}
      </span>
    );
  // It stands on its lower corner, so that all of it is where the cell's words belong.
  const angle = (Math.abs(turn) * Math.PI) / 180;
  const font = fontOf(plan, look);
  const wide = plan.measure(text, font) * plan.zoom * Math.cos(angle);
  const high =
    (look.size ?? plan.plain.size) * 1.63 * plan.zoom * Math.sin(angle);
  const spare = box.width - wide - high;
  const from =
    (align === "center" ? spare / 2 : align === "right" ? spare - 3 : 3) +
    (turn > 0 ? high : wide);
  return (
    <span
      className="sheet-leaning"
      style={{
        [turn > 0 ? "left" : "right"]: turn > 0 ? from : box.width - from,
        transform: `rotate(${-turn}deg)`,
        transformOrigin: turn > 0 ? "0 100%" : "100% 100%",
      }}
    >
      {text}
    </span>
  );
}

/** What was typed into a row's cells, and how drafted changes mark them, as text: a row whose
 * text is the same needn't be drawn again. */
export type RowEdits = string | undefined;
type Kept = { typed: [number, string][]; marks: [number, string][] };

export const kept = (row: Kept): RowEdits =>
  row.typed.length || row.marks.length ? JSON.stringify(row) : undefined;

const SheetRow = memo(function SheetRow({
  plan,
  r,
  c1,
  c2,
  edits,
}: {
  plan: Plan;
  r: number;
  c1: number;
  c2: number;
  edits: RowEdits;
}) {
  const { typed, marks }: Kept = edits
    ? (JSON.parse(edits) as Kept)
    : { typed: [], marks: [] };
  const fresh = new Map(typed);
  const marked = new Map(marks);
  const words = wordsOf(plan, r, c1, c2, fresh);
  const lines = borders(plan, r, c1, c2);
  const bare = marks.filter(
    ([c]) => c >= c1 && c <= c2 && !words.some((one) => one.c === c),
  );
  return (
    <>
      {plan.sheet.grid !== false &&
        words.map(
          (one) =>
            // The grid makes way for words that run over it.
            one.over && (
              <i
                key={`o${one.c}`}
                className="sheet-over"
                style={{
                  left: one.over.left,
                  width: one.over.width - 1,
                  top: one.box.top,
                  height: one.box.height - 1,
                }}
              />
            ),
        )}
      {grounds(plan, r, c1, c2).map((one) => (
        <i
          key={one.left}
          className="sheet-ground"
          style={{
            left: one.left - 1,
            top: one.top - 1,
            width: one.width + 1,
            height: one.height + 1,
            background: one.fill,
          }}
        />
      ))}
      {lines.map((one) => (
        <Border key={one.left} lines={one} />
      ))}
      {words.map((one) => (
        <Words
          key={one.c}
          one={one}
          plan={plan}
          edited={fresh.has(one.c)}
          mark={marked.get(one.c)}
        />
      ))}
      {bare.map(([c, mark]) => (
        <div
          key={`m${c}`}
          className="sheet-cell"
          data-mark={mark}
          style={{
            left: plan.xs[c],
            top: plan.ys[r],
            width: plan.xs[c + 1] - plan.xs[c],
            height: plan.ys[r + 1] - plan.ys[r],
          }}
        />
      ))}
    </>
  );
});

/** A merged cell, drawn whole also when it begins above or beside what's in view. */
const SheetSpan = memo(function SheetSpan({
  plan,
  span,
  edits,
}: {
  plan: Plan;
  span: [number, number, number, number];
  edits: RowEdits;
}) {
  const { box, fill, lines } = mergedLook(plan, span);
  const [r, c] = span;
  if (!box.width || !box.height) return null;
  const row = edits ? (JSON.parse(edits) as Kept) : undefined;
  const typed = row?.typed.find(([at]) => at === c)?.[1];
  const mark = row?.marks.find(([at]) => at === c)?.[1];
  const cell = plan.cells.get(`${r}:${c}`) ?? [r, c, "", "", -1, "s"];
  const one = written(plan, cell as Parameters<typeof written>[1], typed);
  const open = !fill && plan.sheet.grid !== false ? 1 : 0;
  return (
    <>
      <i
        className="sheet-ground"
        style={{
          left: box.left - 1 + open,
          top: box.top - 1 + open,
          width: box.width + 1 - 2 * open,
          height: box.height + 1 - 2 * open,
          background: fill ?? "#fff",
        }}
      />
      {lines && <Border lines={lines} />}
      {one ? (
        <Words one={one} plan={plan} edited={typed !== undefined} mark={mark} />
      ) : (
        mark && (
          <div className="sheet-cell" data-mark={mark} style={place(box)} />
        )
      )}
    </>
  );
});

/** A part of a sheet: its grid, its cells, and what lies on them. */
export function SheetPart({
  plan,
  r1,
  r2,
  c1,
  c2,
  edits,
  picture,
  holds,
}: {
  plan: Plan;
  r1: number;
  r2: number;
  c1: number;
  c2: number;
  edits: Map<number, RowEdits>;
  picture: (part: string) => string;
  /** Whether a thing that hangs from a cell belongs to this part. */
  holds: (r: number, c: number) => boolean;
}) {
  const { xs, ys, sheet } = plan;
  const rows: number[] = [];
  for (let r = r1; r <= r2; r++) if (ys[r + 1] > ys[r]) rows.push(r);
  const lines: React.ReactNode[] = [];
  if (sheet.grid !== false) {
    const top = ys[r1];
    const height = ys[r2 + 1] - top;
    const left = xs[c1];
    const width = xs[c2 + 1] - left;
    for (let c = c1; c <= c2; c++)
      if (xs[c + 1] > xs[c])
        lines.push(
          <i
            key={`c${c}`}
            className="sheet-rule"
            style={{ left: xs[c + 1] - 1, top, width: 1, height }}
          />,
        );
    for (const r of rows)
      lines.push(
        <i
          key={`r${r}`}
          className="sheet-rule"
          style={{ top: ys[r + 1] - 1, left, height: 1, width }}
        />,
      );
  }
  const spans = sheet.merged.filter(
    ([t, l, b, r]) => t <= r2 && b >= r1 && l <= c2 && r >= c1,
  );
  return (
    <>
      {lines}
      {rows.map((r) => (
        <SheetRow
          key={r}
          plan={plan}
          r={r}
          c1={c1}
          c2={c2}
          edits={edits.get(r)}
        />
      ))}
      {spans.map((span) => (
        <SheetSpan
          key={`${span[0]}:${span[1]}`}
          plan={plan}
          span={span}
          edits={edits.get(span[0])}
        />
      ))}
      {sheet.notes?.map(([r, c]) => {
        if (r < r1 || r > r2 || c < c1 || c > c2 || ys[r + 1] === ys[r])
          return null;
        const { left, top, width } = boxOf(plan, r, c);
        return (
          <i
            key={`n${r}:${c}`}
            className="sheet-noted"
            style={{ left: left + width - 1, top }}
          />
        );
      })}
      {sheet.drawings?.map(
        (thing, n) =>
          holds(thing.at[0], thing.at[2]) && (
            <Thing key={n} thing={thing} plan={plan} picture={picture} />
          ),
      )}
    </>
  );
}

/** A chart, a picture or shapes, hanging from their cell. */
const Thing = memo(function Thing({
  thing,
  plan,
  picture,
}: {
  thing: SheetThing;
  plan: Plan;
  picture: (part: string) => string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [r, down, c, across] = thing.at;
  const { xs, ys, zoom } = plan;
  useLayoutEffect(() => {
    box.current?.replaceChildren(drawThing(thing, picture));
  }, [thing, picture]);
  return (
    <div
      ref={box}
      className="sheet-thing"
      style={{
        left: xs[Math.min(c, plan.cols)] + across * zoom,
        top: ys[Math.min(r, plan.rows)] + down * zoom,
        transform: zoom === 1 ? undefined : `scale(${zoom})`,
      }}
    />
  );
});

/** The font of a sheet's plain cells, for the element that holds them all. */
export const plainFont = (plan: Plan): CSSProperties => ({
  font: fontOf(plan, {}, plan.zoom),
  lineHeight: 1.22,
  color: plan.plain.color,
});
