import {
  between,
  edgesOf,
  endsOf,
  inLine,
  pulled,
  sized,
  turnedTo,
  type Box,
  type Edges,
  type Grip,
  type Line,
  type Step,
} from "./boxes";

/** What becomes of something on a slide as it's pulled, or gets there with the keys. All in points
 * of the slide. */

/** What it's pulled by: itself, the handle that turns it, one of its sides or corners, or an end
 * of a line. */
export type Pull = "move" | "turn" | "start" | "end" | Grip;

/** Some of it stays on the slide. */
export const SEEN = 12;

const inches = (points: number) => (points / 72).toFixed(1);

/** So much wider or higher, from its top left. `keeps`: as wide for its height as it was; `lies`:
 * it only gets wider. */
export function larger(
  box: Box,
  [wide, high]: Step,
  { keeps = false, lies = false } = {},
) {
  const { w, h } = box;
  const share = wide ? (w + wide) / (w || 1) : (h + high) / (h || 1);
  const size: Step = keeps
    ? [w * share, h * share]
    : [w + wide, lies ? h : h + high];
  return sized(box, [1, 1], size);
}

/** The same box, or as near to it as some of it is still on the slide. */
export function inReach(
  box: Box,
  { width, height }: { width: number; height: number },
) {
  const { x, y } = edgesOf(box);
  const back = ([low, high]: readonly [number, number], most: number) =>
    high < SEEN ? SEEN - high : low > most - SEEN ? most - SEEN - low : 0;
  return { ...box, x: box.x + back(x, width), y: box.y + back(y, height) };
}

/** What something is like once it's been pulled to a point. */
export function pulledTo(
  to: Step,
  keys: {
    shiftKey: boolean;
    altKey: boolean;
    metaKey: boolean;
    ctrlKey: boolean;
  },
  {
    began,
    taller,
    from,
    by,
    flip,
    others,
    near,
    keeps,
    always = false,
  }: {
    began: Box;
    taller: number;
    from: Step;
    by: Pull;
    flip: string;
    others: Edges[];
    near: number;
    /** It's as wide for its height as it was, unless Shift is held; or `always`. */
    keeps: boolean;
    always?: boolean;
  },
): { box: Box; flip: string; lines: Line[]; says?: string } {
  const { shiftKey, altKey } = keys;
  // Held, it goes where it's pulled and nowhere else.
  const reach = keys.metaKey || keys.ctrlKey ? 0 : near;
  let step: Step = [to[0] - from[0], to[1] - from[1]];
  if (by === "turn") {
    const turn = turnedTo(began, from, to, shiftKey);
    return { box: { ...began, turn }, flip, lines: [], says: `${turn}°` };
  }
  if (by === "move") {
    if (shiftKey)
      step =
        Math.abs(step[0]) > Math.abs(step[1]) ? [step[0], 0] : [0, step[1]];
    const box = { ...began, x: began.x + step[0], y: began.y + step[1] };
    const own = edgesOf({ ...box, h: box.h + taller });
    const found = inLine(own, others, reach);
    const [x, y] = [box.x + found.step[0], box.y + found.step[1]];
    return { box: { ...box, x, y }, flip, lines: found.lines };
  }
  if (by === "start" || by === "end") {
    const [first, last] = endsOf(began, flip);
    const other = by === "start" ? last : first;
    let end = to;
    let lines: Line[] = [];
    if (shiftKey) end = straight(other, to);
    else {
      const [x, y] = to;
      const found = inLine({ x: [x, x], y: [y, y] }, others, reach);
      end = [x + found.step[0], y + found.step[1]];
      lines = found.lines;
    }
    const now =
      by === "start"
        ? between(end, other, began.turn)
        : between(other, end, began.turn);
    const far = Math.hypot(end[0] - other[0], end[1] - other[1]);
    return { ...now, lines, says: `${inches(far)} in` };
  }
  const [right, down] = by;
  const keep = (always || keeps !== shiftKey) && !!right && !!down;
  let box = pulled(began, by, step, { keep, middle: altKey });
  let lines: Line[] = [];
  if (!began.turn) {
    const own = {
      x: right ? [right > 0 ? 2 : 0] : [],
      y: down ? [down > 0 ? 2 : 0] : [],
    };
    const { step: more } = inLine(edgesOf(box), others, reach, own);
    if (keep) {
      // It goes along its diagonal: to what's nearer that way. Something flat would go far for a
      // line that's only a little over it or under it, and stays where it's pulled.
      const twice = altKey ? 2 : 1;
      const [wider = 0] = [
        more[0] * right,
        box.h && (more[1] * down * box.w) / box.h,
      ]
        .filter((one) => one)
        .sort((one, other) => Math.abs(one) - Math.abs(other));
      const far = Math.abs(wider) * Math.hypot(1, box.h / (box.w || 1));
      const wide = box.w + wider * twice;
      if (wider && far < reach * 1.5)
        box = sized(began, by, [wide, (wide * began.h) / began.w], altKey);
    } else if (more[0] || more[1])
      box = pulled(began, by, [step[0] + more[0], step[1] + more[1]], {
        middle: altKey,
      });
    ({ lines } = inLine(edgesOf(box), others, 0.03, own));
  }
  const says = `${inches(box.w)} × ${inches(box.h)} in`;
  return { box, flip, lines, says };
}

/** A point to which something goes straight, or half way between that. */
function straight([x, y]: Step, [a, b]: Step): Step {
  const far = Math.hypot(a - x, b - y);
  const eighth = Math.PI / 4;
  const angle = Math.round(Math.atan2(b - y, a - x) / eighth) * eighth;
  return [x + Math.cos(angle) * far, y + Math.sin(angle) * far];
}
