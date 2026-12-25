/** Tabs as Word has them: the words after one stand at the next of their paragraph's stops, are
 * centred there or end there. A page only knows tabs as wide as so many letters, counted from
 * the paragraph's edge: one of the size of the place to reach goes right there. */

/** Pixels to a point. */
export const PT = 4 / 3;

const px = (value: number) => `${+value.toFixed(3)}px`;

/** Half a space, in large letters. */
const SMALL = 8;

type Stop = { at: number; kind: string; leader?: string };

const stopsOf = (p: HTMLElement): Stop[] =>
  (p.dataset.tabs ?? "")
    .split("|")
    .filter(Boolean)
    .map((one) => {
      const [at, kind, leader] = one.split(" ");
      return { at: Number(at) * PT, kind: kind!, leader };
    });

/** Whether this browser counts the place of a tab from where its line begins (WebKit) or from
 * the paragraph's edge (Chrome): they differ in a first line that's indented. */
let fromLine: boolean | null = null;

function countsFromLine() {
  if (fromLine !== null) return fromLine;
  const probe = document.createElement("div");
  probe.style.cssText =
    "position:absolute;visibility:hidden;white-space:pre-wrap;width:400px;text-indent:40px;font:10px sans-serif";
  probe.innerHTML = '<span style="tab-size:100px">\t</span><i>x</i>';
  document.body.append(probe);
  const edge = probe.getBoundingClientRect().left;
  const mark = probe.querySelector("i")!.getBoundingClientRect().left;
  fromLine = mark - edge > 120;
  probe.remove();
  return fromLine;
}

type Tabbed = { p: HTMLElement; tabs: HTMLElement[] };

/** What paragraphs held when their tabs were settled, and how wide they were: as long as that's
 * so, they needn't be measured again. */
let settled = new WeakMap<HTMLElement, string>();

/** Has all tabs measured again: letters are of another width now. */
export const unsettleTabs = () => void (settled = new WeakMap());

/** Makes the tabs of some paragraphs as wide as they should be. `usual` is how far apart the
 * stops are after a paragraph's own. Without pages, stops that are further than the screen is wide
 * are only a little room between words. */
export function settleTabs(
  root: ParentNode,
  usual: number,
  scale: number,
  paged = true,
) {
  const all: Tabbed[] = [];
  for (const tab of root.querySelectorAll<HTMLElement>(".word-tab")) {
    const p = tab.closest<HTMLElement>("p, .word-par");
    if (!p) continue;
    if (all.at(-1)?.p === p) all.at(-1)!.tabs.push(tab);
    else all.push({ p, tabs: [tab] });
  }
  const sign = (p: HTMLElement) =>
    `${p.clientWidth} ${p.innerHTML.length} ${p.textContent}`;
  let found = all.filter(({ p }) => settled.get(p) !== sign(p));
  if (!found.length) return;
  const fresh = found;
  // Words spread over the whole line say nothing of where they'd stand.
  const spread = found.map(({ p }) => p.style.textAlign === "justify" && p);
  for (const p of spread) if (p) p.style.textAlign = "start";
  // Once a tab is as wide as it should be, those after it may be on another line.
  for (let pass = 0; pass < 3 && found.length; pass++)
    found = resize(found, { usual, scale, paged });
  for (const p of spread) if (p) p.style.textAlign = "justify";
  for (const { p } of fresh) settled.set(p, sign(p));
}

/** One pass of that. Gives back those where a tab is followed by others and has changed. */
function resize(found: Tabbed[], how: How): Tabbed[] {
  const line = countsFromLine();
  const sizes = found.map((one) => measure(one, how, line));
  return found.filter((_, at) => {
    let moved = false;
    for (const { tab, size, back, stop, beyond } of sizes[at]!) {
      const old = parseFloat(tab.style.tabSize) || 0;
      moved ||= Math.abs(old - size) > 0.5;
      tab.style.tabSize = px(size);
      tab.style.marginInlineEnd = back ? px(back) : "";
      if (stop.leader && stop.leader !== "none")
        tab.dataset.leader = stop.leader;
      else delete tab.dataset.leader;
      // The words after it are shifted beyond the edge, and what leads to them goes on.
      const rest = beyondOf(tab);
      if (!rest) continue;
      rest.style.left = beyond ? px(beyond) : "";
      tab.style.setProperty("--beyond", px(-beyond));
    }
    return moved && sizes[at]!.length > 1;
  });
}

/** The words after a tab that may stand beyond their paragraph's edge. */
function beyondOf(tab: HTMLElement) {
  const p = tab.closest("p, .word-par");
  const rest = p?.querySelector<HTMLElement>(":scope > .word-rest");
  if (!rest) return null;
  const { DOCUMENT_POSITION_FOLLOWING } = Node;
  const tabs = [...p!.querySelectorAll(".word-tab")];
  const after = tab.compareDocumentPosition(rest) & DOCUMENT_POSITION_FOLLOWING;
  return after && tabs.at(-1) === tab ? rest : null;
}

type Sized = {
  tab: HTMLElement;
  size: number;
  /** How far what follows goes back from where a tab of that size ends. */
  back: number;
  stop: Stop;
  /** How far beyond the paragraph's edge the words after it end. */
  beyond: number;
};

type How = { usual: number; scale: number; paged: boolean };

function measure(
  { p, tabs }: Tabbed,
  { usual, scale, paged }: How,
  line: boolean,
): Sized[] {
  const css = getComputedStyle(p);
  const number = (value: string) => parseFloat(value) || 0;
  // One that goes on in the next column is in several boxes, as wide as each other.
  const boxes = [...p.getClientRects()];
  const rect = boxes[0] ?? p.getBoundingClientRect();
  const left = number(css.paddingLeft) + number(css.borderLeftWidth);
  const width =
    rect.width / scale -
    left -
    number(css.paddingRight) -
    number(css.borderRightWidth);
  const first = number(css.textIndent);
  // Stops are measured from the margin, not from the paragraph's own edge.
  const margin = number(css.getPropertyValue("--start")) + left;
  const stops = stopsOf(p).map((stop) => ({ ...stop, at: stop.at - margin }));
  if (margin > 0.5 || first < 0) stops.push({ at: 0, kind: "left" });
  stops.sort((a, b) => a.at - b.at);
  const spots = tabs.map((tab) => {
    const box = tab.getClientRects()[0] ?? tab.getBoundingClientRect();
    const own = boxes.filter((one) => one.left <= box.left + 1).at(-1) ?? rect;
    return { left: (box.left - own.left) / scale - left, top: box.top };
  });
  let shift = 0;
  let top = spots[0]!.top;
  return tabs.map((tab, index) => {
    const spot = spots[index]!;
    if (Math.abs(spot.top - top) > 4) {
      shift = 0; // On another line.
      top = spot.top;
    }
    const x = spot.left + shift;
    const words = after(tab, tabs[index + 1] ?? null, p, scale);
    const fixed = tab.parentElement?.closest<HTMLElement>("[data-stop]");
    let stop: Stop | undefined = fixed
      ? {
          at: { center: width / 2, right: width }[fixed.dataset.stop!] ?? 0,
          kind: fixed.dataset.stop!,
          leader: fixed.dataset.leader,
        }
      : stops.find((one) => one.at > x + 0.1 && one.kind !== "bar");
    if (!stop) {
      // The usual ones begin where the paragraph's own end.
      const from = x + margin + 0.1;
      stop = { at: Math.ceil(from / usual) * usual - margin, kind: "left" };
    }
    let to = stop.at;
    // Page numbers stand beyond the words' right edge in a list of contents.
    let beyond = 0;
    if (to > width + 1 && stop.kind !== "left") {
      if (paged && beyondOf(tab)) beyond = to - width + 0.5;
      to = width - 0.5;
    } else if (!paged && to > width - 48) to = x + 2 * SMALL;
    if (stop.kind === "right" || stop.kind === "end") to -= words.wide;
    else if (stop.kind === "center") to -= words.wide / 2;
    else if (stop.kind === "decimal") to -= words.whole;
    to = Math.max(to, x + 0.1);
    const start = line && spot.top === spots[0]!.top ? first : 0;
    const own = parseFloat(tab.style.marginInlineEnd) || 0;
    shift += to - x - tab.getBoundingClientRect().width / scale - own;
    return { tab, stop, beyond, ...sizeOf(x, to, start, line) };
  });
}

/** The size that takes a tab from x to where it should be, and how far what follows has to go
 * back then. */
function sizeOf(x: number, to: number, start: number, line: boolean) {
  // Left of the paragraph's edge a large one ends at the edge.
  if (!line && x < 0 && to <= 0.5)
    return { size: 1 - x, back: to < -0.5 ? to : 0 };
  // One of less than half a space would go to the next stop.
  const more = to - x < SMALL ? 2 * SMALL : 0;
  return {
    size: Math.max(0.5, to + more - (line ? start : 0)),
    back: -more,
  };
}

/** How wide the words after a tab are, up to the next one, and up to their decimal point. */
function after(
  tab: HTMLElement,
  next: HTMLElement | null,
  p: HTMLElement,
  scale: number,
) {
  const range = document.createRange();
  range.setStartAfter(tab);
  if (next) range.setEndBefore(next);
  else range.setEnd(p, p.childNodes.length);
  const rects = [...range.getClientRects()].filter((rect) => rect.width);
  if (!rects.length) return { wide: 0, whole: 0 };
  const { top, bottom } = rects[0]!;
  const same = rects.filter((rect) => rect.top < bottom && rect.bottom > top);
  const left = Math.min(...same.map((rect) => rect.left));
  const right = Math.max(...same.map((rect) => rect.right));
  const wide = (right - left) / scale;
  const said = range.toString();
  const point = said.search(/[.,]\d*\D*$/);
  const whole =
    point < 0 ? wide : wide * (point / Math.max(1, said.trimEnd().length));
  return { wide, whole };
}

/** Puts what follows the last tab of a paragraph in an element of its own, that may stand beyond
 * the paragraph's right edge. */
export function setApart(p: HTMLElement) {
  const tab = [...p.querySelectorAll<HTMLElement>(".word-tab")].at(-1);
  if (!tab) return;
  const range = document.createRange();
  range.setStartAfter(tab);
  range.setEnd(p, p.childNodes.length);
  if (!range.toString()) return;
  const rest = document.createElement("span");
  rest.className = "word-rest";
  rest.append(range.extractContents());
  p.append(rest);
}
