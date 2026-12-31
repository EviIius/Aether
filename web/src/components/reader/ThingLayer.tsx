import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Captions,
  CopyPlus,
  Group,
  Layers as LayersIcon,
  Move,
  RotateCw,
  SquareDashedMousePointer,
  TextCursorInput,
  Trash2,
  Ungroup,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  Popover,
  PopoverAnchor,
  PopoverContent,
} from "@/components/ui/popover";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { ArrangeCard } from "./ArrangeCard";
import {
  edgesOf,
  endsOf,
  pointerFor,
  type Box,
  type Grip,
  type Step,
} from "./boxes";
import { Dot, nameOf, PaintCard, type Way } from "./PaintCard";
import type { Pull } from "./pulling";
import {
  calledOf,
  canCopy,
  canFill,
  canGroup,
  canPart,
  canTurn,
  isLine,
  isStiff,
  isStill,
  layersOf,
  sayAll,
  textsIn,
} from "./things";
import type { useThings } from "./useThings";
import { WordsFor } from "./WordPicture";

/** What lies over the slides where something is chosen: a frame around it with the handles it's
 * pulled by, the lines it stands in, and a card with what else can be done to it. All of it is as
 * large on the screen however large the slides are shown. */

type Things = ReturnType<typeof useThings>;

const CORNERS: Grip[] = [
  [-1, -1],
  [1, -1],
  [1, 1],
  [-1, 1],
];
const SIDES: Grip[] = [
  [0, -1],
  [1, 0],
  [0, 1],
  [-1, 0],
];
/** Handles in the middle of a side need room between those of its corners, in pixels: more of it
 * for a finger. */
const ROOM = { mouse: 44, touch: 104 };
/** The middle of a handle under it is at least so far from where the layer ends. */
const LOWEST = 28;
/** Room for the handle that turns it. */
const HANDLE = 46;
const GAP = 12;
/** So far is the frame around several from each of them, in pixels. */
const AROUND = 7;
/** So far it stays from the edges of what the slides are in. */
const EDGE = 8;

/** The handles something has. What's as high as its words is only made wider. */
function gripsOf(
  { dataset }: HTMLElement,
  [wide, high]: [number, number],
  room: number,
) {
  const { kind, grows } = dataset;
  if ("stiff" in dataset || "still" in dataset || grows === "both") return [];
  const across = SIDES.filter(([x]) => x);
  if (grows || kind === "table") return across;
  if (kind === "picture") return CORNERS;
  const sides = SIDES.filter(([x]) => (x ? high : wide) >= room);
  return [...CORNERS, ...sides];
}

export function ThingLayer({
  things,
  phone,
  onKeyDown,
}: {
  things: Things;
  phone: boolean;
  onKeyDown: (event: React.KeyboardEvent) => void;
}) {
  const { chosen, seen, pulling, net, ring, hold } = things;
  if (!chosen || !seen)
    return (
      net && (
        <div
          className="thing-layer"
          style={{ width: net.left + net.width, height: net.top + net.height }}
        >
          <i className="thing-net" style={net} />
        </div>
      )
    );
  const { thing, all, whole } = chosen;
  const { each, box } = seen;
  const many = all.length > 1;
  const edges = edgesOf(box);
  const grip = (by: Pull) => ({
    onPointerDown: (event: React.PointerEvent<HTMLElement>) => {
      event.stopPropagation();
      hold(event, by);
    },
  });
  const line = !many && isLine(thing);
  const still = all.some(isStill);
  // While it's typed into on a phone, the marks of what's selected need the room.
  const bare = phone && !whole;
  const size: [number, number] = [box.w * each, box.h * each];
  const room = ROOM[phone ? "touch" : "mouse"];
  const grips = many
    ? still || all.some(isStiff)
      ? []
      : CORNERS
    : line || bare
      ? []
      : gripsOf(thing, size, room);
  const place = ({ x, y, w, h, turn }: Box, around = 0) => ({
    ...{ left: x * each - around, top: y * each - around },
    ...{ width: w * each + 2 * around, height: h * each + 2 * around },
    transform: turn ? `rotate(${turn}deg)` : undefined,
  });
  return (
    <div
      className="thing-layer"
      style={{ width: seen.most[0], height: seen.most[1] }}
      // Where the focus goes is seen to, also when what's pressed is gone by then.
      onMouseDown={(event) => event.preventDefault()}
    >
      <div className="thing-slide" style={{ left: seen.x, top: seen.y }}>
        {pulling?.lines.map(({ way, at, from, to }) => (
          <i
            key={`${way}${at}`}
            className="thing-line"
            data-way={way}
            style={
              way === "x"
                ? {
                    left: at * each,
                    top: from * each,
                    height: (to - from) * each,
                  }
                : {
                    top: at * each,
                    left: from * each,
                    width: (to - from) * each,
                  }
            }
          />
        ))}
        {many &&
          seen.all.map(({ box, flip }, at) => {
            const one = all[at];
            if (!one) return null;
            return (
              <span
                key={calledOf(one)}
                className="thing-one"
                data-line={isLine(one) || undefined}
                style={isLine(one) ? along(box, flip, each) : place(box)}
                onPointerDown={(event) => hold(event, "move", one)}
              />
            );
          })}
        <div
          ref={ring}
          className="thing-frame"
          role="group"
          aria-label={sayAll(all)}
          aria-description={whole ? (many ? KEYS.many : KEYS.one) : undefined}
          tabIndex={-1}
          data-whole={whole || undefined}
          data-many={many || undefined}
          data-line={line || undefined}
          data-still={still || undefined}
          data-pulled={pulling || net ? "" : undefined}
          style={{
            ...place(box, many ? AROUND : 0),
            // The ends of a line are where they are.
            ...(line && { transform: undefined }),
            // The handle under something that goes on below all there is, is still there.
            ...(!box.turn && {
              "--low": `${seen.most[1] - seen.y - box.y * each - LOWEST}px`,
            }),
          }}
          onPointerDown={(event) => whole && !many && hold(event, "move")}
          onKeyDown={onKeyDown}
        >
          {line && (
            <Along box={box} flip={seen.all[0]!.flip} each={each} grip={grip} />
          )}
          {!whole &&
            !line &&
            SIDES.map(([x, y]) => (
              <span
                key={`${x}${y}`}
                data-edge={x ? "y" : "x"}
                {...edge(x, y)}
                {...grip("move")}
              />
            ))}
          {grips.map((own) => (
            <span
              key={own.join()}
              data-grip={own[0] && own[1] ? "corner" : own[0] ? "y" : "x"}
              style={{ ...placeOf(own), cursor: pointerFor(own, box.turn) }}
              {...grip(own)}
            />
          ))}
          {!line && !bare && !still && !many && canTurn(thing) && (
            <span data-grip="turn" {...grip("turn")}>
              <RotateCw aria-hidden />
            </span>
          )}
          {bare && !still && (
            <span data-grip="move" {...grip("move")}>
              <Move aria-hidden />
            </span>
          )}
        </div>
        {pulling?.says && (
          <output
            className="thing-size"
            style={{
              left: (edges.x[0] + edges.x[1]) * 0.5 * each,
              top: edges.y[1] * each,
            }}
          >
            {pulling.says}
          </output>
        )}
      </div>
      {net && <i className="thing-net" style={net} />}
    </div>
  );
}

const KEYS = {
  one: "Arrow keys move it. Shift and arrow keys make it larger or smaller. Enter goes to its words. Delete takes it away.",
  many: "Arrow keys move them. Shift and arrow keys make them larger or smaller. Delete takes them away.",
};
const placeOf = ([x, y]: Grip) => ({
  left: `${(x + 1) * 50}%`,
  top: `${(y + 1) * 50}%`,
});
const edge = (x: number, y: number) => ({
  style: x
    ? { left: `${(x + 1) * 50}%`, top: 0, bottom: 0 }
    : { top: `${(y + 1) * 50}%`, left: 0, right: 0 },
});

/** Where a line is taken by: all along it. `from` is where what that stands in begins. */
function along(box: Box, flip: string, each: number, from: Step = [0, 0]) {
  const [[a, b], [c, d]] = endsOf(box, flip);
  const [x, y] = [(c - a) * each, (d - b) * each];
  return {
    ...{ left: (a - from[0]) * each, top: (b - from[1]) * each },
    width: Math.hypot(x, y),
    transform: `rotate(${Math.atan2(y, x)}rad)`,
  };
}

/** A line is pulled along itself, or by one of its ends. */
function Along({
  box,
  flip,
  each,
  grip,
}: {
  box: Box;
  flip: string;
  each: number;
  grip: (by: Pull) => object;
}) {
  const ends = endsOf(box, flip);
  return (
    <>
      <span data-grip="along" style={along(box, flip, each, [box.x, box.y])} />
      {(["start", "end"] as const).map((end, at) => (
        <span
          key={end}
          data-grip="corner"
          style={{
            left: (ends[at]![0] - box.x) * each,
            top: (ends[at]![1] - box.y) * each,
          }}
          {...grip(end)}
        />
      ))}
    </>
  );
}

/** How much more room there is over something, and under it, than a card as high as that needs. */
function beside(own: DOMRect, frame: Element | null, high: number) {
  if (!frame) return [0, 0] as const;
  const { top, bottom } = frame.getBoundingClientRect();
  const need = high + EDGE;
  return [own.top - top - GAP - need, bottom - own.bottom - HANDLE - need];
}

/** What else can be done to what's chosen. It stands beside the slides, not in them: what's pressed
 * and pasted there isn't for them. */
export function ThingCard({
  things,
  phone,
}: {
  things: Things;
  phone: boolean;
}) {
  const { chosen, pulling, net, ring, seen } = things;
  const all = chosen?.whole ? chosen.all : null;
  const thing = all?.at(-1);
  /** What's shown in place of the rest: its description, its colours, or how it stands. */
  const [open, setOpen] = useState<{
    what: Way | "words" | "arrange";
    of: HTMLElement[];
  } | null>(null);
  // Something else was chosen: this isn't about that.
  if (open && open.of !== all) setOpen(null);
  /** The keys of the last thing pressed, not a mouse or a finger: then they go on here. */
  const keys = useRef(false);
  const touch = useMediaQuery("(hover: none)");
  const [over, setOver] = useState(true);
  /** What it stays in, and how high it is, in pixels. */
  const [frame, setFrame] = useState<Element | null>(null);
  const [high, setHigh] = useState(0);
  const { card } = things;
  const shown = useCallback(
    (own: HTMLDivElement | null) => {
      card.current = own;
      if (own) setHigh(own.offsetHeight);
    },
    [card],
  );
  const one = all?.length === 1 ? thing! : null;
  const { more } = things;
  // On a phone it's at the lower end, where the pill is else, and so it is while other things are
  // chosen with a finger: beside what's chosen it would lie over those.
  const low = phone || more;
  const gap = low ? 0 : over || !(one && canTurn(one)) ? GAP : HANDLE;
  const near = useMemo(
    () => ({
      // It goes along as the slides are scrolled.
      get contextElement() {
        return ring.current ?? undefined;
      },
      getBoundingClientRect: () => {
        const own = ring.current?.getBoundingClientRect() ?? new DOMRect();
        if (low && frame) {
          const { x, width } = frame.getBoundingClientRect();
          const pill = frame.closest(".slides")!.querySelector(".reader-pill");
          return new DOMRect(x, pill!.getBoundingClientRect().bottom, width, 0);
        }
        const [above, below] = beside(own, frame, high);
        if (above >= 0 || below >= 0) return own;
        // There's room for it neither over what's chosen nor under it: it goes as far into that as
        // it has to.
        const by = over ? 1 - above : below + HANDLE - gap - 1;
        return new DOMRect(own.x, own.y + by, own.width, own.height);
      },
    }),
    // It's looked for anew wherever it goes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ring, seen, thing, frame, over, gap, high, low],
  );
  useLayoutEffect(() => {
    const frame = ring.current?.closest(".slides-frame");
    if (!thing || !frame) return;
    const own = ring.current!.getBoundingClientRect();
    const [above, below] = beside(own, frame, high);
    setOver(above >= 0 || above > below);
    setFrame(frame);
  }, [ring, seen, thing, high]);
  if (!all || !thing) return null;
  const picture = one?.querySelector("img");
  const layers = layersOf(all);
  const still = all.some(isStill);
  const show = (what: Way | "words" | "arrange") => () =>
    setOpen({ what, of: all });
  const back = () => {
    setOpen(null);
    ring.current?.focus({ preventScroll: true });
  };
  const paints = seen?.paint;
  const lone = all.every(isLine);
  const what = open?.what;
  const writing = what === "words";
  const words = (
    <WordsFor
      picture={{ alt: picture?.alt ?? "" }}
      phone={phone}
      open={writing}
      onWords={(alt) => {
        things.describe(alt);
        back();
      }}
      onClose={back}
    />
  );
  return (
    <>
      <Popover open={!pulling && !net && !(phone && writing)}>
        <PopoverAnchor virtualRef={{ current: near }} />
        <PopoverContent
          ref={shown}
          key={what ?? ""}
          aria-label={sayAll(all)}
          className={
            writing
              ? "picture-words"
              : what
                ? "thing-paints"
                : "picture-card thing-card"
          }
          side={over || low ? "top" : "bottom"}
          sideOffset={gap}
          collisionPadding={EDGE}
          collisionBoundary={frame}
          hideWhenDetached={!low}
          onOpenAutoFocus={(event) =>
            !writing && !(what && keys.current) && event.preventDefault()
          }
          onCloseAutoFocus={(event) => event.preventDefault()}
          onMouseDown={(event) => !writing && event.preventDefault()}
          onPointerDownCapture={() => (keys.current = false)}
          onEscapeKeyDown={(event) => {
            event.preventDefault();
            if (!what) return;
            // It goes back to the rest of the card, wherever the focus is.
            event.stopPropagation();
            back();
          }}
          onKeyDownCapture={() => (keys.current = true)}
          onKeyDown={(event) => event.key === "Escape" && back()}
        >
          {writing ? (
            words
          ) : what === "arrange" ? (
            <ArrangeCard
              {...{ count: all.length, still, layers }}
              onRow={things.row}
              onSpread={things.even}
              onLay={things.lay}
              onBack={() => setOpen(null)}
            />
          ) : what && paints ? (
            <PaintCard
              way={what}
              lone={lone}
              palette={things.paletteOf(thing)}
              now={paints}
              onPaint={things.dye}
              onBack={() => setOpen(null)}
            />
          ) : (
            <>
              {one && textsIn(one).length === 1 && (
                <IconButton
                  label="Edit its text"
                  onClick={() => things.enter()}
                >
                  <TextCursorInput />
                </IconButton>
              )}
              {paints && all.some(canFill) && (
                <IconButton label="Fill" onClick={show("fill")}>
                  <Dot way="fill" now={paints} />
                </IconButton>
              )}
              {paints && (
                <IconButton label={nameOf("line", lone)} onClick={show("line")}>
                  <Dot way="line" now={paints} />
                </IconButton>
              )}
              {picture && (
                <IconButton
                  label={picture.alt ? "Change its description" : "Describe it"}
                  data-on={!!picture.alt || undefined}
                  onClick={show("words")}
                >
                  <Captions />
                </IconButton>
              )}
              {all.every(canCopy) && (
                <IconButton label="Duplicate" onClick={things.copy}>
                  <CopyPlus />
                </IconButton>
              )}
              {(!still || layers.length > 0) && (
                <IconButton label="Arrange" onClick={show("arrange")}>
                  <LayersIcon />
                </IconButton>
              )}
              {canGroup(all) && (
                <IconButton label="Group" onClick={things.group}>
                  <Group />
                </IconButton>
              )}
              {one && canPart(one) && (
                <IconButton
                  label="Ungroup"
                  onClick={() => void things.ungroup()}
                >
                  <Ungroup />
                </IconButton>
              )}
              {touch && (
                <IconButton
                  label="Select more"
                  aria-pressed={more}
                  onClick={() => things.setMore(!more)}
                >
                  <SquareDashedMousePointer />
                </IconButton>
              )}
              {!all.every(isStill) && (
                <IconButton label="Delete" onClick={things.drop}>
                  <Trash2 />
                </IconButton>
              )}
            </>
          )}
        </PopoverContent>
      </Popover>
      {phone && words}
    </>
  );
}
