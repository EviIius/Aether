/** Where things stand on a slide, and what becomes of that when one is pulled: by itself or by one
 * of its sides, turned or not. All in points of the slide. */

/** From its top left, before it's turned about its middle. */
export type Box = { x: number; y: number; w: number; h: number; turn: number };
/** The side or the corner it's pulled by: to the left or the top, not at all, or the other way. */
export type Grip = readonly [-1 | 0 | 1, -1 | 0 | 1];
export type Step = readonly [number, number];
/** The upright box around something. */
export type Edges = { x: Span; y: Span };
type Span = readonly [number, number];
type Way = keyof Edges;

/** Nothing is made smaller than this. */
export const LEAST = 6;
const ROUND = [0, 45, 90, 135, 180, 225, 270, 315, 360];

const round = (value: number) => Math.round(value * 100) / 100;

/** A step as somebody sees it that's turned with a thing, or the other way round. */
function turned([x, y]: Step, degrees: number): Step {
  const turn = (degrees * Math.PI) / 180;
  const [cos, sin] = [Math.cos(turn), Math.sin(turn)];
  return [x * cos - y * sin, x * sin + y * cos];
}

export const middleOf = ({ x, y, w, h }: Box): Step => [x + w / 2, y + h / 2];

/** The box of another size, with the side or corner opposite the one that's pulled where it was,
 * or its middle. */
export function sized(
  box: Box,
  [right, down]: Grip,
  [wide, high]: Step,
  middle = false,
): Box {
  const w = Math.max(LEAST, wide);
  const h = Math.max(LEAST, high);
  // The middle goes half as far as the side that's pulled.
  const go: Step = middle
    ? [0, 0]
    : turned([((w - box.w) * right) / 2, ((h - box.h) * down) / 2], box.turn);
  const [x, y] = middleOf(box);
  return {
    x: round(x + go[0] - w / 2),
    y: round(y + go[1] - h / 2),
    w: round(w),
    h: round(h),
    turn: box.turn,
  };
}

/** What something is like that's been pulled so far by a side or a corner. `keep`: as wide for its
 * height as before. */
export function pulled(
  box: Box,
  grip: Grip,
  step: Step,
  { keep = false, middle = false } = {},
): Box {
  const own = turned(step, -box.turn);
  const twice = middle ? 2 : 1;
  const wide = own[0] * grip[0] * twice;
  const high = own[1] * grip[1] * twice;
  if (!keep || !grip[0] || !grip[1])
    return sized(box, grip, [box.w + wide, box.h + high], middle);
  // As far as it's been pulled along its diagonal.
  const { w, h } = box;
  const least = Math.max(LEAST / w, LEAST / h);
  const share = Math.max(
    least,
    1 + (wide * w + high * h) / (w * w + h * h || 1),
  );
  return sized(box, grip, [w * share, h * share], middle);
}

/** The upright box around one that may be turned. */
export function edgesOf(box: Box): Edges {
  const [x, y] = middleOf(box);
  const corners = [
    turned([box.w / 2, box.h / 2], box.turn),
    turned([box.w / 2, -box.h / 2], box.turn),
  ];
  const [wide, high] = [0, 1].map((way) =>
    Math.max(...corners.map((one) => Math.abs(one[way]!))),
  ) as [number, number];
  return { x: [x - wide, x + wide], y: [y - high, y + high] };
}

/** How far a thing is turned that's held at `from` and pulled to `to`. Near to a round number of
 * degrees it's that; with `steps` it only goes to every fifteenth. */
export function turnedTo(box: Box, from: Step, to: Step, steps = false) {
  const [x, y] = middleOf(box);
  const angle = ([a, b]: Step) =>
    (Math.atan2(b - y, a - x) * 180) / Math.PI + 720;
  const turn = (box.turn + angle(to) - angle(from) + 720) % 360;
  if (steps) return (Math.round(turn / 15) * 15) % 360;
  const near = ROUND.find((one) => Math.abs(one - turn) < 3);
  return near === undefined ? Math.round(turn) % 360 : near % 360;
}

/* Lines somebody drew. */

/** Where a line begins and where it ends. It goes from its top left to its bottom right, unless
 * it's flipped. */
export function endsOf(box: Box, flip: string): [Step, Step] {
  const { w, h, turn } = box;
  const [x, y] = middleOf(box);
  const right = flip.includes("h") ? -w / 2 : w / 2;
  const down = flip.includes("v") ? -h / 2 : h / 2;
  const [a, b] = turned([right, down], turn);
  return [
    [x - a, y - b],
    [x + a, y + b],
  ];
}

/** The box of a line from one point to another. */
export function between([a, b]: Step, [c, d]: Step, turn: number) {
  const [right, down] = turned([c - a, d - b], -turn);
  const [w, h] = [Math.abs(right), Math.abs(down)];
  const box: Box = {
    x: round((a + c - w) / 2),
    y: round((b + d - h) / 2),
    w: round(w),
    h: round(h),
    turn,
  };
  const flip = `${right < 0 ? "h" : ""}${down < 0 ? "v" : ""}`;
  return { box, flip };
}

/** Where a point goes that's held by something which goes from one box to another. */
export function carried(point: Step, from: Box, to: Box): Step {
  const [x, y] = middleOf(from);
  const [a, b] = turned([point[0] - x, point[1] - y], -from.turn);
  const [c, d] = turned(
    [(a * to.w) / (from.w || 1), (b * to.h) / (from.h || 1)],
    to.turn,
  );
  const [right, down] = middleOf(to);
  return [right + c, down + d];
}

/* Lines to stand in. */

/** A line that's seen while something stands in it: down or across the slide, from where to
 * where. */
export type Line = { way: Way; at: number; from: number; to: number };

const spots = ([low, high]: Span) => [low, (low + high) / 2, high];
const OTHER = { x: "y", y: "x" } as const;

/** Of the edges and the middle of something, or those of them that count (`own`), what's nearest to
 * standing in line with others, and how far it has to go for that. */
export function inLine(
  edges: Edges,
  others: Edges[],
  near: number,
  own: Record<Way, readonly number[]> = { x: [0, 1, 2], y: [0, 1, 2] },
): { step: Step; lines: Line[] } {
  const go = { x: 0, y: 0 };
  for (const way of ["x", "y"] as const) {
    let best = near;
    const mine = spots(edges[way]).filter((_, at) => own[way].includes(at));
    for (const other of others)
      for (const at of spots(other[way]))
        for (const one of mine)
          if (Math.abs(at - one) < Math.abs(best) - 1e-6) best = at - one;
    if (best !== near) go[way] = best;
  }
  return { step: [go.x, go.y], lines: linesAt(moved(edges, go), others, own) };
}

const moved = ({ x, y }: Edges, go: Record<Way, number>): Edges => ({
  x: [x[0] + go.x, x[1] + go.x],
  y: [y[0] + go.y, y[1] + go.y],
});

/** The lines something stands in, from the farthest of those in it to the other end. */
function linesAt(
  edges: Edges,
  others: Edges[],
  own: Record<Way, readonly number[]>,
): Line[] {
  const lines = new Map<string, Line>();
  for (const way of ["x", "y"] as const) {
    const along = OTHER[way];
    spots(edges[way]).forEach((at, spot) => {
      if (!own[way].includes(spot)) return;
      const beside = others.filter((other) =>
        spots(other[way]).some((one) => Math.abs(one - at) < 0.05),
      );
      if (!beside.length) return;
      const all = [edges, ...beside].flatMap((one) => one[along]);
      const line = { way, at, from: Math.min(...all), to: Math.max(...all) };
      lines.set(`${way}${at.toFixed(1)}`, line);
    });
  }
  return [...lines.values()];
}

/** Which way a pointer over a side or a corner goes that's turned with its thing. */
export function pointerFor([x, y]: Grip, turn: number) {
  const angle = (Math.atan2(y, x) * 180) / Math.PI + turn + 360;
  const ways = ["ew", "nwse", "ns", "nesw"];
  return `${ways[Math.round(angle / 45) % 4]}-resize`;
}
