import type {
  ChartLine,
  SlideAxis,
  SlideChart,
  SlidePlot,
  SlideSeries,
} from "@/lib/files";
import { fontStack } from "./fonts";

/** A chart on a slide, drawn from the numbers PowerPoint keeps beside it. The server has worked
 * out its colours, its labels and the marks along its axes (slide_charts.py); here they get
 * their places, in points. */

const SVG = "http://www.w3.org/2000/svg";
type Box = { x: number; y: number; w: number; h: number };
type Point = [x: number, y: number];
type Attributes = Record<string, string | number>;

let ruler: CanvasRenderingContext2D | null = null;

class Sheet {
  readonly svg = document.createElementNS(SVG, "svg");
  private readonly family: string;

  constructor(
    w: number,
    h: number,
    readonly chart: SlideChart,
  ) {
    this.family = fontStack(chart.font) || "sans-serif";
    this.svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
    this.svg.setAttribute("class", "slide-chart");
    this.svg.setAttribute("role", "img");
    this.svg.style.color = chart.color;
    this.svg.style.fontFamily = this.family;
  }

  put(name: string, attributes: Attributes) {
    const made = document.createElementNS(SVG, name);
    for (const [key, value] of Object.entries(attributes))
      made.setAttribute(
        key,
        typeof value === "number" ? String(+value.toFixed(2)) : value,
      );
    this.svg.append(made);
    return made;
  }

  width(text: string, size: number) {
    ruler ??= document.createElement("canvas").getContext("2d");
    if (!ruler) return text.length * size * 0.5;
    ruler.font = `${size * 4}px ${this.family}`;
    return ruler.measureText(text).width / 4;
  }

  /** What stands beside a point, in letters of its own where it has them. */
  label(
    one: SlideSeries,
    text: string,
    x: number,
    y: number,
    anchor: "start" | "middle" | "end" = "middle",
    tone = "",
  ) {
    const { size = this.chart.size, bold, color } = one.label_look ?? {};
    this.text(text, x, y + size * 0.34, size, anchor, {
      ...((color || tone) && { fill: color || tone }),
      ...(bold && { "font-weight": 700 }),
    });
  }

  /** `anchor`: which part of the text stands at x. */
  text(
    text: string,
    x: number,
    y: number,
    size: number,
    anchor: "start" | "middle" | "end" = "middle",
    more: Attributes = {},
  ) {
    const made = this.put("text", {
      x,
      y,
      "font-size": size,
      "text-anchor": anchor,
      fill: "currentColor",
      ...more,
    });
    made.textContent = text;
    return made;
  }

  /** In the colour the file gives it, or in the letters' and fainter. */
  line(from: Point, to: Point, faint = 0.5, own?: ChartLine | false) {
    this.put("line", {
      x1: from[0],
      y1: from[1],
      x2: to[0],
      y2: to[1],
      stroke: own ? own.color : "currentColor",
      "stroke-opacity": own ? 1 : faint,
      "stroke-width": own ? own.width : 0.75,
    });
  }

  /** As much of a text as fits, on as many lines as it may have. */
  fitted(text: string, size: number, room: number, most: number): string[] {
    if (this.width(text, size) <= room) return [text];
    const lines: string[] = [];
    for (const word of text.split(/\s+/)) {
      const last = lines[lines.length - 1];
      const longer = last === undefined ? word : `${last} ${word}`;
      if (last !== undefined && this.width(longer, size) <= room)
        lines[lines.length - 1] = longer;
      else lines.push(word);
    }
    const kept = lines.slice(0, most);
    if (lines.length > most) kept[most - 1] += "…";
    return kept.map((line) => {
      if (this.width(line, size) <= room) return line;
      let cut = line;
      while (cut.length > 1 && this.width(`${cut}…`, size) > room)
        cut = cut.slice(0, -1);
      return `${cut}…`;
    });
  }
}

const boxed = ([x, y, w, h]: number[]): Box => ({ x, y, w, h });

export function drawChart(chart: SlideChart, w: number, h: number) {
  const sheet = new Sheet(w, h, chart);
  sheet.svg.setAttribute(
    "aria-label",
    [
      chart.title || "Chart",
      ...chart.plots.flatMap((p) => p.series.map((s) => s.name)),
    ].join(", "),
  );
  let box: Box = { x: 6, y: 6, w: w - 12, h: h - 12 };
  if (chart.title) {
    const { size, bold, color } = chart.title_look ?? {
      size: chart.size * 1.2,
      bold: true,
      color: chart.color,
    };
    const lines = sheet.fitted(chart.title, size, box.w, 2);
    lines.forEach((line, row) =>
      sheet.text(line, w / 2, box.y + size * (1 + row * 1.2), size, "middle", {
        "font-weight": bold ? 700 : 400,
        fill: color,
      }),
    );
    const high = chart.title_over ? 0 : size * (0.5 + lines.length * 1.2);
    box = { ...box, y: box.y + high, h: box.h - high };
  }
  const left = legend(sheet, chart.legend_at ? boxed(chart.legend_at) : box);
  if (!chart.legend_over && !chart.legend_at) box = left;
  const own = chart.outer ?? (chart.plots[0].kind === "pie" && chart.inner);
  if (own) box = boxed(own);
  const [first] = chart.plots;
  if (first.kind === "pie") pie(sheet, box, first);
  else if (first.kind === "radar") radar(sheet, box, first);
  else plots(sheet, box);
  return sheet.svg;
}

/** Which colour is which: beside the chart, or in rows over or under it. */
function legend(sheet: Sheet, box: Box): Box {
  const { chart } = sheet;
  const side = chart.legend;
  if (!side) return box;
  const size = chart.legend_size ?? chart.size;
  const [first] = chart.plots;
  const byPoint = first.series.length === 1 && !!first.series[0].colors;
  let entries = byPoint
    ? chart.categories.map((name, at) => ({
        name,
        color: first.series[0].colors?.[at] ?? first.series[0].color,
        line: false,
      }))
    : chart.plots.flatMap((plot) =>
        plot.series.map((one) => ({
          name: one.name,
          color: one.color,
          line: plot.kind === "line" && !!one.width,
        })),
      );
  const mark = size * 0.62;
  const gap = size * 0.45;
  const upright = side === "r" || side === "l";
  // Names beside a stack stand in its order, from the top down.
  if (upright && first.stack && !first.across && first.kind !== "line")
    entries = [...entries].reverse();
  const room = upright ? box.w * 0.36 : box.w * 0.9;
  const names = entries.map(
    (one) => sheet.fitted(one.name, size, room - mark - gap, 1)[0],
  );
  const wide = names.map((name) => mark + gap + sheet.width(name, size));
  const draw = (at: number, x: number, y: number) => {
    const { color, line } = entries[at];
    if (line)
      sheet.put("rect", {
        x,
        y: y - size * 0.4,
        width: mark,
        height: Math.max(1.5, size * 0.16),
        fill: color,
      });
    else
      sheet.put("rect", {
        x,
        y: y - size * 0.33 - mark / 2,
        width: mark,
        height: mark,
        fill: color,
      });
    sheet.text(names[at], x + mark + gap, y, size, "start");
  };
  if (upright) {
    const width = Math.max(...wide, 0);
    const pitch = Math.min(size * 1.6, box.h / Math.max(names.length, 1));
    const x = side === "r" ? box.x + box.w - width : box.x;
    let y = box.y + (box.h - pitch * names.length) / 2 + size;
    names.forEach((_, at) => {
      draw(at, x, y);
      y += pitch;
    });
    const taken = width + 10;
    return {
      ...box,
      x: side === "r" ? box.x : box.x + taken,
      w: box.w - taken,
    };
  }
  const rows: number[][] = [[]];
  let filled = 0;
  wide.forEach((width, at) => {
    if (filled && filled + width > box.w) {
      rows.push([]);
      filled = 0;
    }
    rows[rows.length - 1].push(at);
    filled += width + size * 1.2;
  });
  const high = rows.length * size * 1.5;
  let y = side === "t" ? box.y + size : box.y + box.h - high + size * 1.1;
  for (const row of rows) {
    const all =
      row.reduce((sum, at) => sum + wide[at], 0) +
      (row.length - 1) * size * 1.2;
    let x = box.x + (box.w - all) / 2;
    for (const at of row) {
      draw(at, x, y);
      x += wide[at] + size * 1.2;
    }
    y += size * 1.5;
  }
  const taken = high + size * 0.4;
  return { ...box, y: side === "t" ? box.y + taken : box.y, h: box.h - taken };
}

/* Bars, lines, areas and dots, on their axes. */

const letters = ({ look }: Partial<SlideAxis>): Attributes => ({
  ...(look?.color && { fill: look.color }),
  ...(look?.bold && { "font-weight": 700 }),
});

function plots(sheet: Sheet, box: Box) {
  const { chart } = sheet;
  const { categories } = chart;
  const lying = chart.plots.some((plot) => plot.kind === "bar" && plot.across);
  const scattered = chart.plots[0].kind === "scatter";
  const count = Math.max(
    1,
    categories.length,
    ...chart.plots.flatMap((p) => p.series.map((s) => s.values.length)),
  );
  const names = Array.from(
    { length: count },
    (_, at) => categories[at] ?? String(at + 1),
  );
  const values = chart.value ?? { ticks: [] };
  const along = chart.across ?? {};
  const second = chart.second && !chart.second.hidden ? chart.second : null;
  // Each axis is written in letters of its own: `high` along the values, `size` along the names.
  const high = values.look?.size ?? chart.size;
  const size = along.look?.size ?? chart.size;
  const widest = (texts: string[], letters: number) =>
    Math.max(0, ...texts.map((text) => sheet.width(text, letters)));
  const said = (axis: SlideAxis) => axis.ticks.map(([, text]) => text);

  // Room for the titles of the axes, for what stands left of the axis, right of it and below.
  let area = { ...box };
  const [beside, below] = lying ? [along, values] : [values, along];
  const upright = beside.title;
  const level = below.title;
  /** An axis' title: how large its letters are, and how they look. */
  const titled = ({ title_look: look }: Partial<SlideAxis>) => ({
    size: look?.size ?? chart.size,
    look: letters({ look }),
  });
  if (upright) {
    area.x += titled(beside).size * 1.6;
    area.w -= titled(beside).size * 1.6;
  }
  if (level) area.h -= titled(below).size * 1.6;
  const left = lying
    ? along.hidden
      ? 0
      : Math.min(widest(names, size), area.w * 0.34)
    : values.hidden
      ? 0
      : widest(said(values), high);
  area.x += left + 5;
  area.w -= left + 5;
  if (second)
    area.w -= widest(said(second), second.look?.size ?? chart.size) + 5;
  area.y += high * 0.5;
  area.h -= high * 0.5;
  const edges = !lying && count > 1 && chart.plots.every((one) => one.edges);
  // Somebody may have said where the plots are, and all that's written stands around them.
  if (chart.inner) area = boxed(chart.inner);
  const bottom = area.y + area.h;
  if (edges && !along.hidden && !chart.inner) {
    // The first and the last name stand under the corners.
    const [start, end] = [names[0], names[count - 1]].map((one) =>
      Math.min(sheet.width(one, size) / 2, area.w / 8),
    );
    const more = Math.max(0, start - left - 5);
    area.x += more;
    area.w -= more + end;
  }
  const slot = lying ? area.h / count : area.w / (edges ? count - 1 : count);
  let under: string[][] = [];
  let lean = 0;
  let deep = 0;
  if (!lying && !along.hidden && !scattered) {
    const words = names.flatMap((text) => text.split(/\s+/));
    // Names whose words don't fit side by side are turned, as PowerPoint turns them.
    under = names.map((text) => sheet.fitted(text, size, slot * 0.94, 3));
    lean = along.turn || 0;
    if (
      !lean &&
      (widest(words, size) > slot * 0.96 || under.some((t) => t.length > 2))
    )
      lean = -45;
    if (lean) {
      const steep = Math.sin((Math.abs(lean) * Math.PI) / 180);
      const room = chart.inner
        ? box.y + box.h - bottom - size * 0.6
        : area.h * 0.36;
      under = names.map((text) =>
        sheet.fitted(text, size, Math.max(room / steep, size * 3), 1),
      );
      deep = widest(under.flat(), size) * steep + size * 1.2;
    } else
      deep =
        Math.max(1, ...under.map((lines) => lines.length)) * size * 1.2 + 4;
  } else if (lying && !values.hidden) deep = high * 1.5;
  else if (!lying && !along.hidden) deep = size * 1.5;
  if (!chart.inner) area.h -= deep;
  if (upright) {
    const { size, look } = titled(beside);
    const x = chart.inner
      ? Math.max(size, area.x - left - 5 - size * 0.6)
      : box.x + size;
    const y = area.y + area.h / 2;
    sheet.text(upright, x, y, size, "middle", {
      ...look,
      transform: `rotate(-90 ${x} ${y})`,
    });
  }
  if (level) {
    const { size, look } = titled(below);
    const y = chart.inner ? area.y + area.h + deep + size : box.y + box.h;
    sheet.text(
      level,
      area.x + area.w / 2,
      Math.min(y, box.y + box.h) - size * 0.2,
      size,
      "middle",
      look,
    );
  }

  const reach = (ticks: SlideAxis["ticks"]): [number, number] => [
    ticks[0]?.[0] ?? 0,
    ticks[ticks.length - 1]?.[0] ?? 1,
  ];
  const measure = (
    [low, top]: [number, number],
    from: number,
    length: number,
    back = false,
  ) => {
    const span = top - low || 1;
    return (value: number) =>
      from + (back ? 1 - (value - low) / span : (value - low) / span) * length;
  };
  // Values go up, or to the right when the bars lie.
  const range = reach(values.ticks);
  const at = lying
    ? measure(range, area.x, area.w, values.back)
    : measure(range, area.y + area.h, -area.h, values.back);
  const at2 = second
    ? measure(reach(second.ticks), area.y + area.h, -area.h, second.back)
    : at;

  const written = letters(values);
  for (const [value, text] of values.ticks) {
    const place = at(value);
    if (values.grid)
      sheet.line(
        lying ? [place, area.y] : [area.x, place],
        lying ? [place, area.y + area.h] : [area.x + area.w, place],
        0.18,
        values.grid_line,
      );
    if (values.hidden) continue;
    if (lying) {
      const y = area.y + area.h + high * 1.35;
      sheet.text(text, place, y, high, "middle", written);
    } else
      sheet.text(text, area.x - 5, place + high * 0.34, high, "end", written);
  }
  if (second) {
    const { size = chart.size } = second.look ?? {};
    for (const [value, text] of second.ticks) {
      const y = at2(value) + size * 0.34;
      sheet.text(text, area.x + area.w + 5, y, size, "start", letters(second));
    }
  }

  let place = (index: number) => {
    const share = edges ? index / (count - 1) : (index + 0.5) / count;
    if (lying) {
      // The first one stands at the bottom, unless the axis is turned round.
      return along.back
        ? area.y + share * area.h
        : area.y + (1 - share) * area.h;
    }
    return along.back ? area.x + (1 - share) * area.w : area.x + share * area.w;
  };
  const marked = letters(along);
  if (scattered) {
    const ticks = along.ticks ?? [];
    const x = measure(reach(ticks), area.x, area.w, along.back);
    place = x;
    if (along.grid)
      for (const [value] of ticks) {
        const at = x(value);
        const line = along.grid_line;
        sheet.line([at, area.y], [at, area.y + area.h], 0.18, line);
      }
    if (!along.hidden)
      for (const [value, text] of ticks) {
        const y = area.y + area.h + size * 1.35;
        sheet.text(text, x(value), y, size, "middle", marked);
      }
  } else if (!along.hidden) {
    // When they'd run into each other, only every second or third has its name.
    const pitch = lying ? area.h / count : slot;
    const every = Math.ceil(
      lying || lean
        ? (size * 1.15) / pitch
        : widest(under.flat(), size) / (pitch * 1.02),
    );
    names.forEach((text, index) => {
      if (index % every) return;
      if (lying) {
        const [line] = sheet.fitted(text, size, left, 1);
        const y = place(index) + size * 0.34;
        sheet.text(line, area.x - 5, y, size, "end", marked);
      } else if (lean) {
        const steep = Math.abs(lean) > 70;
        const [x, y] = [
          place(index) + size * (steep ? 0.34 : 0.3) * (lean < 0 ? 1 : -1),
          area.y + area.h + size * (steep ? 0.5 : 0.9),
        ];
        sheet.text(under[index][0], x, y, size, lean < 0 ? "end" : "start", {
          ...marked,
          transform: `rotate(${lean} ${x} ${y})`,
        });
      } else
        under[index].forEach((line, row) => {
          const y = area.y + area.h + size * (1.35 + row * 1.2);
          sheet.text(line, place(index), y, size, "middle", marked);
        });
    });
  }

  // Areas lie at the back, then bars, then lines and dots.
  const order = ["area", "bar", "line", "scatter"];
  const drawn = [...chart.plots].sort(
    (a, b) => order.indexOf(a.kind) - order.indexOf(b.kind),
  );
  /** Where an axis crosses the other: at zero, or at the end that's nearest to it. */
  const crossing = ({ at = 0 }: Partial<SlideAxis>, [low, top]: Point) =>
    at === "min" ? low : at === "max" ? top : Math.min(Math.max(at, low), top);
  const zero = crossing(along, range);
  for (const plot of drawn) {
    const to = plot.second ? at2 : at;
    if (plot.kind === "bar")
      bars(sheet, area, plot, count, place, to, plot.second ? 0 : zero);
    else if (plot.kind === "area") areas(sheet, plot, count, place, to, zero);
    else lines(sheet, plot, place, to);
  }
  // The line the values stand on.
  if (along.line !== false && (!along.hidden || !lying)) {
    const base = at(zero);
    sheet.line(
      lying ? [base, area.y] : [area.x, base],
      lying ? [base, area.y + area.h] : [area.x + area.w, base],
      0.5,
      along.line,
    );
  }
  if (values.line !== false && !values.hidden) {
    const start = lying ? area.y + area.h : area.x;
    const base = scattered
      ? place(crossing(values, reach(along.ticks ?? [])))
      : start;
    sheet.line(
      lying ? [area.x, base] : [base, area.y],
      lying ? [area.x + area.w, base] : [base, area.y + area.h],
      0.5,
      values.line,
    );
  }
}

const edged = ({ edge }: SlideSeries): Attributes =>
  edge ? { stroke: edge.color, "stroke-width": edge.width } : {};

/** Where each value of a stack begins and ends. */
function stacked(plot: SlidePlot, count: number): [number, number][][] {
  const total = Array.from({ length: count }, (_, at) =>
    plot.series.reduce((sum, one) => sum + Math.abs(one.values[at] ?? 0), 0),
  );
  const up = new Array<number>(count).fill(0);
  const down = new Array<number>(count).fill(0);
  return plot.series.map((one) =>
    Array.from({ length: count }, (_, at) => {
      const raw = one.values[at] ?? 0;
      const value = plot.stack === "share" ? raw / (total[at] || 1) : raw;
      const side = value < 0 ? down : up;
      const from = side[at];
      side[at] += value;
      return [from, side[at]];
    }),
  );
}

function bars(
  sheet: Sheet,
  area: Box,
  plot: SlidePlot,
  count: number,
  place: (index: number) => number,
  at: (value: number) => number,
  zero: number,
) {
  const { series, across = false, gap = 1.5, overlap = 0 } = plot;
  const slot = (across ? area.h : area.w) / count;
  const beside = plot.stack ? 1 : series.length;
  const thick = slot / (beside - (beside - 1) * overlap + gap);
  const group = thick * (beside - (beside - 1) * overlap);
  const stack = plot.stack ? stacked(plot, count) : null;
  series.forEach((one, index) => {
    for (let n = 0; n < count; n++) {
      const value = one.values[n];
      if (value === null || value === undefined) continue;
      const [from, to] = stack ? stack[index][n] : [zero, value];
      const step = plot.stack ? 0 : index * thick * (1 - overlap);
      // Lying bars of a group go from the bottom up, as their categories do.
      const start = across
        ? place(n) + group / 2 - step - thick
        : place(n) - group / 2 + step;
      const [low, high] = [at(from), at(to)].sort((a, b) => a - b);
      sheet.put("rect", {
        ...(across
          ? { x: low, y: start, width: high - low, height: thick }
          : { x: start, y: low, width: thick, height: high - low }),
        fill: one.colors?.[n] ?? one.color,
        ...edged(one),
      });
      const label = one.labels?.[n];
      if (!label) continue;
      const middle = start + thick / 2;
      const inner = !!plot.stack;
      const tone = inner ? on(one.colors?.[n] ?? one.color) : "";
      const size = one.label_look?.size ?? sheet.chart.size;
      if (across)
        sheet.label(
          one,
          label,
          inner ? (low + high) / 2 : value < 0 ? low - 3 : high + 3,
          middle,
          inner ? "middle" : value < 0 ? "end" : "start",
          tone,
        );
      else
        sheet.label(
          one,
          label,
          middle,
          inner
            ? (low + high) / 2
            : value < 0
              ? high + size * 0.66
              : low - size * 0.34 - 3,
          "middle",
          tone,
        );
    }
  });
}

function areas(
  sheet: Sheet,
  plot: SlidePlot,
  count: number,
  place: (index: number) => number,
  at: (value: number) => number,
  zero: number,
) {
  const stack = plot.stack ? stacked(plot, count) : null;
  plot.series.forEach((one, index) => {
    const ends = Array.from({ length: count }, (_, n): [number, number] =>
      stack ? stack[index][n] : [zero, one.values[n] ?? 0],
    );
    const over = ends.map(
      ([, to], n) => `${place(n).toFixed(2)} ${at(to).toFixed(2)}`,
    );
    const back = ends
      .map(([from], n) => `${place(n).toFixed(2)} ${at(from).toFixed(2)}`)
      .reverse();
    sheet.put("path", {
      d: `M${[...over, ...back].join("L")}Z`,
      fill: one.color,
      "fill-opacity": plot.stack ? 1 : 0.85,
    });
  });
}

function lines(
  sheet: Sheet,
  plot: SlidePlot,
  place: (index: number) => number,
  at: (value: number) => number,
) {
  const stack = plot.stack
    ? stacked(plot, Math.max(...plot.series.map((s) => s.values.length)))
    : null;
  plot.series.forEach((one, index) => {
    const dots = one.values.map((value, n): Point | null =>
      value === null
        ? null
        : [
            place(one.x ? (one.x[n] ?? 0) : n),
            at(stack ? stack[index][n][1] : value),
          ],
    );
    if (one.width) {
      // A value that's missing leaves a gap.
      const parts: Point[][] = [[]];
      for (const dot of dots)
        if (dot) parts[parts.length - 1].push(dot);
        else parts.push([]);
      sheet.put("path", {
        d: parts
          .filter((part) => part.length > 1)
          .map((part) => (one.smooth ? curve(part) : `M${part.join("L")}`))
          .join(""),
        fill: "none",
        stroke: one.color,
        "stroke-width": one.width,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      });
    }
    dots.forEach((dot, n) => {
      if (!dot) return;
      if (one.dot)
        sheet.put("circle", {
          cx: dot[0],
          cy: dot[1],
          r: Math.max(one.dot, (one.width ?? 0) * 0.9),
          fill: one.colors?.[n] ?? one.color,
        });
      const label = one.labels?.[n];
      if (label) {
        const { size = sheet.chart.size } = one.label_look ?? {};
        sheet.label(one, label, dot[0], dot[1] - size * 0.94);
      }
    });
  });
}

/** Through every point, without corners. */
function curve(dots: Point[]) {
  let d = `M${dots[0].join(" ")}`;
  for (let n = 0; n < dots.length - 1; n++) {
    const [before, from, to, after] = [
      dots[n - 1] ?? dots[n],
      dots[n],
      dots[n + 1],
      dots[n + 2] ?? dots[n + 1],
    ];
    const one = [0, 1].map((i) => from[i] + (to[i] - before[i]) / 6);
    const two = [0, 1].map((i) => to[i] - (after[i] - from[i]) / 6);
    d += `C${[...one, ...two, ...to].map((v) => v.toFixed(2)).join(" ")}`;
  }
  return d;
}

/* Shares of a whole. */

function pie(sheet: Sheet, box: Box, plot: SlidePlot) {
  const { categories } = sheet.chart;
  const first = plot.series[0];
  // Labels beside the slices need room around them.
  const beside = !plot.hole && first?.label_at === "out" && !!first.labels;
  const size = first?.label_look?.size ?? sheet.chart.size;
  const around = beside ? size * 1.7 : 4;
  const radius = Math.max(4, Math.min(box.w, box.h) / 2 - around);
  const [cx, cy] = [box.x + box.w / 2, box.y + box.h / 2];
  const hole = plot.hole ? radius * plot.hole : 0;
  const rings = plot.hole ? plot.series.length : 1;
  const ring = (radius - hole) / rings;
  plot.series.slice(0, rings).forEach((one, index) => {
    const outer = plot.hole ? hole + ring * (index + 1) : radius;
    const inner = plot.hole ? outer - ring : 0;
    const total =
      one.values.reduce<number>(
        (sum, value) => sum + Math.abs(value ?? 0),
        0,
      ) || 1;
    let angle = (((plot.turn ?? 0) - 90) * Math.PI) / 180;
    const spot = (turn: number, far: number): Point => [
      cx + far * Math.cos(turn),
      cy + far * Math.sin(turn),
    ];
    one.values.forEach((value, n) => {
      const share = Math.abs(value ?? 0) / total;
      if (!share) return;
      const end = angle + share * Math.PI * 2;
      const color = one.colors?.[n] ?? one.color;
      const large = share > 0.5 ? 1 : 0;
      const slice =
        share > 0.9999
          ? // The whole of it: an arc from a point to itself draws nothing.
            circle(cx, cy, outer) + (inner ? circle(cx, cy, inner) : "")
          : `M${spot(angle, outer).join(" ")}A${outer} ${outer} 0 ${large} 1 ${spot(end, outer).join(" ")}` +
            (inner
              ? `L${spot(end, inner).join(" ")}A${inner} ${inner} 0 ${large} 0 ${spot(angle, inner).join(" ")}Z`
              : `L${cx} ${cy}Z`);
      const made = sheet.put("path", {
        d: slice,
        fill: color,
        "fill-rule": "evenodd",
        stroke: "#fff",
        "stroke-width": 1,
        ...edged(one),
      });
      const title = document.createElementNS(SVG, "title");
      title.textContent = categories[n] ?? "";
      made.append(title);
      const label = one.labels?.[n];
      if (label) {
        const middle = (angle + end) / 2;
        const far = inner ? (inner + outer) / 2 : outer * 0.68;
        const [x, y] = spot(middle, beside ? outer + size * 0.8 : far);
        const side = Math.abs(Math.cos(middle)) < 0.35 ? 0 : x - cx;
        sheet.label(
          one,
          label,
          x,
          y,
          !beside || !side ? "middle" : side > 0 ? "start" : "end",
          beside ? undefined : on(color),
        );
      }
      angle = end;
    });
  });
}

const circle = (x: number, y: number, r: number) =>
  `M${x - r} ${y}A${r} ${r} 0 1 1 ${x + r} ${y}A${r} ${r} 0 1 1 ${x - r} ${y}Z`;

/* Values on spokes. */

function radar(sheet: Sheet, box: Box, plot: SlidePlot) {
  const { size, categories, value } = sheet.chart;
  const count = Math.max(
    3,
    categories.length,
    ...plot.series.map((one) => one.values.length),
  );
  const [cx, cy] = [box.x + box.w / 2, box.y + box.h / 2];
  const radius = Math.max(8, Math.min(box.w, box.h) / 2 - size * 1.8);
  const ticks = value?.ticks ?? [];
  const top = ticks[ticks.length - 1]?.[0] || 1;
  const spot = (n: number, far: number): Point => {
    const turn = (n / count) * Math.PI * 2 - Math.PI / 2;
    return [cx + far * Math.cos(turn), cy + far * Math.sin(turn)];
  };
  const around = (far: (n: number) => number) =>
    `M${Array.from({ length: count }, (_, n) => spot(n, far(n)).join(" ")).join("L")}Z`;
  for (const [at] of ticks)
    if (at)
      sheet.put("path", {
        d: around(() => (radius * at) / top),
        fill: "none",
        stroke: "currentColor",
        "stroke-opacity": 0.2,
        "stroke-width": 0.75,
      });
  for (let n = 0; n < count; n++) {
    sheet.line([cx, cy], spot(n, radius), 0.2);
    const [x, y] = spot(n, radius + size * 0.8);
    sheet.text(
      categories[n] ?? "",
      x,
      y + size * 0.34,
      size,
      Math.abs(x - cx) < 4 ? "middle" : x < cx ? "end" : "start",
    );
  }
  if (!value?.hidden)
    for (const [at, text] of ticks)
      sheet.text(
        text,
        cx - 4,
        cy - (radius * at) / top + size * 0.34,
        size * 0.9,
        "end",
        { "fill-opacity": 0.7 },
      );
  for (const one of plot.series) {
    const far = (n: number) => (radius * Math.max(0, one.values[n] ?? 0)) / top;
    sheet.put("path", {
      d: around(far),
      fill: plot.filled ? one.color : "none",
      stroke: one.color,
      "stroke-width": one.width || 2,
      "stroke-linejoin": "round",
    });
  }
}

/** Black or white, whichever is read more easily on a colour. */
function on(color: string) {
  const parts = /^#(..)(..)(..)/.exec(color)?.slice(1);
  if (!parts) return "currentColor";
  const [r, g, b] = parts.map((part) => {
    const c = parseInt(part, 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.4 ? "#1f2328" : "#fff";
}
