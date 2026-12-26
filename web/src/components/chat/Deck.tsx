import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Thumb } from "@/components/reader/Thumb";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import type { Message } from "@/lib/api";
import { sketches, type Sketch } from "@/lib/deck";
import { fileRef, files, openSlide, type SlidesModel } from "@/lib/files";
import { cn } from "@/lib/utils";

/** How wide a slide is for its height, until its file says so. */
const WIDE = 16 / 9;

/** A slide as its words say it: laid out at its full size and drawn small, as the real ones are. */
function Drawn({ kind, title, lines, rows }: Sketch) {
  return (
    <span className="sketch" data-kind={kind} aria-hidden>
      <span className="sketch-title">{title}</span>
      <span className="sketch-bar" />
      {rows.length > 0 ? (
        <span
          className="sketch-table"
          style={{ gridTemplateColumns: `repeat(${rows[0]!.length}, auto)` }}
        >
          {rows.slice(0, 8).flatMap((cells, row) =>
            rows[0]!.map((_, at) => (
              <span key={`${row}-${at}`} data-head={row === 0 || undefined}>
                {cells[at]}
              </span>
            )),
          )}
        </span>
      ) : (
        lines.length > 0 && (
          <span className="sketch-lines">
            {lines.slice(0, 8).map(({ text, level, sign }, at) => (
              <span key={at} data-level={level || undefined}>
                {sign && <i>{sign}</i>}
                <span>{text}</span>
              </span>
            ))}
          </span>
        )
      )}
    </span>
  );
}

/** Whether something is or was near what's looked at. A long chat can have many of them. */
function useNear(on: boolean) {
  const at = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    if (!on || near || !at.current) return;
    const watch = new IntersectionObserver(
      ([entry]) => entry?.isIntersecting && setNear(true),
      { rootMargin: "600px" },
    );
    watch.observe(at.current);
    return () => watch.disconnect();
  }, [on, near]);
  return [at, near] as const;
}

/** The presentation that an answer is: its slides side by side, coming as they're written, and once
 * they're all there as the file has them. A tap opens it at that slide, to read and change it.
 * `file` is the line under them, which says how many there are. */
export function Deck({
  message,
  title,
  file,
}: {
  message: Message;
  title: string;
  file: (note: string) => ReactNode;
}) {
  const live = message.status === "streaming";
  const still = useReducedMotion();
  const said = useMemo(() => sketches(message.content), [message.content]);
  const ref = fileRef.answer(message.id, "pptx");
  const [card, near] = useNear(!live);
  const model = useQuery({
    queryKey: ["file-model", ref],
    queryFn: () => files.model<SlidesModel>(ref),
    enabled: near,
    retry: false,
    staleTime: 60_000,
  }).data;
  const count = model?.slides.length ?? said.length;
  const { width = WIDE, height = 1 } = model?.size ?? {};

  const row = useRef<HTMLDivElement>(null);
  const [ends, setEnds] = useState({ start: true, end: true });
  const look = () => {
    const { scrollLeft, clientWidth, scrollWidth } = row.current!;
    const start = scrollLeft < 8;
    const end = scrollLeft + clientWidth > scrollWidth - 8;
    setEnds((old) =>
      old.start === start && old.end === end ? old : { start, end },
    );
  };
  // The one that's written now is seen, unless he looks at another one; at the end it begins again.
  const own = useRef(false);
  const wrote = useRef(live);
  useLayoutEffect(() => {
    const box = row.current!;
    if (!own.current && (live || wrote.current)) {
      const behavior = still ? "auto" : "smooth";
      box.scrollTo({ left: live ? box.scrollWidth : 0, behavior });
      wrote.current = live;
    }
    look();
  }, [count, live, still]);
  const taken = () => {
    own.current = true;
  };
  const turn = (by: 1 | -1) => {
    taken();
    row.current!.scrollBy({
      left: by * Math.max(300, row.current!.clientWidth - 120),
      behavior: still ? "auto" : "smooth",
    });
  };
  const [focused, setFocused] = useState(0);
  const step = (event: KeyboardEvent) => {
    const to = {
      ArrowRight: focused + 1,
      ArrowLeft: focused - 1,
      Home: 0,
      End: count - 1,
    }[event.key];
    if (to === undefined || event.metaKey || event.ctrlKey || event.altKey)
      return;
    event.preventDefault();
    taken();
    const slide = row.current!.children[
      Math.min(count - 1, Math.max(0, to))
    ] as HTMLElement | undefined;
    slide?.focus();
  };

  return (
    <div
      ref={card}
      role="group"
      aria-label={`Presentation ${title}`.trim()}
      className="deck-card"
      data-slot="deck"
      data-live={live || undefined}
    >
      <div className="deck-window">
        <div
          ref={row}
          className="deck-row"
          data-scrolls
          onScroll={look}
          onWheel={taken}
          onPointerDown={taken}
          onKeyDown={step}
        >
          {Array.from({ length: count }, (_, at) => {
            const sketch = said[at];
            const real = model?.slides[at];
            return (
              <button
                key={at}
                type="button"
                className="deck-slide"
                style={{ aspectRatio: width / height }}
                tabIndex={at === Math.min(focused, count - 1) ? 0 : -1}
                aria-label={`Slide ${at + 1} of ${count}${sketch && count === said.length ? `: ${sketch.title}` : ""}`}
                aria-disabled={live || undefined}
                onFocus={() => setFocused(at)}
                onClick={() => {
                  if (!live)
                    void openSlide(ref, `${title || "Presentation"}.pptx`, at);
                }}
              >
                {sketch && count === said.length && <Drawn {...sketch} />}
                {real && (
                  <Thumb
                    of={model!.version}
                    shape={width / height}
                    picture={async () => {
                      const { drawSlide } =
                        await import("@/components/reader/slide");
                      const { size } = model!;
                      const picture = (part: string) =>
                        files.picture(ref, part);
                      return drawSlide(real, size, picture, false);
                    }}
                  />
                )}
                <span className="deck-number" aria-hidden>
                  {at + 1}
                </span>
              </button>
            );
          })}
        </div>
        {(["start", "end"] as const).map((side) => (
          <button
            key={side}
            type="button"
            className={cn("deck-turn", `deck-turn-${side}`)}
            data-gone={ends[side] || live || undefined}
            tabIndex={-1}
            aria-hidden
            onClick={() => turn(side === "end" ? 1 : -1)}
          >
            {side === "end" ? <ChevronRight /> : <ChevronLeft />}
          </button>
        ))}
      </div>
      {!live && file(`${count} slide${count === 1 ? "" : "s"}`)}
    </div>
  );
}
