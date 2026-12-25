import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as Pressed,
  type RefObject,
} from "react";
import { flushSync } from "react-dom";
import { Captions, Trash2 } from "lucide-react";
import { FormSheet } from "@/components/app/FormSheet";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverAnchor,
  PopoverContent,
} from "@/components/ui/popover";
import { Textarea } from "@/components/ui/textarea";
import { segments } from "@/lib/segments";
import type { Size } from "./photos";
import { fitted, shareOf, type Picture, type Share } from "./pictures";
import { PT } from "./tabs";

/** What can be done to a picture in a document while it's selected: a small card beside it says how
 * wide it can be, and on a page it's pulled larger or smaller by its corners. */

const SIZES: [Share, string][] = [
  ["small", "Small"],
  ["medium", "Medium"],
  ["full", "Full width"],
];
const CORNERS = {
  nw: [-1, -1],
  ne: [1, -1],
  sw: [-1, 1],
  se: [1, 1],
} as const;
type Corner = keyof typeof CORNERS;
/** A picture isn't pulled smaller than this, in points. */
const LEAST = 12;
/** So near to the text's width it's as wide as that, in pixels. */
const NEAR = 7;
/** Room for the card under what's seen of a large one. */
const CARD = 64;

type Props = {
  /** The one that's selected. */
  picture: Picture | null;
  frame: RefObject<HTMLElement | null>;
  /** How large the page is shown. Nothing where there are no pages. */
  scale: number | null;
  phone: boolean;
  /** How much room there is for it, in points. */
  room: () => Size;
  onSize: (box: Size) => void;
  onWords: (alt: string) => void;
  onDelete: () => void;
  /** Goes on in the text. */
  onBack: () => void;
};

const chosenIn = (frame: HTMLElement | null) =>
  frame?.querySelector<HTMLElement>(
    ".word-page [data-picked] :is(img, .word-thing)",
  ) ?? null;

export function WordPicture({ picture, frame, phone, scale, ...acts }: Props) {
  // Pressed beside the document, the card goes until the picture is pressed again.
  const [gone, setGone] = useState<Picture | null>(null);
  const [writing, setWriting] = useState(false);
  /** Each time what it shows is written, it begins with what's there. */
  const [times, setTimes] = useState(0);
  const [pulled, setPulled] = useState(false);
  const [last, setLast] = useState(picture);
  if (picture && picture !== last) setLast(picture);
  if (!picture && writing) setWriting(false);
  useEffect(() => {
    const element = frame.current;
    const again = (event: Event) =>
      (event.target as Element).closest("[data-kept]") && setGone(null);
    element?.addEventListener("click", again);
    return () => element?.removeEventListener("click", again);
  }, [frame]);

  const shown = picture ?? last;
  // Once it's been made larger or smaller, it's looked for anew.
  const near = useMemo(
    () =>
      shown && {
        contextElement: frame.current ?? undefined,
        getBoundingClientRect: () => seenIn(frame.current),
      },
    [frame, shown],
  );
  if (!shown || !near) return null;
  const open = !!picture && picture !== gone && !pulled;
  /** Does something in the text. At once: until it's closed, a sheet holds on to the focus. */
  const then = (act: () => void) => {
    flushSync(() => setWriting(false));
    act();
  };
  const words = (
    <WordsFor
      key={times}
      {...{ picture: shown, phone, open: writing }}
      onWords={(alt) => then(() => acts.onWords(alt))}
      onClose={() => then(acts.onBack)}
    />
  );
  const [wide] = acts.room();
  return (
    <>
      {picture && scale !== null && (
        <Corners
          {...{ picture, frame, scale, room: acts.room, onSize: acts.onSize }}
          onPull={setPulled}
        />
      )}
      <Popover
        open={open && !(phone && writing)}
        onOpenChange={(yes) => {
          if (yes) return;
          if (writing) then(acts.onBack);
          else setGone(picture);
        }}
      >
        <PopoverAnchor virtualRef={{ current: near }} />
        <PopoverContent
          key={String(writing)}
          aria-label="Picture"
          className={writing ? "picture-words" : "picture-card"}
          sideOffset={10}
          collisionPadding={8}
          // The picture stays selected, unless there's something to write here.
          onOpenAutoFocus={(event) => !writing && event.preventDefault()}
          onCloseAutoFocus={(event) => event.preventDefault()}
          onMouseDown={(event) => !writing && event.preventDefault()}
          onInteractOutside={(event) => {
            const at = event.detail.originalEvent.target;
            const text = (at as Element).closest?.(".word-frame");
            if (!writing && text) event.preventDefault();
          }}
        >
          {writing ? (
            words
          ) : (
            <>
              <span
                className="word-choices"
                role="group"
                aria-label="How wide it is"
                data-segments
                ref={segments}
              >
                {SIZES.map(([share, label]) => {
                  const box = fitted(
                    shown.box,
                    acts.room(),
                    shareOf(share, [wide, 0]),
                  );
                  return (
                    <button
                      key={share}
                      type="button"
                      aria-pressed={Math.abs(shown.box[0] - box[0]) < 1}
                      onClick={() => acts.onSize(box)}
                    >
                      {label}
                    </button>
                  );
                })}
              </span>
              <IconButton
                label={shown.alt ? "Change its description" : "Describe it"}
                data-on={!!shown.alt || undefined}
                onClick={() => {
                  setTimes(times + 1);
                  setWriting(true);
                }}
              >
                <Captions />
              </IconButton>
              <IconButton label="Delete the picture" onClick={acts.onDelete}>
                <Trash2 />
              </IconButton>
            </>
          )}
        </PopoverContent>
      </Popover>
      {phone && words}
    </>
  );
}

/** What's seen of a picture in its frame: the card is under it, or over its lower part. */
function seenIn(frame: HTMLElement | null) {
  const one = chosenIn(frame);
  if (!one || !frame) return new DOMRect();
  const [own, all] = [
    one.getBoundingClientRect(),
    frame.getBoundingClientRect(),
  ];
  const top = Math.max(own.top, all.top);
  const bottom = Math.max(top, Math.min(own.bottom, all.bottom - CARD));
  const left = Math.max(own.left, all.left);
  const right = Math.max(left, Math.min(own.right, all.right));
  return new DOMRect(left, top, right - left, bottom - top);
}

/** What a picture shows, for those who can't see it. */
export function WordsFor({
  picture,
  phone,
  open,
  onWords,
  onClose,
}: {
  picture: Pick<Picture, "alt">;
  phone: boolean;
  open: boolean;
  onWords: (alt: string) => void;
  onClose: () => void;
}) {
  const id = useId();
  const [said, setSaid] = useState(picture.alt);
  const save = () => onWords(said.trim());
  const field = (
    <div className="link-fields">
      <label htmlFor={id}>What does it show?</label>
      <Textarea
        id={id}
        data-first
        rows={3}
        maxLength={1000}
        value={said}
        aria-describedby={`${id}why`}
        onChange={(event) => setSaid(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter" || event.shiftKey) return;
          event.preventDefault();
          save();
        }}
      />
      <p id={`${id}why`}>It’s read to those who can’t see the picture.</p>
    </div>
  );
  if (phone)
    return (
      <FormSheet
        open={open}
        title="Describe the picture"
        description="What the picture shows"
        from={() => null}
        onClose={onClose}
        onSubmit={save}
        foot={<Button type="submit">Save</Button>}
      >
        {field}
      </FormSheet>
    );
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      {field}
      <footer>
        <Button type="submit" size="sm">
          Save
        </Button>
      </footer>
    </form>
  );
}

type Place = { left: number; top: number; width: number; height: number };

/** The corners of a picture on a page. While it's pulled, what it will be is seen over it: the words
 * around it only move once it's let go. */
function Corners({
  picture,
  frame,
  scale,
  room,
  onSize,
  onPull,
}: Pick<Props, "frame" | "room" | "onSize"> & {
  picture: Picture;
  scale: number;
  onPull: (yes: boolean) => void;
}) {
  const [at, setAt] = useState<Place | null>(null);
  const [draft, setDraft] = useState<{ corner: Corner; wide: number } | null>(
    null,
  );
  const measure = useRef(() => {});
  useLayoutEffect(() => {
    measure.current = () => {
      const [element, one] = [frame.current, chosenIn(frame.current)];
      if (!element || !one) return setAt(null);
      const [own, all] = [
        one.getBoundingClientRect(),
        element.getBoundingClientRect(),
      ];
      const next = {
        left: own.left - all.left + element.scrollLeft,
        top: own.top - all.top + element.scrollTop,
        width: own.width,
        height: own.height,
      };
      setAt((old) =>
        JSON.stringify(old) === JSON.stringify(next) ? old : next,
      );
    };
    measure.current();
  });
  // The text around it may be laid anew without the picture being another.
  useEffect(() => {
    const observer = new ResizeObserver(() => measure.current());
    for (const one of [frame.current, frame.current?.firstElementChild])
      if (one) observer.observe(one);
    return () => observer.disconnect();
  }, [frame]);

  if (!at) return null;
  const each = scale * PT; // Pixels of the screen for a point of the page.
  const [w, h] = picture.box;
  const size = draft && fitted(picture.box, room(), draft.wide);
  const wide = size ? size[0] * each : at.width;
  const high = size ? size[1] * each : at.height;
  const [x, y] = CORNERS[draft?.corner ?? "se"];

  const pull = (event: Pressed<HTMLElement>, corner: Corner) => {
    if (event.button) return;
    event.preventDefault();
    const target = event.currentTarget;
    target.setPointerCapture(event.pointerId);
    const [right, down] = CORNERS[corner];
    const { clientX, clientY } = event;
    const most = room()[0];
    let now = w;
    const move = ({ clientX: to, clientY: too }: PointerEvent) => {
      // As far as it's been pulled along its diagonal.
      const [dx, dy] = [(to - clientX) * right, (too - clientY) * down];
      const [own, tall] = [w * each, h * each];
      const more = (dx * own + dy * tall) / (own * own + tall * tall);
      now = Math.max(LEAST, w * (1 + more));
      if (Math.abs(now - most) * each < NEAR) now = most;
      setDraft({ corner, wide: now });
      onPull(true);
    };
    const end = (done: boolean) => {
      off.abort();
      setDraft(null);
      onPull(false);
      const box = fitted(picture.box, room(), now);
      if (done && Math.abs(box[0] - w) > 0.2) onSize(box);
    };
    const off = new AbortController();
    const { signal } = off;
    target.addEventListener("pointermove", move, { signal });
    target.addEventListener("pointerup", () => end(true), { signal });
    target.addEventListener("pointercancel", () => end(false), { signal });
    addEventListener(
      "keydown",
      (event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        end(false);
      },
      { signal, capture: true },
    );
  };
  const url =
    draft &&
    chosenIn(frame.current)?.closest("[data-kept]")?.querySelector("img");
  return (
    <div
      className="picture-frame"
      aria-hidden
      data-pulled={draft ? "" : undefined}
      style={{
        left: at.left + (x < 0 ? at.width - wide : 0),
        top: at.top + (y < 0 ? at.height - high : 0),
        width: wide,
        height: high,
      }}
    >
      {url && <img src={url.src} alt="" draggable={false} />}
      {(Object.keys(CORNERS) as Corner[]).map((corner) => (
        <span
          key={corner}
          data-corner={corner}
          onPointerDown={(event) => pull(event, corner)}
          // The picture is still what's selected.
          onMouseDown={(event) => event.preventDefault()}
        />
      ))}
      {size && <output>{size.map(inches).join(" × ")} in</output>}
    </div>
  );
}

const inches = (points: number) => (points / 72).toFixed(1);
