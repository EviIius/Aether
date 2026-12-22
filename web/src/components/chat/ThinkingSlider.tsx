import {
  useEffect,
  useId,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import type { Model } from "@/lib/api";
import { Switch } from "@/components/ui/switch";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import {
  magnet,
  thinkingGlow,
  thinkingIndex,
  thinkingStops,
} from "@/lib/thinking";

/** Sparks thrown when the knob reaches the model's top level: angle, reach and size. */
const SPARKS = Array.from({ length: 18 }, (_, i) => ({
  angle: i * 20 + (i % 3) * 5,
  reach: 26 + ((i * 7) % 14),
  size: 3 + (i % 3),
}));

/** How hard the model thinks: one slider with a stop for each level the model offers. The
 * knob clings to the stops, the colour rises with the level, and the top one gets a small
 * celebration. A model that only thinks or doesn't gets a switch. */
export function ThinkingSlider({
  reasoning,
  value,
  onChange,
  label = "Thinking",
}: {
  reasoning: Model["reasoning"];
  /** The chosen level, or nothing when the model decides. */
  value?: string | null;
  /** Null hands the choice back to the model. */
  onChange: (level: string | null) => void;
  label?: string;
}) {
  const stops = thinkingStops(reasoning);
  const hint = useId();
  const reduced = useReducedMotion();
  const rail = useRef<HTMLDivElement>(null);
  // Where a finger is on the rail while it holds the knob, from 0 to 1.
  const [held, setHeld] = useState<number | null>(null);
  const [burst, setBurst] = useState(0);
  // The new level shows at once; the saved one takes over when it arrives (or, if saving
  // failed, a few seconds later).
  const [asked, setAsked] = useState<{
    level: string | null;
    before?: string | null;
  }>();
  useEffect(() => {
    if (!asked) return;
    const timer = setTimeout(() => setAsked(undefined), 4000);
    return () => clearTimeout(timer);
  }, [asked]);
  const last = stops.length - 1;
  const chosen = thinkingIndex(
    stops,
    asked && asked.before === value ? asked.level : value,
  );
  const change = (level: string | null) => {
    setAsked({ level, before: value });
    onChange(level);
  };
  const top =
    last > 1 && thinkingGlow(reasoning, stops[last].id) === "ultra"
      ? last
      : undefined;

  if (last < 1) return null;
  if (last === 1 && stops.some((stop) => stop.id === "off")) {
    const on = (chosen < 0 ? stops[1] : stops[chosen]).id !== "off";
    const next = stops.find((stop) => (stop.id === "off") === on)!;
    return (
      <label className="inset-row">
        <span className="inset-row-text">
          <span className="inset-row-title">{label}</span>
          <span className="inset-row-hint">
            {on
              ? "Thinks before every answer."
              : "Answers straight away, without thinking first."}
          </span>
        </span>
        <Switch
          aria-label={label}
          checked={on}
          onCheckedChange={() => change(next.level)}
        />
      </label>
    );
  }

  const index =
    held !== null
      ? Math.round(held * last)
      : chosen < 0
        ? Math.round(last / 2)
        : chosen;
  const at = held !== null ? magnet(held, last) : index / last;
  const stop = stops[index];
  // The model decides and doesn't say how much: the knob rests, dimmed, in the middle.
  const resting = held === null && chosen < 0;
  const glow = resting ? undefined : thinkingGlow(reasoning, stop.id);

  const reached = (next: number, before: number) => {
    if (next === before) return;
    // A tick under the finger where the browser can (Android; iPhone Safari has none).
    navigator.vibrate?.(next === top ? 18 : 6);
    if (next === top && !reduced) setBurst((count) => count + 1);
  };
  const follow = (event: PointerEvent<HTMLDivElement>) => {
    const box = rail.current!.getBoundingClientRect();
    const knob = box.height;
    const place = (event.clientX - box.left - knob / 2) / (box.width - knob);
    const next = Math.min(1, Math.max(0, place));
    reached(Math.round(next * last), index);
    setHeld(next);
  };
  const choose = (next: number) => {
    const to = Math.min(last, Math.max(0, next));
    if (to === chosen) return;
    reached(to, index);
    change(stops[to].level);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const to = {
      ArrowRight: index + 1,
      ArrowUp: index + 1,
      ArrowLeft: index - 1,
      ArrowDown: index - 1,
      Home: 0,
      End: last,
    }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    // Menus and lists round it use the same keys.
    event.stopPropagation();
    choose(to);
  };

  return (
    <div
      className="think"
      data-glow={glow}
      data-held={held !== null || undefined}
      data-resting={resting || undefined}
      style={{ "--at": at, "--t": index / last } as CSSProperties}
    >
      <div className="think-head">
        <span className="think-title">{label}</span>
        <span className="think-level">
          {resting ? (
            <span className="think-default">Model decides</span>
          ) : (
            <>
              <b key={stop.id}>{stop.name}</b>
              {stop.everyday && <span className="think-default">default</span>}
            </>
          )}
        </span>
      </div>
      <div
        ref={rail}
        className="think-rail"
        role="slider"
        tabIndex={0}
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={last}
        aria-valuenow={index}
        aria-valuetext={
          resting
            ? "Model decides"
            : `${stop.name}${stop.everyday ? ", model default" : ""}`
        }
        aria-describedby={hint}
        // A sheet that closes by dragging must leave this alone.
        data-vaul-no-drag=""
        onKeyDown={onKeyDown}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          follow(event);
        }}
        onPointerMove={(event) => {
          if (held !== null) follow(event);
        }}
        onPointerUp={() => {
          if (held === null) return;
          setHeld(null);
          choose(Math.round(held * last));
        }}
        onPointerCancel={() => setHeld(null)}
        onLostPointerCapture={() => setHeld(null)}
      >
        <span className="think-track" aria-hidden>
          <span className="think-fill">
            <span className="think-sparks" />
          </span>
          {stops.map((item, i) => (
            <i
              key={item.id}
              className="think-stop"
              data-passed={i <= index || undefined}
              data-everyday={item.everyday || undefined}
              style={{ "--stop": i / last } as CSSProperties}
            />
          ))}
        </span>
        <span className="think-knob" aria-hidden>
          {burst > 0 && index === top && (
            <span key={burst} className="think-burst">
              {SPARKS.map((spark) => (
                <i
                  key={spark.angle}
                  style={
                    {
                      "--angle": `${spark.angle}deg`,
                      "--reach": `${spark.reach}px`,
                      "--size": `${spark.size}px`,
                    } as CSSProperties
                  }
                />
              ))}
            </span>
          )}
        </span>
      </div>
      <p className="think-hint" id={hint}>
        <span key={resting ? "resting" : stop.id}>
          {resting
            ? "Drag to choose how hard it thinks in this chat."
            : stop.hint}
        </span>
        {chosen >= 0 &&
          !stops[chosen].everyday &&
          !stops.some((item) => item.everyday) && (
            <button type="button" onClick={() => change(null)}>
              Let the model decide
            </button>
          )}
      </p>
    </div>
  );
}
