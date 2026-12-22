import type { Chat, Message, Model } from "./api";
import type { ImageJob } from "./image-events";

// Explicit display alias from the reviewed B4 example; never capability metadata.
const displayAliases: Record<string, string> = {
  "qwen3.8:27b-atelier-eval-32k": "Qwen 3.8 27B · Atelier eval · 32K",
};
export function modelLabel(model?: Pick<Model, "model_id" | "display_name">) {
  if (!model) return "Choose model";
  return model.display_name && model.display_name !== model.model_id
    ? model.display_name
    : (displayAliases[model.model_id] ?? model.display_name ?? model.model_id);
}
/** A model's facts, short ones first, for one line that wraps between them (Settings). */
export function modelFacts(model: Model): string[] {
  const k = (tokens?: number | null) => `${Math.round((tokens ?? 0) / 1024)}K`;
  const limit = model.context_limit ?? model.context_max;
  return [
    model.params,
    model.quant,
    model.size_bytes ? `${(model.size_bytes / 1e9).toFixed(1)} GB` : "",
    model.context_length ? `${k(model.context_length)} context` : "",
    limit && limit !== model.context_length ? `up to ${k(limit)}` : "",
    model.loaded ? "Loaded" : "Not loaded",
    model.vision ? "Vision" : "",
    model.reasoning ? "Thinking" : "",
    model.embedding ? "For Library search" : "",
  ].filter((fact): fact is string => !!fact);
}
/** A short label for a thinking level. `xhigh` reads "Max" for models whose top level it
 * is, and "Extra" next to a real `max` (Qwen4 offers both). */
export function thinkingLabel(level: string, options: readonly string[] = []) {
  if (level === "xhigh") return options.includes("max") ? "Extra" : "Max";
  return level[0].toUpperCase() + level.slice(1);
}
/** The spoken and tooltip name for a thinking level. */
export function thinkingName(level: string, options: readonly string[] = []) {
  if (level === "auto") return "Model default";
  if (level === "xhigh" && options.includes("max")) return "Extra high";
  return thinkingLabel(level, options);
}
export function followupImage(path: Message[]): ImageJob | undefined {
  const last = path.at(-1);
  if (last?.role !== "assistant" || last.kind !== "image") return;
  if (
    last.images?.some(
      (job) =>
        !["complete", "cancelled", "failed", "interrupted"].includes(job.state),
    )
  )
    return;
  return last.images
    ?.slice()
    .reverse()
    .find((job) => job.state === "complete" && job.image_bytes > 0);
}
export function replyState(message: Message) {
  if (
    message.role !== "assistant" ||
    message.kind === "image" ||
    message.status === "streaming"
  )
    return;
  if (message.status === "stopped") return "Stopped";
  if (!message.error && !message.content.trim()) return "No answer";
}

/** History is pinned-first; starter recency must use activity dates instead. */
export function recentChats(chats: Chat[]) {
  return chats
    .filter((chat) => chat.current_leaf_id)
    .sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""))
    .slice(0, 2);
}

/** A recent prompt as a chip shows its words, with any address shortened to the site
 * ("https://docs.google.com/forms/d/…" reads "docs.google.com"), and Markdown marks
 * dropped; tapping it still puts the whole prompt in the box. */
export function chipLabel(prompt: string) {
  const plain = prompt
    .replace(/https?:\/\/([^\s/?#]+)[^\s]*/gi, (_, host: string) =>
      host.replace(/^www\./i, ""),
    )
    .replace(/\*\*|__|`/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return plain || prompt;
}
