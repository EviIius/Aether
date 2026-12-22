import type { components } from "@/lib/api-types";
import { dayName, timeOf, type Routine } from "@/lib/routines";

/* Watches: "tell me when…". On the server a watch is a scheduled task that looks at a page, or
 * at the news, and only speaks up when it happens. */
export type WatchState = components["schemas"]["WatchState"];
export type Watch = Routine & { watch: WatchState };

export const isWatch = (routine: Routine): routine is Watch =>
  routine.kind === "watch" && !!routine.watch;

/** How often one can look, in minutes. */
export const CADENCES = [
  { value: 15, label: "15 min" },
  { value: 60, label: "Hour" },
  { value: 360, label: "6 hours" },
  { value: 1440, label: "Day" },
];

/** "Every hour", "Every 15 minutes", "Once a day". */
export function everyLabel(minutes: number) {
  if (minutes === 1440) return "Once a day";
  if (minutes === 60) return "Every hour";
  return minutes % 60
    ? `Every ${minutes} minutes`
    : `Every ${minutes / 60} hours`;
}

/** "just now", "12 min ago", "3 hours ago", "yesterday", "on Sunday", "on Dec 12". */
export function agoLabel(iso: string, now = new Date(), locale?: string) {
  const minutes = Math.floor((now.getTime() - Date.parse(iso)) / 60000);
  if (!Number.isFinite(minutes)) return "";
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const day = dayName(iso, now, locale);
  if (day === "today") {
    const hours = Math.floor(minutes / 60);
    return hours === 1 ? "1 hour ago" : `${hours} hours ago`;
  }
  return day === "yesterday" ? day : `on ${day}`;
}

/** When something was said: "2:19 PM", "Yesterday, 2:19 PM", "Sunday, 2:19 PM". */
export function saidAt(iso: string, now = new Date(), locale?: string) {
  const day = dayName(iso, now, locale);
  const time = timeOf(iso, locale);
  return day === "today"
    ? time
    : `${day.charAt(0).toUpperCase()}${day.slice(1)}, ${time}`;
}

/** Where a watch looks, in a word: its site, or the news. */
export function whereLabel(url: string | null | undefined) {
  if (!url) return "The news";
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/** Watches as the page lists them: what has something to tell first, then the ones that look,
 * then the ones that are off; the newest first in each. */
export function watchList(routines: Routine[]): Watch[] {
  const place = (task: Watch) => (task.watch.alert ? 0 : task.enabled ? 1 : 2);
  return routines
    .filter(isWatch)
    .sort(
      (a, b) => place(a) - place(b) || b.created_at.localeCompare(a.created_at),
    );
}

const ADDRESS = /https?:\/\/[^\s<>"]+/i;

/** An address that was typed or pasted along with the words, taken out of them. */
export function splitAddress(text: string): { text: string; url: string } {
  const found = ADDRESS.exec(text)?.[0].replace(/[.,;:!?'")\]}]+$/, "") ?? "";
  if (!found) return { text, url: "" };
  const [before = "", rest = ""] = text.split(found);
  const after = rest.replace(/^[\s.,;:!?'")\]}>]+/, "");
  const lead = /[\s,;:(<-]+(?:(?:at|here|on|from|see)[\s:]*)?$/i;
  return {
    text: `${before.replace(lead, "")} ${after}`.trim(),
    url: found,
  };
}

const ASK =
  /^\W*(?:(?:please|can you|could you|would you|hey|and|ok(?:ay)?)[\s,]+)*(?:(?:let me know|tell me|notify me|alert me|ping me|message me|text me)\s+(?:only\s+)?(?:as soon as|the moment|when(?:ever)?|if|once)\b|watch\s+(?:for|out for|this page|https?:)|keep an eye (?:on|out)|keep (?:watching|checking)|look out for)/i;
/** What would be different when it happens. */
const TURN =
  /\b(?:(?:back |out of )?in stock|restock\w*|(?:is|are|gets?|becomes?) (?:back|available|cheaper|released|out|announced|published|open|approved|updated|live|cancell?ed|decided|sold out|on sale)|(?:comes?|goes) (?:back|out|on sale|up|down|below|under|live)|(?:drops?|falls?|dips?|sinks?|rises?|costs?) (?:below|under|above|over|less|more|to|by)|(?:below|under|less than) [$€£]?\d|cheaper|tickets|launch(?:es)?|releases?|opens?|reopens?|announces?|publishe?s?|changes?|updates?|decides?|(?:any|some)thing (?:new|changes)|news (?:about|on))\b/i;
/** About this chat, or about the past: not something to watch for. */
const NOT =
  /\b(?:when|if|once|as soon as|the moment)\s+(?:you|we|it'?s (?:done|ready|ok(?:ay)?)|this is|that'?s)\b|\b(?:was|were|did|had|ended|began|started|happened|came|died)\b/i;

/** Whether a message asks to be told when something happens: "let me know when the Larch 250 is
 * back in stock". "Tell me when the war ended" is a question, and "tell me when you're done" is
 * about the chat. It's only offered, so a miss costs nothing. */
export function asksToWatch(text: string) {
  const words = text.trim();
  if (words.length > 400 || words.split("\n").length > 4) return false;
  const lead = ASK.exec(words);
  if (!lead || NOT.test(words)) return false;
  return ADDRESS.test(words) || TURN.test(words.slice(lead[0].length));
}
