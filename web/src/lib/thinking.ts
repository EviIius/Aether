import type { Model } from "@/lib/api";
import { thinkingName } from "@/lib/chat-presentation";

type Reasoning = Model["reasoning"];

/** One stop on the thinking slider: a level the model itself offers, so the slider never
 * promises what the model can't do. */
export type ThinkingStop = {
  /** The level to ask for; null leaves it to the model (its own everyday level). */
  level: string | null;
  /** The model's name for the level, also when `level` is null. */
  id: string;
  name: string;
  hint: string;
  everyday: boolean;
};

const HINTS: Record<string, string> = {
  off: "Answers straight away.",
  on: "Thinks before every answer.",
  minimal: "A quick thought first.",
  low: "A quick thought first.",
  medium: "Thinks a little.",
  high: "Thinks longer, for harder questions.",
  xhigh: "Takes its time, for hard questions.",
  max: "Thinks as long as it needs. The slowest.",
};

/** The model's own level, when it names one, and the levels above it. */
function scale(reasoning: Reasoning) {
  const levels = reasoning?.options ?? [];
  const base =
    reasoning?.default && levels.includes(reasoning.default)
      ? reasoning.default
      : undefined;
  // Levels come lowest first. Without a named default, only the clearly high ones count.
  const above = base
    ? levels.slice(levels.indexOf(base) + 1)
    : levels
        .slice(1)
        .filter(
          (level, index, rest) =>
            ["high", "xhigh", "max"].includes(level) ||
            index === rest.length - 1,
        );
  return { levels, base, above };
}

export function thinkingStops(reasoning: Reasoning): ThinkingStop[] {
  const { levels, base } = scale(reasoning);
  return levels.map((id) => ({
    level: id === base ? null : id,
    id,
    name: thinkingName(id, levels),
    hint:
      id === base && levels.length > 2
        ? "How much this model thinks by itself."
        : (HINTS[id] ?? ""),
    everyday: id === base,
  }));
}

/** Where a value sits on the slider, or -1 when the model decides and doesn't say. */
export function thinkingIndex(stops: ThinkingStop[], value?: string | null) {
  if (!value || value === "default" || value === "auto")
    return stops.findIndex((stop) => stop.everyday);
  return stops.findIndex((stop) => stop.id === value);
}

/** Whether a level is above the model's own: that's when the composer lights up. On
 * Qwen4, High is the everyday level, so the light starts at Extra high. */
export function thinkingGlow(
  reasoning: Reasoning,
  level?: string | null,
): "deep" | "ultra" | undefined {
  const { above } = scale(reasoning);
  if (!level || !above.includes(level)) return undefined;
  return above.length > 1 && level === above.at(-1) ? "ultra" : "deep";
}

/** The level beside the model's name in the message box ("Qwen4 35B High"). Nothing for a
 * model that doesn't think, or that decides by itself and doesn't say. */
export function thinkingTag(reasoning: Reasoning, value?: string | null) {
  const stops = thinkingStops(reasoning);
  const stop = stops[thinkingIndex(stops, value)];
  if (!stop) return undefined;
  if (stop.id === "off") return "No thinking";
  if (stop.id === "on") return stop.everyday ? undefined : "Thinking";
  return stop.name;
}

/** Whether a model can be asked for a level. A chat keeps its level when its model changes,
 * and the new one may not offer it. */
export function offersThinking(reasoning: Reasoning, level: unknown) {
  if (typeof level !== "string" || level === "default") return true;
  return reasoning ? reasoning.options.includes(level) : level === "off";
}

/** Where the knob is drawn while a finger holds it: it clings to a stop and lets go
 * halfway to the next, so each level is felt. `at` and the answer run from 0 to 1. */
export function magnet(at: number, last: number) {
  const place = Math.min(1, Math.max(0, at)) * last;
  const stop = Math.round(place);
  const off = place - stop;
  return (stop + off * (Math.abs(off) * 2) ** 1.4) / last;
}
