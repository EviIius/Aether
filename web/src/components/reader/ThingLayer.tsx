import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  BringToFront,
  Captions,
  CopyPlus,
  Move,
  RotateCw,
  SendToBack,
  TextCursorInput,
  Trash2,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  Popover,
  PopoverAnchor,
  PopoverContent,
} from "@/components/ui/popover";
import { edgesOf, endsOf, pointerFor, type Box, type Grip } from "./boxes";
import { Dot, nameOf, PaintCard, type Way } from "./PaintCard";
import { canFill, canTurn, isLine, layersOf, sayOf, textsIn } from "./things";
import type { Pull, useThings } from "./useThings";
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
  const { chosen, seen, pulling, ring, hold } = things;
  if (!chosen || !seen) return null;
  const { thing, whole } = chosen;
  const { each, box, flip } = seen;
  const edges = edgesOf(box);
  const grip = (by: Pull) => ({
    onPointerDown: (event: React.PointerEvent<HTMLElement>) => {
      event.stopPropagation();
      hold(event, by);
    },
  });
  const line = isLine(thing);
  const still = thing.hasAttribute("data-still");
  // While it's typed into on a phone, the marks of what's selected need the room.
  const bare = phone && !whole;
  const size: [number, number] = [box.w * each, box.h * each];
  const room = ROOM[phone ? "touch" : "mouse"];
  const grips = line || bare ? [] : gripsOf(thing, size, room);
  return (
    <div
      className="thing-layer"
      style={{ width: seen.most[0], height: seen.most[1] }}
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
        <div
          ref={ring}
          className="thing-frame"
          role="group"
          aria-label={sayOf(thing)}
          aria-description={
            whole
              ? "Arrow keys move it. Shift and arrow keys make it larger or smaller. Enter goes to its words. Delete takes it away."
              : undefined
          }
          tabIndex={-1}
          data-whole={whole || undefined}
          data-line={line || undefined}
          data-still={still || undefined}
          data-pulled={pulling ? "" : undefined}
          style={{
            left: box.x * each,
            top: box.y * each,
            width: box.w * each,
            height: box.h * each,
            // The ends of a line are where they are.
            transform: box.turn && !line ? `rotate(${box.turn}deg)` : undefined,
            // The handle under something that goes on below all there is, is still there.
            ...(!box.turn && {
              "--low": `${seen.most[1] - seen.y - box.y * each - LOWEST}px`,
            }),
          }}
          // Where the focus goes is seen to.
          onMouseDown={(event) => event.preventDefault()}
          onPointerDown={(event) => whole && hold(event, "move")}
          onKeyDown={onKeyDown}
        >
          {line && <Along box={box} flip={flip} each={each} grip={grip} />}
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
          {!line && !bare && !still && canTurn(thing) && (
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
    </div>
  );
}

const placeOf = ([x, y]: Grip) => ({
  left: `${(x + 1) * 50}%`,
  top: `${(y + 1) * 50}%`,
});
const edge = (x: number, y: number) => ({
  style: x
    ? { left: `${(x + 1) * 50}%`, top: 0, bottom: 0 }
    : { top: `${(y + 1) * 50}%`, left: 0, right: 0 },
});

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
  const ends = endsOf(box, flip).map(([x, y]) => [x - box.x, y - box.y]);
  const [[a, b], [c, d]] = ends as [[number, number], [number, number]];
  const [x, y] = [(c - a) * each, (d - b) * each];
  return (
    <>
      <span
        data-grip="along"
        style={{
          left: a * each,
          top: b * each,
          width: Math.hypot(x, y),
          transform: `rotate(${Math.atan2(y, x)}rad)`,
        }}
      />
      {(["start", "end"] as const).map((end) => (
        <span
          key={end}
          data-grip="corner"
          style={{
            left: (end === "start" ? a : c) * each,
            top: (end === "start" ? b : d) * each,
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
  const { chosen, pulling, ring, seen } = things;
  const thing = chosen?.whole ? chosen.thing : null;
  const [writing, setWriting] = useState<HTMLElement | null>(null);
  /** What's coloured of it. */
  const [painting, setPainting] = useState<[Way, HTMLElement] | null>(null);
  // Something else was chosen: this isn't about that.
  if (writing && writing !== thing) setWriting(null);
  if (painting && painting[1] !== thing) setPainting(null);
  /** The keys of the last thing pressed, not a mouse or a finger: then they go on here. */
  const keys = useRef(false);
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
  const gap = over || !(thing && canTurn(thing)) ? GAP : HANDLE;
  const near = useMemo(
    () => ({
      getBoundingClientRect: () => {
        const own = ring.current?.getBoundingClientRect() ?? new DOMRect();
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
    [ring, seen, thing, frame, over, gap, high],
  );
  useLayoutEffect(() => {
    const frame = ring.current?.closest(".slides-frame");
    if (!thing || !frame) return;
    const own = ring.current!.getBoundingClientRect();
    const [above, below] = beside(own, frame, high);
    setOver(above >= 0 || above > below);
    setFrame(frame);
  }, [ring, seen, thing, high]);
  if (!thing) return null;
  const picture = thing.querySelector("img");
  // Only where something would be seen of it.
  const ways = layersOf(thing).filter((way) => /ward$/.test(way));
  const { still, once } = thing.dataset;
  const back = () => {
    setWriting(null);
    setPainting(null);
    ring.current?.focus({ preventScroll: true });
  };
  const paints = seen?.paint;
  const way = painting?.[0];
  const words = (
    <WordsFor
      picture={{ alt: picture?.alt ?? "" }}
      phone={phone}
      open={!!writing}
      onWords={(alt) => {
        things.describe(alt);
        back();
      }}
      onClose={back}
    />
  );
  return (
    <>
      <Popover open={!pulling && !(phone && writing)}>
        <PopoverAnchor virtualRef={{ current: near }} />
        <PopoverContent
          ref={shown}
          key={writing ? "words" : (way ?? "")}
          aria-label={sayOf(thing)}
          className={
            writing
              ? "picture-words"
              : way
                ? "thing-paints"
                : "picture-card thing-card"
          }
          side={over ? "top" : "bottom"}
          sideOffset={gap}
          collisionPadding={EDGE}
          collisionBoundary={frame}
          onOpenAutoFocus={(event) =>
            !writing && !(way && keys.current) && event.preventDefault()
          }
          onCloseAutoFocus={(event) => event.preventDefault()}
          onMouseDown={(event) => !writing && event.preventDefault()}
          onPointerDownCapture={() => (keys.current = false)}
          onEscapeKeyDown={(event) => {
            event.preventDefault();
            if (!way) return;
            // It goes back to the rest of the card, wherever the focus is.
            event.stopPropagation();
            back();
          }}
          onKeyDownCapture={() => (keys.current = true)}
          onKeyDown={(event) => event.key === "Escape" && back()}
        >
          {writing ? (
            words
          ) : way && paints ? (
            <PaintCard
              way={way}
              lone={isLine(thing)}
              palette={things.paletteOf(thing)}
              now={paints}
              onPaint={things.dye}
              onBack={() => setPainting(null)}
            />
          ) : (
            <>
              {textsIn(thing).length === 1 && (
                <IconButton
                  label="Edit its text"
                  onClick={() => things.enter()}
                >
                  <TextCursorInput />
                </IconButton>
              )}
              {paints && canFill(thing) && (
                <IconButton
                  label="Fill"
                  onClick={() => setPainting(["fill", thing])}
                >
                  <Dot way="fill" now={paints} />
                </IconButton>
              )}
              {paints && (
                <IconButton
                  label={nameOf("line", isLine(thing))}
                  onClick={() => setPainting(["line", thing])}
                >
                  <Dot way="line" now={paints} />
                </IconButton>
              )}
              {picture && (
                <IconButton
                  label={picture.alt ? "Change its description" : "Describe it"}
                  data-on={!!picture.alt || undefined}
                  onClick={() => setWriting(thing)}
                >
                  <Captions />
                </IconButton>
              )}
              {once === undefined && (
                <IconButton label="Duplicate" onClick={things.copy}>
                  <CopyPlus />
                </IconButton>
              )}
              {ways.length > 0 && (
                <>
                  <IconButton
                    label="Bring forward"
                    disabled={!ways.includes("forward")}
                    onClick={() => things.lay("forward")}
                  >
                    <BringToFront />
                  </IconButton>
                  <IconButton
                    label="Send backward"
                    disabled={!ways.includes("backward")}
                    onClick={() => things.lay("backward")}
                  >
                    <SendToBack />
                  </IconButton>
                </>
              )}
              {still === undefined && (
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
