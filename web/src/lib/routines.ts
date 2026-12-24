import { createContext } from "react";
import type { components } from "@/lib/api-types";

/* Scheduled tasks. The code and the API call them routines; the app says "scheduled". */
export type Routine = components["schemas"]["Routine"];
export type RoutineRun = components["schemas"]["RoutineRun"];
export type RoutineSchedule = components["schemas"]["RoutineSchedule"];
export type BackgroundTask = components["schemas"]["BackgroundTask"];
/** Days and a time on this device's clock, or one date and a time. */
export type When = Pick<RoutineSchedule, "days" | "time" | "date">;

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

/** "Weekdays", "Every Sunday", "Mon, Wed", "Once". */
export function describeDays(schedule: Pick<When, "days" | "date">) {
  if (schedule.date) return "Once";
  const days = [...schedule.days].sort((a, b) => a - b);
  const key = days.join();
  return days.length === 7
    ? "Every day"
    : key === WEEKDAYS.join()
      ? "Weekdays"
      : key === "5,6"
        ? "Weekends"
        : days.length === 1
          ? `Every ${LONG_DAY_NAMES[days[0]!]}`
          : days.map((day) => DAY_NAMES[day]).join(", ");
}

/** "Weekdays · 7:00 AM", "Mon, Wed · 6:15 PM", "Once · Wed, Dec 23 · 7:00 AM". */
export function describeSchedule(schedule: When, locale?: string) {
  const day = schedule.date
    ? new Date(schedule.date + "T12:00").toLocaleDateString(locale, {
        weekday: "short",
        month: "short",
        day: "numeric",
      })
    : null;
  return [describeDays(schedule), day, clockTime(schedule.time, locale)]
    .filter(Boolean)
    .join(" · ");
}

const midnight = (d: Date) =>
  new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** Whole days from today to a moment, on this device's calendar. */
export function daysAway(date: Date, now = new Date()) {
  return Math.round((midnight(date) - midnight(now)) / 86400000);
}

export function timeOf(iso: string, locale?: string) {
  return new Date(iso).toLocaleTimeString(locale, {
    hour: "numeric",
    minute: "2-digit",
  });
}

/** "today", "tomorrow", "yesterday", "Sunday", "Dec 30". */
export function dayName(iso: string, now = new Date(), locale?: string) {
  const date = new Date(iso);
  const days = daysAway(date, now);
  return days === 0
    ? "today"
    : days === 1
      ? "tomorrow"
      : days === -1
        ? "yesterday"
        : Math.abs(days) < 7
          ? date.toLocaleDateString(locale, { weekday: "long" })
          : date.toLocaleDateString(locale, { month: "short", day: "numeric" });
}

/** "today at 7:00 AM", "tomorrow at …", "Sunday at …", "Dec 30 at …". */
export function momentLabel(iso: string, now = new Date(), locale?: string) {
  return `${dayName(iso, now, locale)} at ${timeOf(iso, locale)}`;
}

/** "Next: tomorrow at 7:00 AM" for a task's next run. */
export function nextRunLabel(
  iso: string | null | undefined,
  now = new Date(),
  locale?: string,
) {
  if (!iso) return "Paused";
  if (Number.isNaN(new Date(iso).getTime())) return "";
  return `Next: ${momentLabel(iso, now, locale)}`;
}

/** "2026-12-23", on this device's calendar. */
export function dateKey(date: Date) {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

/** When it would first run from now, on this device's clock; null when that has passed. */
export function firstRun(when: When, now = new Date()): Date | null {
  const [hour = NaN, minute = NaN] = when.time.split(":").map(Number);
  if (!Number.isFinite(hour + minute)) return null;
  if (when.date) {
    const at = new Date(`${when.date}T${when.time}`);
    return at > now ? at : null;
  }
  for (let offset = 0; offset < 8; offset++) {
    const at = new Date(
      now.getFullYear(),
      now.getMonth(),
      now.getDate() + offset,
      hour,
      minute,
    );
    if (at > now && when.days.includes((at.getDay() + 6) % 7)) return at;
  }
  return null;
}

/** What the server takes: a one-time task's day of the week comes along with its date. */
export function toSchedule(when: When, tz = localZone()): RoutineSchedule {
  return when.date
    ? {
        date: when.date,
        days: [(new Date(when.date + "T12:00").getDay() + 6) % 7],
        time: when.time,
        tz,
      }
    : { days: when.days, time: when.time, tz };
}

/** A one-time task that has had its run, or a watch that has told what it was to tell once. */
export const isDone = (routine: Routine) =>
  !routine.enabled &&
  (routine.watch
    ? !!routine.watch.once && !!routine.watch.told_at
    : !!routine.schedule.date && !!routine.last_run_at);

export type Agenda = { label: string; tasks: Routine[] }[];

/** The tasks as an agenda: under the day each runs next, then the ones that are off, then
 * one-time tasks that are done (for a month). Watches have a list of their own. */
export function agenda(
  routines: Routine[],
  now = new Date(),
  locale?: string,
): Agenda {
  const days = new Map<string, Routine[]>();
  const off: Routine[] = [];
  const done: Routine[] = [];
  const add = (label: string, task: Routine) =>
    days.set(label, [...(days.get(label) ?? []), task]);
  const tasks = routines.filter((task) => task.kind !== "watch");
  for (const task of tasks.sort((a, b) =>
    (a.next_run_at ?? "~").localeCompare(b.next_run_at ?? "~"),
  )) {
    if (isDone(task)) {
      if (now.getTime() - Date.parse(task.last_run_at!) < 30 * 86400000)
        done.push(task);
      continue;
    }
    if (!task.enabled || !task.next_run_at) {
      off.push(task);
      continue;
    }
    const date = new Date(task.next_run_at);
    const away = daysAway(date, now);
    add(
      away <= 0
        ? "Today"
        : away === 1
          ? "Tomorrow"
          : away < 7
            ? date.toLocaleDateString(locale, { weekday: "long" })
            : "Later",
      task,
    );
  }
  done.sort((a, b) => (b.last_run_at ?? "").localeCompare(a.last_run_at ?? ""));
  return [
    ...[...days].map(([label, tasks]) => ({ label, tasks })),
    ...(off.length ? [{ label: "Off", tasks: off }] : []),
    ...(done.length ? [{ label: "Done", tasks: done }] : []),
  ];
}

/** How a run went, in a few words. */
export function runCopy(run: RoutineRun) {
  if (run.status === "running") return "Running now";
  if (run.status === "stopped") return "Stopped";
  if (run.status === "skipped")
    return `Skipped${run.detail ? `: ${run.detail.replace(/\.$/, "")}` : ""}`;
  if (run.status === "error")
    return `Didn't finish${run.detail ? `: ${run.detail.replace(/\.$/, "")}` : ""}`;
  const ms = run.finished_at
    ? Date.parse(run.finished_at) - Date.parse(run.started_at)
    : NaN;
  if (!Number.isFinite(ms)) return "Finished";
  const seconds = Math.max(1, Math.round(ms / 1000));
  return `Finished in ${
    seconds < 60
      ? `${seconds}s`
      : `${Math.floor(seconds / 60)}m ${seconds % 60}s`
  }`;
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
  "gi",
);

/** "The daily standup" is something there is. "Send me the scores daily", "a daily summary"
 * and "daily AI news" say how often. */
function isName(text: string, recur: RegExpExecArray) {
  if (!/^(?:daily|nightly)$/i.test(recur[0])) return false;
  const before = text.slice(0, recur.index);
  const after = text.slice(recur.index + recur[0].length);
  return !(
    /^\s*(?:$|[^\s\w]|(?:at|in|on|by|about|with|from|for|until|till|starting|before|after|around|what|how|if|when|and|please|\d+)\b)/i.test(
      after,
    ) || /(?:^\W*|\b(?:an?|me|us|send|get|give|show|find)\s+)$/i.test(before)
  );
}

function clock(hour: number, minute: number) {
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

/** The text without the words that said when; null when nothing is left to ask. */
function without(text: string, cuts: [number, number][]) {
  let prompt = text;
  for (const [start, end] of [...cuts].sort((a, b) => b[0] - a[0]))
    prompt = prompt.slice(0, start) + " " + prompt.slice(end);
  prompt = prompt
    .replace(/\s+/g, " ")
    .replace(/^[\s,.:;–—-]+|[\s,;–—-]+$/g, "")
    .replace(/\s+([,.;:!?])/g, "$1")
    .replace(/^(?:please\s+)/i, "");
  return prompt.length < 3 ? null : prompt[0]!.toUpperCase() + prompt.slice(1);
}

type Typed = { schedule: When; prompt: string };
/** Where in the text the repeat stood, and whether a time came with it. */
type Repeat = Typed & { from: number; to: number; timed: boolean };

/** "every weekday at 7, brief me on AI news" → weekdays at 07:00, "Brief me on AI news".
 * Deterministic, no model: it only recognises a repeat ("every…", "daily", "on Mondays")
 * with an optional time, and leaves everything else as the task's prompt. */
export function parseSchedule(text: string): Typed | null {
  const found = parseRepeat(text);
  return found && { schedule: found.schedule, prompt: found.prompt };
}

function parseRepeat(text: string): Repeat | null {
  const recur = [...text.matchAll(RECUR)].find((one) => !isName(text, one));
  if (!recur) return null;
  const word = (recur[1] ?? recur[3] ?? recur[4] ?? "").toLowerCase();
  // "on Mondays" repeats; "What happened on Monday?" doesn't.
  if (recur[4] && !/(?:days|ends)\b/i.test(recur[4])) return null;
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
  const prompt = without(text, [
    [span[0]!, span[1]!],
    ...(span.length > 2 ? ([[span[2]!, span[3]!]] as [number, number][]) : []),
  ]);
  if (!prompt) return null;
  return {
    schedule: { days, time: clock(hour ?? 7, minute) },
    prompt,
    from: recur.index,
    to: recur.index + recur[0].length,
    timed: !!timed,
  };
}

const ONCE = new RegExp(
  String.raw`\b(?:(today|tonight|tomorrow)|(on|this|next)\s+(${DAY.replace(/s\?$/, "")}))(?:\s+${PART})?\b`,
  "i",
);
const SOON = /\bin\s+(an?|half\s+an|\d{1,3})\s*(minutes?|mins?|hours?|hrs?)\b/i;
const PARTS: Record<string, number> = {
  morning: 8,
  afternoon: 14,
  evening: 18,
  night: 21,
};
/** A time that can't be taken for a number of something else: "at 9", "9:30", "9 am". */
const CLOCK = String.raw`(?:at\s+(?:(noon|midday|midnight)|(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?)|(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)|(\d{1,2}):(\d{2}))`;

/** Hours and minutes from a CLOCK match. "At 3" is in the afternoon, "at 9" in the morning,
 * unless the part of the day says otherwise. */
function clockOf(m: RegExpExecArray, part?: string): [number, number] | null {
  if (m[1]) return [m[1].toLowerCase() === "midnight" ? 0 : 12, 0];
  let hour = Number(m[2] ?? m[5] ?? m[8]);
  const minute = Number(m[3] ?? m[6] ?? m[9] ?? 0);
  const half = (m[4] ?? m[7] ?? "").toLowerCase()[0];
  if (half === "p" && hour < 12) hour += 12;
  else if (half === "a" && hour === 12) hour = 0;
  else if (
    !half &&
    hour < 12 &&
    (["afternoon", "evening", "night"].includes(part ?? "") ||
      (!part && hour > 0 && hour < 7))
  )
    hour += 12;
  return hour > 23 || minute > 59 ? null : [hour, minute];
}

/** "remind me tomorrow at 9 to call the bank" → once, tomorrow at 09:00, "Remind me to call
 * the bank". Also "on Friday at 3 pm", "tonight", "in two hours" as "in 2 hours". */
export function parseOnce(text: string, now = new Date()): Typed | null {
  const once = (at: Date, cuts: [number, number][]) => {
    const prompt = without(text, cuts);
    return prompt && at > now
      ? {
          schedule: {
            days: [],
            date: dateKey(at),
            time: clock(at.getHours(), at.getMinutes()),
          },
          prompt,
        }
      : null;
  };
  const soon = SOON.exec(text);
  if (soon) {
    const count = /^\d/.test(soon[1]!)
      ? Number(soon[1])
      : /^half/i.test(soon[1]!)
        ? 0.5
        : 1;
    const minutes = count * (/^h/i.test(soon[2]!) ? 60 : 1);
    // To the full minute, and never less than the time that was asked for.
    const at = new Date(
      Math.ceil((now.getTime() + minutes * 60000) / 60000) * 60000,
    );
    return minutes
      ? once(at, [[soon.index, soon.index + soon[0].length]])
      : null;
  }
  const day = ONCE.exec(text);
  if (!day) return null;
  const word = day[1]?.toLowerCase();
  const part = word === "tonight" ? "night" : day[4]?.toLowerCase();
  const end = day.index + day[0].length;
  const cuts: [number, number][] = [[day.index, end]];
  const after = new RegExp(`^[\\s,]*${CLOCK}(?!\\w)`, "i").exec(
    text.slice(end),
  );
  const before = new RegExp(`${CLOCK}[\\s,]*$`, "i").exec(
    text.slice(0, day.index),
  );
  const said = after ?? before;
  if (said)
    cuts.push(
      after
        ? [end, end + after[0].length]
        : [before!.index, before!.index + before![0].length],
    );
  const time = said
    ? clockOf(said, part)
    : word === "today" && !part
      ? null
      : ([word === "tonight" ? 20 : PARTS[part ?? ""] || 9, 0] as const);
  if (!time) return null;
  const at = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (word === "tomorrow") at.setDate(at.getDate() + 1);
  if (day[3]) {
    const wanted = DAY_WORDS[day[3].toLowerCase()] ?? 0;
    const away = (wanted - ((at.getDay() + 6) % 7) + 7) % 7;
    // "Next Tuesday", said on a Tuesday, isn't today.
    at.setDate(at.getDate() + (away || (/next/i.test(day[2] ?? "") ? 7 : 0)));
  }
  at.setHours(...(time as [number, number]));
  if (day[3] && at <= now) at.setDate(at.getDate() + 7);
  return once(at, cuts);
}

/** What was typed about when, if anything: a repeat, or one moment. */
export const parseWhen = (text: string, now = new Date()) =>
  parseSchedule(text) ?? parseOnce(text, now);

const POLITE = String.raw`^\W*(?:(?:please|hey|hi|ok(?:ay)?|and|also|aether|(?:can|could|would|will) you|i(?:'d| would) like you to|i (?:want|need) you to)[\s,]+)*`;
/** What someone says who wants something. */
const WANTS = String.raw`(?:(?:give|tell|send|show|get|bring|find|remind|brief|update|notify|message|ping|text|ask|quiz|teach|read) (?:me|us)|let (?:me|us) know|i(?:'d like| would like| want| need)(?!\s+to\s+(?!get|see|hear|know))|check|look|search|scan|review|summari[sz]e|recap|list|track|report|translate|suggest|recommend|pick|send|find|read|update)\b`;
const POLITELY = new RegExp(POLITE + "$", "i");
const ASKS = new RegExp(POLITE + WANTS, "i");
/** How the rest begins when the repeat came first: "every Sunday plan my week", or "every
 * morning what's new in AI?". */
const DOES = new RegExp(
  String.raw`^(?:${WANTS}|(?:write|make|create|plan|draft|prepare|compare|explain|open|watch|keep|do|turn|what|who|which|how|where|when|is|are|any)\b)`,
  "i",
);
/** "Every Monday at 9 we have a meeting." */
const TELLS =
  /^(?:i|we|he|she|they|it|you|my|our|his|her|their|the|an?|this|that|there|some(?:one|body)|every(?:one|body)|people)\b/i;

/** A repeat that's asked for, not only mentioned: "every weekday at 7, brief me on AI news",
 * but not "What did we say in the daily standup?" or "I run every morning. Is that good?".
 * It's only offered, so a miss costs a tap on Scheduled. */
function askedToRepeat(text: string): Typed | null {
  const found = parseRepeat(text);
  if (!found) return null;
  const { schedule, prompt, from, to, timed } = found;
  const before = text.slice(0, from);
  const first = POLITELY.test(before);
  // Its own sentence, up to the repeat.
  const lead = before.slice(before.search(/[^.!?\n]*$/));
  const wanted = first
    ? DOES.test(prompt) || (timed && !TELLS.test(prompt))
    : text.length <= 400 &&
      ASKS.test(lead) &&
      // "Summarize this: I run every day", "a plan for every weekday", "every day of the week".
      !/:|\b(?:for|of|from|in|than|about|like)\s+$/i.test(lead) &&
      !/^\s+of\b/i.test(text.slice(to)) &&
      // "Check whether they're open on Mondays."
      !(
        /^on\b/i.test(text.slice(from)) &&
        /\b(?:if|whether|what|when|which|who|how|that|why)\b/i.test(lead)
      );
  return wanted ? { schedule, prompt } : null;
}

/** A message that asks for something later: a repeat, or "remind me tomorrow at 9 to…".
 * Only a reminder counts as a one-time ask: "What's the weather tomorrow at 9?" is a
 * question for now. */
export const askedForLater = (text: string, now = new Date()) =>
  askedToRepeat(text) ??
  (/^\W*(?:(?:please|can you|could you|hey|and)\s+)*remind me\b/i.test(text)
    ? parseOnce(text, now)
    : null);
