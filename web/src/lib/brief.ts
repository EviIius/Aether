import type { components } from "@/lib/api-types";

/* The daily brief: its shape in words, kept apart from the screens that show it (Home, its
   chat, the Scheduled page). The server puts every brief in this shape (brief/service.py). */

export type Brief = components["schemas"]["Brief"];
export type BriefSettings = components["schemas"]["BriefSettings"];
export type BriefWeather = components["schemas"]["BriefWeather"];
export type BriefInfo = components["schemas"]["BriefInfo"];
export type Sky = BriefWeather["sky"];

export type BriefItem = { headline: string; text: string };
export type BriefSection = {
  topic: string;
  items: BriefItem[];
  /** What it says when there's nothing to tell: "Nothing new." */
  quiet?: string;
};

const BULLET = /^\s*[-*•]\s+/;

function item(raw: string): BriefItem {
  const text = raw.replace(BULLET, "").trim();
  // A small model likes a dash after the headline; the minus of "-5%" stays.
  const bold =
    /^\*\*(.+?)\*\*\s*[.:]?\s*(?:[\u2013\u2014]\s*|-\s+)?([\s\S]*)$/.exec(text);
  if (bold)
    return { headline: bold[1]!.replace(/[.:]$/, ""), text: bold[2]!.trim() };
  // Its headline is still being written.
  const half = /^\*\*?([^*]*)\*?$/.exec(text);
  if (half) return { headline: half[1]!.trim(), text: "" };
  // No headline of its own: the first sentence is it.
  const first = /^(.{12,110}?[.!?])\s+([\s\S]+)$/.exec(text);
  return first
    ? { headline: first[1]!.replace(/\.$/, ""), text: first[2]!.trim() }
    : { headline: text.replace(/\.$/, ""), text: "" };
}

const plain = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();

/** A brief as the first sentence, then its topics with their stories. The server keeps
 * finished ones in that shape; one that's still being written may mark its topics some other
 * way, so those are known by their names. */
export function parseBrief(
  content: string,
  topics: string[] = [],
): {
  lead: string;
  sections: BriefSection[];
} {
  const names = new Map(topics.map((topic) => [plain(topic), topic]));
  const text = content
    .split("\n")
    .map((line) => {
      const marked = /^\s*(?:#{1,6}\s+(.+)|\*\*([^*]+)\*\*\s*:?)\s*$/.exec(
        line,
      );
      const topic = marked && names.get(plain(marked[1] ?? marked[2] ?? ""));
      return topic ? `### ${topic}` : line;
    })
    .join("\n");
  const [first = "", ...rest] = text.split(/^###\s+/m);
  // Half a heading or bullet isn't part of the sentence.
  const lead = first.split(/^\s*(?:#|[-*•]|\d+[.)])/m)[0]!;
  const sections = rest.map((part) => {
    const [topic = "", ...lines] = part.split("\n");
    const items: string[] = [];
    let quiet = "";
    for (const line of lines) {
      if (BULLET.test(line)) items.push(line);
      else if (items.length) items[items.length - 1] += "\n" + line;
      else quiet += line + " ";
    }
    return {
      topic: topic.trim(),
      items: items.map(item).filter((one) => one.headline),
      ...(items.length ? {} : { quiet: quiet.trim() || undefined }),
    };
  });
  return { lead: lead.trim(), sections };
}

/** 28° in the unit the place reads. */
export function degrees(celsius: number, fahrenheit = true) {
  const value = Math.round(fahrenheit ? (celsius * 9) / 5 + 32 : celsius);
  return `${Object.is(value, -0) ? 0 : value}°`;
}

const local = (at: string) => new Date(at.length === 10 ? at + "T12:00" : at);

/** "3 PM", in the place's own time ("2026-12-22T15:00" has no zone on purpose). */
export function hourLabel(at: string, locale?: string) {
  return local(at).toLocaleTimeString(locale, { hour: "numeric" });
}

export const isNight = (at: Date | string) => {
  const hour = (typeof at === "string" ? local(at) : at).getHours();
  return hour >= 20 || hour < 6;
};

/** "Tuesday, December 22". */
export function dayLabel(day: string, locale?: string) {
  return local(day).toLocaleDateString(locale, {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
}

/** "Today’s brief", "Monday’s brief": its name once it's folded. */
export function briefName(day: string, now = new Date(), locale?: string) {
  const date = local(day);
  return date.toDateString() === now.toDateString()
    ? "Today’s brief"
    : `${date.toLocaleDateString(locale, { weekday: "long" })}’s brief`;
}

/** The weather in a few words: what changes today, or how it is now. */
export function skyLine(weather: BriefWeather) {
  if (weather.note) return weather.note;
  const words = weather.condition || "Dry";
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** How Home shows the newest brief: in full until it's read, then as one line for the rest
 * of the day, and not at all once it's a few days old. */
export function placeOnHome(
  brief: Brief | undefined,
  now = new Date(),
): "none" | "full" | "line" {
  const edition = brief?.latest?.message;
  if (!brief?.routine || !edition?.brief) return "none";
  if (edition.status === "streaming") return "full";
  const age = Math.round(
    (new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() -
      new Date(local(edition.brief.day).setHours(0, 0, 0, 0)).getTime()) /
      86_400_000,
  );
  if (age > 1) return "none";
  if (edition.status !== "complete")
    return age <= 0 && !edition.brief.seen_at ? "full" : "none";
  return edition.brief.seen_at || age > 0 ? "line" : "full";
}
