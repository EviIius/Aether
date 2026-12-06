import { describe, expect, it } from "vitest";
import {
  describeSchedule,
  nextRunLabel,
  routinesByChat,
  type Routine,
} from "./routines";

const at = (days: number[], time = "07:00") => ({ days, time, tz: "UTC" });

describe("routine schedules", () => {
  it("say when a routine runs the way people say it", () => {
    expect(describeSchedule(at([0, 1, 2, 3, 4, 5, 6]), "en-US")).toBe(
      "Every day · 7:00 AM",
    );
    expect(describeSchedule(at([4, 3, 2, 1, 0]), "en-US")).toBe(
      "Weekdays · 7:00 AM",
    );
    expect(describeSchedule(at([5, 6], "09:30"), "en-US")).toBe(
      "Weekends · 9:30 AM",
    );
    expect(describeSchedule(at([6], "21:15"), "en-US")).toBe(
      "Every Sunday · 9:15 PM",
    );
    expect(describeSchedule(at([0, 2], "18:00"), "en-US")).toBe(
      "Mon, Wed · 6:00 PM",
    );
  });

  it("say when the next run is", () => {
    const now = new Date(2026, 11, 5, 10, 0);
    const later = new Date(2026, 11, 5, 18, 30).toISOString();
    const tomorrow = new Date(2026, 11, 6, 7, 0).toISOString();
    const monday = new Date(2026, 11, 7, 7, 0).toISOString();
    expect(nextRunLabel(later, now, "en-US")).toBe("Next: today 6:30 PM");
    expect(nextRunLabel(tomorrow, now, "en-US")).toBe("Next: tomorrow 7:00 AM");
    expect(nextRunLabel(monday, now, "en-US")).toBe("Next: Monday 7:00 AM");
    expect(nextRunLabel(null, now)).toBe("Paused");
  });

  it("are found by chat", () => {
    const routine = { id: "r", chat_id: "c" } as Routine;
    expect(routinesByChat([routine]).get("c")).toBe(routine);
    expect(routinesByChat(undefined).size).toBe(0);
  });
});
