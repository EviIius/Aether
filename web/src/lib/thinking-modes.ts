import type { Model } from "@/lib/api";
import { thinkingName } from "@/lib/chat-presentation";

/** Chat controls' modes. Each one is a thinking level the model itself offers, so a mode
 * never promises what the model can't do, and Tools › Thinking shows the same choice. */
export type ThinkingMode = {
  id: "quick" | "balanced" | "deep" | "ultra";
  label: string;
  /** The level to ask for; null leaves it to the model. */
  level: string | null;
  hint: string;
};
type Reasoning = Model["reasoning"];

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

export function thinkingModes(reasoning: Reasoning): ThinkingMode[] {
  const { levels, base, above } = scale(reasoning);
  if (!levels.length) return [];
  const name = (level: string) => thinkingName(level, levels);
  const modes: ThinkingMode[] = [];
  if (levels[0] !== base)
    modes.push({
      id: "quick",
      label: "Quick",
      level: levels[0],
      hint:
        levels[0] === "off"
          ? "Answers straight away, without thinking first."
          : "Thinks only briefly before answering.",
    });
  modes.push({
    id: "balanced",
    label: "Balanced",
    level: null,
    hint: `Thinks as much as this model normally does${
      base && !["on", "off"].includes(base) ? ` (${name(base)})` : ""
    }.`,
  });
  if (above.length)
    modes.push({
      id: "deep",
      label: "Deep",
      level: above[0],
      hint:
        above[0] === "on"
          ? "Thinks before every answer."
          : `Thinks longer before answering (${name(above[0])}).`,
    });
  if (above.length > 1)
    modes.push({
      id: "ultra",
      label: "Ultra",
      level: above.at(-1)!,
      hint: `Thinks as hard as it can (${name(above.at(-1)!)}). The slowest.`,
    });
  // One choice is no choice.
  return modes.length > 1 ? modes : [];
}

/** The mode a thinking level stands for, or undefined for a level between modes. */
export function thinkingMode(reasoning: Reasoning, level?: string | null) {
  const { base } = scale(reasoning);
  const asked = !level || level === "default" || level === base ? null : level;
  return thinkingModes(reasoning).find((mode) => mode.level === asked);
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
