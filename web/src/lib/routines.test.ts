import { describe, expect, it } from "vitest";
import {
  parseSchedule,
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

describe("parseSchedule", () => {
  const cases: [string, number[], string, string][] = [
    [
      "every weekday at 7, brief me on AI news",
      [0, 1, 2, 3, 4],
      "07:00",
      "Brief me on AI news",
    ],
    [
      "Every Monday at 9:30am summarize last week's tech news",
      [0],
      "09:30",
      "Summarize last week's tech news",
    ],
    [
      "Give me the weather every morning",
      [0, 1, 2, 3, 4, 5, 6],
      "07:00",
      "Give me the weather",
    ],
    [
      "daily at 6pm: what happened in the markets today?",
      [0, 1, 2, 3, 4, 5, 6],
      "18:00",
      "What happened in the markets today?",
    ],
    [
      "Check Nvidia news every mon, wed and fri at 8",
      [0, 2, 4],
      "08:00",
      "Check Nvidia news",
    ],
    [
      "every weekend at noon plan a hike near me",
      [5, 6],
      "12:00",
      "Plan a hike near me",
    ],
    [
      "On Sundays at 7 in the evening, review my week",
      [6],
      "19:00",
      "Review my week",
    ],
    [
      "every evening tell me tomorrow's calendar",
      [0, 1, 2, 3, 4, 5, 6],
      "18:00",
      "Tell me tomorrow's calendar",
    ],
  ];
  for (const [text, days, time, prompt] of cases)
    it(text, () => {
      expect(parseSchedule(text)).toEqual({ schedule: { days, time }, prompt });
    });
  it("ignores text with no repeat", () => {
    expect(parseSchedule("What happened today at 7?")).toBeNull();
    expect(parseSchedule("Who won the 2021 NBA Finals?")).toBeNull();
    expect(parseSchedule("every day")).toBeNull();
  });
});
