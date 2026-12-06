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
