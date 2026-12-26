import { edgesOf, middleOf, type Box, type Edges, type Step } from "./boxes";

/** Several things on a slide that are chosen together: they go, and get larger, as if they were
 * one; they're put in line, and as far from each other. All in points of the slide. */

type Way = keyof Edges;
type Span = Edges[Way];
/** The left, the middle or the right; or the top, the middle or the bottom. */
export type Side = 0 | 1 | 2;

/** The upright box around all of them. */
export function around(boxes: Box[]): Box {
  const all = boxes.map(edgesOf);
  const span = (way: Way): Span => [
    Math.min(...all.map((one) => one[way][0])),
    Math.max(...all.map((one) => one[way][1])),
  ];
  const [x, y] = [span("x"), span("y")];
  return { x: x[0], y: y[0], w: x[1] - x[0], h: y[1] - y[0], turn: 0 };
}

/** By how much what was as large as one box is larger as another. */
const shareOf = (from: Box, to: Box) =>
  from.w > from.h ? to.w / from.w : from.h ? to.h / from.h : 1;

/** Where a point goes as all of them go from one box to another. */
export function goes([x, y]: Step, from: Box, to: Box): Step {
  const share = shareOf(from, to);
  const [[a, b], [c, d]] = [middleOf(from), middleOf(to)];
  return [c + (x - a) * share, d + (y - b) * share];
}

/** And where one of them does. It's as wide for its height as it was, turned or not. */
export function taken(box: Box, from: Box, to: Box): Box {
  const share = shareOf(from, to);
  const [x, y] = goes(middleOf(box), from, to);
  const [w, h] = [box.w * share, box.h * share];
  return { ...box, x: x - w / 2, y: y - h / 2, w, h };
}

const spot = ([low, high]: Span, side: Side) => low + ((high - low) * side) / 2;

/** How far each has to go to stand in line, with one side or the middle where that of all of them
 * is, or that of the slide (`of`). */
export function inRow(boxes: Box[], way: Way, side: Side, of?: Box): Step[] {
  const to = spot(edgesOf(of ?? around(boxes))[way], side);
  return boxes.map((box) => stepOf(way, to - spot(edgesOf(box)[way], side)));
}

/** How far each has to go for the gaps between them to be as wide. The first and the last stay;
 * so does the order they're in. */
export function spread(boxes: Box[], way: Way): Step[] {
  const all = boxes
    .map((box, at) => ({ at, span: edgesOf(box)[way] }))
    .sort((a, b) => spot(a.span, 1) - spot(b.span, 1));
  const ends = edgesOf(around(boxes))[way];
  const long = all.reduce((sum, { span }) => sum + span[1] - span[0], 0);
  const gap = (ends[1] - ends[0] - long) / (all.length - 1 || 1);
  const steps: Step[] = boxes.map(() => [0, 0]);
  let next = ends[0];
  for (const { at, span } of all) {
    steps[at] = stepOf(way, next - span[0]);
    next += span[1] - span[0] + gap;
  }
  return steps;
}

const stepOf = (way: Way, by: number): Step =>
  way === "x" ? [by, 0] : [0, by];

/** Whether something is within a frame that's been pulled around it. */
export const isIn = (box: Box, net: Edges) => {
  const { x, y } = edgesOf(box);
  return (
    x[0] >= net.x[0] && x[1] <= net.x[1] && y[0] >= net.y[0] && y[1] <= net.y[1]
  );
};
