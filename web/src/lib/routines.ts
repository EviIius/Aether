import { createContext } from "react";
import type { components } from "@/lib/api-types";

export type Routine = components["schemas"]["Routine"];
export type RoutineSchedule = components["schemas"]["RoutineSchedule"];

/** 0 is Monday, as on the server. */
export const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const LONG_DAY_NAMES = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];
export const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];
export const WEEKDAYS = [0, 1, 2, 3, 4];

export function clockTime(time: string, locale?: string) {
  const [hour, minute] = time.split(":").map(Number);
  return new Date(2000, 0, 3, hour, minute).toLocaleTimeString(locale, {
    hour: "numeric",
    minute: "2-digit",
  });
}

/** "Weekdays · 7:00 AM", "Every Sunday · 9:30 PM", "Mon, Wed · 6:15 PM". */
export function describeSchedule(schedule: RoutineSchedule, locale?: string) {
  const days = [...schedule.days].sort((a, b) => a - b);
  const key = days.join();
  const when =
    days.length === 7
      ? "Every day"
      : key === WEEKDAYS.join()
        ? "Weekdays"
        : key === "5,6"
          ? "Weekends"
          : days.length === 1
            ? `Every ${LONG_DAY_NAMES[days[0]!]}`
            : days.map((day) => DAY_NAMES[day]).join(", ");
  return `${when} · ${clockTime(schedule.time, locale)}`;
}

/** "Next: tomorrow 7:00 AM" style label for a routine's next run. */
export function nextRunLabel(
  iso: string | null | undefined,
  now = new Date(),
  locale?: string,
) {
  if (!iso) return "Paused";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const time = date.toLocaleTimeString(locale, {
    hour: "numeric",
    minute: "2-digit",
  });
  const day = (d: Date) =>
    new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(date) - day(now)) / 86400000);
  if (days === 0) return `Next: today ${time}`;
  if (days === 1) return `Next: tomorrow ${time}`;
  return `Next: ${date.toLocaleDateString(locale, { weekday: "long" })} ${time}`;
}

export function localZone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function routinesByChat(routines: Routine[] | undefined) {
  return new Map((routines ?? []).map((routine) => [routine.chat_id, routine]));
}

/** The user turns that routine runs added, so the thread can say so. */
export const RoutineRuns = createContext<ReadonlySet<string>>(new Set());

const DAY_WORDS: Record<string, number> = {
  mon: 0,
  monday: 0,
  tue: 1,
  tues: 1,
  tuesday: 1,
  wed: 2,
  wednesday: 2,
  thu: 3,
  thur: 3,
  thurs: 3,
  thursday: 3,
  fri: 4,
  friday: 4,
  sat: 5,
  saturday: 5,
  sun: 6,
  sunday: 6,
};
const DAY = String.raw`(?:mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)s?`;
const DAY_LIST = String.raw`${DAY}(?:\s*(?:,|and|&|\/)\s*${DAY})*`;
const TIME = String.raw`(?:at\s+)?(?:(noon|midday|midnight)|(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?)`;
const PART = String.raw`(morning|afternoon|evening|night)`;
const RECUR = new RegExp(
  String.raw`\b(?:(?:every|each)\s+(day|weekday|weekend|${PART}|${DAY_LIST})|(daily|weekdays|weekends|nightly)|on\s+(weekdays|weekends|${DAY_LIST}))\b`,
  "i",
);

function clock(hour: number, minute: number) {
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

/** "every weekday at 7, brief me on AI news" → weekdays at 07:00, "Brief me on AI news".
 * Deterministic, no model: it only recognises a repeat ("every…", "daily", "on Mondays")
 * with an optional time, and leaves everything else as the routine's prompt. */
export function parseSchedule(
  text: string,
): { schedule: Pick<RoutineSchedule, "days" | "time">; prompt: string } | null {
  const recur = RECUR.exec(text);
  if (!recur) return null;
  const word = (recur[1] ?? recur[3] ?? recur[4] ?? "").toLowerCase();
  let days: number[];
  let hour: number | null = null;
  if (["day", "daily"].includes(word)) days = EVERY_DAY;
  else if (["weekday", "weekdays"].includes(word)) days = WEEKDAYS;
  else if (["weekend", "weekends"].includes(word)) days = [5, 6];
  else if (
    ["morning", "afternoon", "evening", "night", "nightly"].includes(word)
  ) {
    days = EVERY_DAY;
    hour = { morning: 7, afternoon: 14, evening: 18, night: 21, nightly: 21 }[
      word
    ]!;
  } else {
    days = [
      ...new Set(
        (word.match(new RegExp(DAY, "gi")) ?? []).map(
          (d) => DAY_WORDS[d.toLowerCase().replace(/s$/, "")] ?? -1,
        ),
      ),
    ]
      .filter((d) => d >= 0)
      .sort((a, b) => a - b);
    if (!days.length) return null;
  }
  let minute = 0;
  let span = [recur.index, recur.index + recur[0].length];
  // A time right after the repeat ("every day at 7:30 pm"), or "at …" anywhere.
  const after = new RegExp(
    String.raw`^[\s,]*${TIME}\b(?:\s*(?:in\s+the\s+)?${PART})?`,
    "i",
  ).exec(text.slice(span[1]));
  const anywhere =
    /\bat\s+(?:noon|midday|midnight|\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?)\b/i.exec(
      text,
    );
  const timed =
    after && (after[1] || after[2])
      ? { match: after, start: span[1] }
      : anywhere
        ? {
            match: new RegExp(`^${TIME}`, "i").exec(anywhere[0])!,
            start: anywhere.index,
            whole: anywhere[0],
          }
        : null;
  if (timed) {
    const m = timed.match;
    if (m[1]) hour = m[1].toLowerCase() === "midnight" ? 0 : 12;
    else {
      let h = Number(m[2]);
      minute = Number(m[3] ?? 0);
      const meridiem = (m[4] ?? "").toLowerCase().replace(/\./g, "");
      const part = (m[5] ?? (hour === null ? "" : word)).toLowerCase();
      if (meridiem === "pm" && h < 12) h += 12;
      if (meridiem === "am" && h === 12) h = 0;
      if (
        !meridiem &&
        ["afternoon", "evening", "night"].includes(part) &&
        h < 12
      )
        h += 12;
      if (h > 23 || minute > 59) return null;
      hour = h;
    }
    const length = "whole" in timed ? timed.whole!.length : m[0].length;
    if (timed.start === span[1]) span = [span[0], span[1] + length];
    else span.push(timed.start, timed.start + length);
  }
  // Cut the schedule words out; what's left is the prompt.
  const cuts = [
    [span[0], span[1]],
    ...(span.length > 2 ? [[span[2], span[3]]] : []),
  ].sort((a, b) => b[0] - a[0]);
  let prompt = text;
  for (const [start, end] of cuts)
    prompt = prompt.slice(0, start) + " " + prompt.slice(end);
  prompt = prompt
    .replace(/\s+/g, " ")
    .replace(/^[\s,.:;–—-]+|[\s,;–—-]+$/g, "")
    .replace(/\s+([,.;:!?])/g, "$1")
    .replace(/^(?:please\s+)/i, "");
  if (prompt.length < 3) return null;
  prompt = prompt[0].toUpperCase() + prompt.slice(1);
  return { schedule: { days, time: clock(hour ?? 7, minute) }, prompt };
}
