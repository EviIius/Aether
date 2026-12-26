import { ChevronLeft } from "lucide-react";
import { segments } from "@/lib/segments";
import { paintsOf } from "./colours";
import type { Paint } from "./slide";
import { Swatches } from "./Tools";

/** What something on a slide is filled with, or the line around it: in the card beside it
 * (ThingLayer.tsx), in place of what else there is to do to it. */

export type Way = "fill" | "line";
/** What it's called: a line is all that something is, or what's around it. */
export const nameOf = (way: Way, lone: boolean) =>
  way === "fill" ? "Fill" : lone ? "Line" : "Outline";
/** How wide a line can be, in points, and what a new one is. */
const WIDTHS = [0.5, 1, 2, 4];
const USUAL = 1;

/** A dot in the colour something has, or a ring in that of its line. Several may have others. */
export function Dot({ way, now }: { way: Way; now: Paint }) {
  return (
    <span
      className="paint-dot"
      data-way={way}
      data-none={now[way] === "" || undefined}
      data-mixed={now[way] === undefined || undefined}
      style={now[way] ? { color: now[way] } : undefined}
      aria-hidden
    />
  );
}

export function PaintCard({
  way,
  lone,
  palette,
  now,
  onPaint,
  onBack,
}: {
  way: Way;
  /** It's nothing but a line. */
  lone: boolean;
  palette?: string[];
  /** The colours it has: nothing where several have others. */
  now: Paint;
  onPaint: (paint: Paint) => void;
  onBack: () => void;
}) {
  const { line, width = 0 } = now;
  const give = (colour: string | null) =>
    onPaint({
      [way]: colour ?? "",
      // Where there was none it's as wide as one usually is.
      ...(way === "line" && colour && !line && { width: USUAL }),
    });
  return (
    <div className="paint-card" role="group" aria-label={nameOf(way, lone)}>
      <header>
        <button type="button" className="word-back" onClick={onBack}>
          <ChevronLeft aria-hidden />
          {nameOf(way, lone)}
        </button>
        {!lone && (
          <button
            type="button"
            className="paint-none"
            aria-pressed={now[way] === ""}
            onClick={() => give(null)}
          >
            <Dot way={way} now={{ [way]: "" }} />
            None
          </button>
        )}
      </header>
      <Swatches all={paintsOf(palette)} chosen={now[way]} onChoose={give} />
      {way === "line" && (
        <span
          className="word-choices"
          role="group"
          aria-label="Width in points"
          data-segments
          ref={segments}
        >
          {WIDTHS.map((one) => (
            <button
              key={one}
              type="button"
              aria-label={`${one} pt`}
              aria-pressed={!!line && Math.abs(width - one) < 0.1}
              onClick={() =>
                onPaint({
                  width: one,
                  ...(!line && { line: palette?.[1] ?? "#000000" }),
                })
              }
            >
              <i style={{ height: 1 + one * 1.25 }} aria-hidden />
            </button>
          ))}
        </span>
      )}
    </div>
  );
}
