import { api, type Source } from "./api";
import type { components } from "./api-types";
import { excerpt, plain } from "./citations";

/** A recording as a meeting: what the Meetings page lists and the reader opens (SPEC §F24). */
export type Meeting = components["schemas"]["Meeting"];
export type MeetingDetail = components["schemas"]["MeetingDetail"];
export type MeetingLine = components["schemas"]["MeetingLine"];
export type MeetingFound = components["schemas"]["MeetingFound"];

export const meetings = {
  list: () => api<Meeting[]>("/meetings"),
  one: (id: string) => api<MeetingDetail>(`/meetings/${id}`),
  find: (words: string) =>
    api<MeetingFound[]>(`/meetings/search?q=${encodeURIComponent(words)}`),
  /** Have its notes written, by the model on the Mac, in a chat of their own. */
  write: (id: string) => api<MeetingDetail>(`/meetings/${id}/notes`, {}),
};

/** A place in a recording, in seconds. */
export type Moment = { at: number; until?: number };

const STAMP =
  /(?<!\d)(20\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?:(?:[ _T-]+|\s+at\s+)([01]?\d|2[0-3])[.:_-]?([0-5]\d)(?:[.:_-]?[0-5]\d)?(?:\s*([AaPp])[Mm])?)?(?!\d)/;

/** A file name without its ending and the date and time in it: "2026-12-16 093000 Storage
 * sync.m4a" is about "Storage sync". A recorder that only numbers its files leaves when it
 * was: "Recording, Dec 16". */
export function called(filename: string) {
  const stem = filename.replace(/\.[^./]+$/, "");
  const name = stem
    .replace(STAMP, " ")
    .replace(/[_\s]+/g, " ")
    .replace(/^[ \-–—.,]+|[ \-–—.,]+$/g, "");
  if (/\p{L}/u.test(name)) return name;
  const at = STAMP.exec(stem);
  if (!at) return stem;
  const day = new Date(Number(at[1]), Number(at[2]) - 1, Number(at[3]));
  return `Recording, ${day.toLocaleDateString(undefined, { month: "short", day: "numeric" })}`;
}

/** The meeting without its subject: "Storage sync 3" of "Storage sync 3: The Bill". */
export const meetingName = (title: string) => title.split(/:\s/, 1)[0]!;

/** 5:41, or 1:02:03 from an hour on. */
export function clock(seconds: number) {
  const whole = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(whole / 60) % 60;
  const rest = String(whole % 60).padStart(2, "0");
  const hours = Math.floor(whole / 3600);
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}`
    : `${minutes}:${rest}`;
}

/** "40 s", "12 min", "1 h 5 min". */
export function length(seconds?: number | null) {
  if (!seconds) return "";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ""}`;
}

const dayOf = (at: Date) =>
  new Date(at.getFullYear(), at.getMonth(), at.getDate()).getTime();

/** "Today", "Yesterday", "Wednesday", "Wed, Dec 9", "Dec 9, 2025". */
export function dayLabel(iso: string, now = new Date()) {
  const at = new Date(iso);
  const days = Math.round((dayOf(now) - dayOf(at)) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days > 1 && days < 7)
    return at.toLocaleDateString(undefined, { weekday: "long" });
  const thisYear = at.getFullYear() === now.getFullYear();
  return at.toLocaleDateString(undefined, {
    ...(thisYear ? { weekday: "short" } : { year: "numeric" }),
    month: "short",
    day: "numeric",
  });
}

/** The time of day, when it's known. */
export const timeLabel = (meeting: Pick<Meeting, "at" | "timed">) =>
  meeting.timed
    ? new Date(meeting.at).toLocaleTimeString(undefined, {
        hour: "numeric",
        minute: "2-digit",
      })
    : "";

/** Day by day, as they come (newest first). */
export function byDay(list: Meeting[], now = new Date()) {
  const days: { day: string; items: Meeting[] }[] = [];
  let last = NaN;
  for (const meeting of list) {
    const day = dayOf(new Date(meeting.at));
    if (day !== last) days.push({ day: dayLabel(meeting.at, now), items: [] });
    days.at(-1)!.items.push(meeting);
    last = day;
  }
  return days;
}

/** Words to look for. A question, or more than a few words, is something to ask. */
export const findable = (typed: string) =>
  typed.length > 1 && !typed.endsWith("?") && typed.split(/\s+/).length <= 8;

/** The ones called like this, by their title or their file's name. */
export function named(list: Meeting[], typed: string) {
  const wanted = typed.trim().toLowerCase().split(/\s+/);
  return list.filter(({ title, filename }) => {
    const name = `${title} ${filename}`.toLowerCase();
    return wanted.every((word) => name.includes(word));
  });
}

/** What can be asked right away, about the recordings there are. */
export function questions(list: Meeting[], now = new Date()) {
  const ready = list.filter((one) => one.status === "ready");
  if (!ready.length) return [];
  const week = ready.filter(
    (one) => (dayOf(now) - dayOf(new Date(one.at))) / 86_400_000 < 7,
  );
  return [
    "Sum up my last meeting",
    ...(ready.length > 1
      ? [
          week.length > 1
            ? "What was decided this week?"
            : "What was decided lately?",
          week.length > 1
            ? "What do I still have to do from this week?"
            : "What do I still have to do?",
        ]
      : ["What was decided?", "Who does what?"]),
  ];
}

/** The part of a recording a sentence rests on, and when it was said: null when the answer
 * speaks of it as a whole. */
export function momentOf(source: Source, sentence: string) {
  const { passage, text, shared } = excerpt(source, sentence);
  if (!passage || passage.start == null || shared < 2)
    return { passage, text, moment: null };
  const all = plain(passage.text);
  const from = Math.max(0, all.indexOf(text.replace(/…$/, "").slice(0, 60)));
  const end = passage.end ?? passage.start;
  const at = passage.start + (end - passage.start) * (from / (all.length || 1));
  return { passage, text, moment: { at, until: end } as Moment };
}

/** The lines a moment covers: from the one being said then. */
export function linesAt(lines: MeetingLine[], moment: Moment | undefined) {
  if (!moment) return null;
  let first = -1;
  lines.forEach((line, index) => {
    if (line.start != null && line.start <= moment.at + 0.5) first = index;
  });
  if (first < 0) first = lines.findIndex((line) => line.start != null);
  if (first < 0) return null;
  const until = moment.until ?? moment.at;
  let last = first;
  while (
    last + 1 < lines.length &&
    (lines[last + 1]!.start ?? Infinity) < until - 1
  )
    last += 1;
  return { first, last };
}

/** Where words come up in a text, for marking them. */
export function split(text: string, words: string): [string, boolean][] {
  const wanted = words.trim().toLowerCase();
  if (!wanted) return [[text, false]];
  const parts: [string, boolean][] = [];
  const low = text.toLowerCase();
  let from = 0;
  for (let at = low.indexOf(wanted); at >= 0; at = low.indexOf(wanted, from)) {
    if (at > from) parts.push([text.slice(from, at), false]);
    parts.push([text.slice(at, at + wanted.length), true]);
    from = at + wanted.length;
  }
  if (from < text.length) parts.push([text.slice(from), false]);
  return parts;
}
