import { describe, expect, it } from "vitest";
import {
  agenda,
  askedForLater,
  firstRun,
  parseOnce,
  parseSchedule,
  describeSchedule,
  isDone,
  momentLabel,
  nextRunLabel,
  routinesByChat,
  runCopy,
  toSchedule,
  type Routine,
  type RoutineRun,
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
    expect(nextRunLabel(later, now, "en-US")).toBe("Next: today at 6:30 PM");
    expect(nextRunLabel(tomorrow, now, "en-US")).toBe(
      "Next: tomorrow at 7:00 AM",
    );
    expect(nextRunLabel(monday, now, "en-US")).toBe("Next: Monday at 7:00 AM");
    expect(nextRunLabel(null, now)).toBe("Paused");
  });

  it("say the day of a task that runs once", () => {
    expect(describeSchedule({ ...at([]), date: "2026-12-23" }, "en-US")).toBe(
      "Once · Wed, Dec 23 · 7:00 AM",
    );
  });

  it("name a moment near today by its day, and any other by its date", () => {
    const now = new Date(2026, 11, 22, 10, 0);
    const label = (day: number, month = 11) =>
      momentLabel(new Date(2026, month, day, 7).toISOString(), now, "en-US");
    expect(label(22)).toBe("today at 7:00 AM");
    expect(label(21)).toBe("yesterday at 7:00 AM");
    expect(label(20)).toBe("Sunday at 7:00 AM");
    expect(label(15)).toBe("Dec 15 at 7:00 AM");
    expect(label(30)).toBe("Dec 30 at 7:00 AM");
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
  it("knows a daily thing from something daily", () => {
    expect(
      parseSchedule("Summarize the daily standup every Friday at 4pm"),
    ).toEqual({
      schedule: { days: [4], time: "16:00" },
      prompt: "Summarize the daily standup",
    });
    expect(parseSchedule("Daily AI news")?.prompt).toBe("AI news");
    expect(parseSchedule("Read the daily report")).toBeNull();
  });
  it("ignores text with no repeat", () => {
    expect(parseSchedule("What happened today at 7?")).toBeNull();
    expect(parseSchedule("Who won the 2021 NBA Finals?")).toBeNull();
    expect(parseSchedule("every day")).toBeNull();
    expect(parseSchedule("What happened on Monday at the meeting?")).toBeNull();
  });
});

describe("parseOnce", () => {
  // A Tuesday.
  const now = new Date(2026, 11, 22, 10, 20, 30);
  const cases: [string, string, string, string][] = [
    [
      "Remind me tomorrow at 9 to call the bank",
      "2026-12-23",
      "09:00",
      "Remind me to call the bank",
    ],
    [
      "tomorrow morning, tell me what changed overnight",
      "2026-12-23",
      "08:00",
      "Tell me what changed overnight",
    ],
    [
      "remind me to water the plants tonight",
      "2026-12-22",
      "20:00",
      "Remind me to water the plants",
    ],
    [
      "On Friday at 3:30pm check whether the forms are out",
      "2026-12-25",
      "15:30",
      "Check whether the forms are out",
    ],
    [
      "next Tuesday at 3 summarize the release notes",
      "2026-12-29",
      "15:00",
      "Summarize the release notes",
    ],
    [
      "on tuesday at 9 look at the budget page",
      "2026-12-29",
      "09:00",
      "Look at the budget page",
    ],
    [
      "at 6 today send me the scores",
      "2026-12-22",
      "18:00",
      "Send me the scores",
    ],
    [
      "in 20 minutes, remind me to take the bread out",
      "2026-12-22",
      "10:41",
      "Remind me to take the bread out",
    ],
    [
      "Remind me in half an hour to stretch",
      "2026-12-22",
      "10:51",
      "Remind me to stretch",
    ],
  ];
  for (const [text, date, time, prompt] of cases)
    it(text, () => {
      expect(parseOnce(text, now)).toEqual({
        schedule: { days: [], date, time },
        prompt,
      });
    });
  it("ignores what has passed, and numbers that aren't times", () => {
    expect(parseOnce("today at 9 send me the scores", now)).toBeNull();
    expect(parseOnce("What did we do today?", now)).toBeNull();
    expect(parseOnce("tomorrow 3 things to do", now)?.schedule.time).toBe(
      "09:00",
    );
    expect(parseOnce("tomorrow at 9", now)).toBeNull();
  });
  it("takes only a reminder as asking for later in a chat", () => {
    expect(askedForLater("What's the weather tomorrow at 9?", now)).toBeNull();
    expect(
      askedForLater("Can you remind me tomorrow at 9 to call the bank?", now)
        ?.prompt,
    ).toBe("Can you remind me to call the bank?");
    expect(
      askedForLater("every weekday at 7 send me the scores", now)?.schedule,
    ).toEqual({ days: [0, 1, 2, 3, 4], time: "07:00" });
  });
  it.each([
    "Every morning, what's new in AI?",
    "Every Sunday plan my week",
    "Daily at 8: weather in Denver",
    "Please send me the scores every Monday and Thursday",
    "Can you check Nvidia news every weekday at 8?",
    "Give me a daily summary of AI news",
    "Let me know every evening how the markets did",
    "I'd like the weather every morning at 7",
    "I want you to summarize my recordings every Friday",
    "I missed a lot this week. Send me the headlines daily.",
    "remind me every day at 9 to water the plants",
  ])("offers to repeat “%s”", (text) => {
    expect(askedForLater(text, now)).not.toBeNull();
  });
  it.each([
    "What did we say in the daily standup?",
    "Summarize the daily report from Tuesday",
    "Tell me about the nightly build",
    "Why is there a daily limit?",
    "What time does the gym open on weekdays?",
    "Check whether the pharmacy is open on weekends",
    "I run every morning. Is that good for my knees?",
    "Every Monday at 9 we have a meeting. Who should lead it?",
    "Every day I take the bus. What would a bike cost?",
    "On Mondays I'm tired. What can I do?",
    "Do I have to water basil every day?",
    "Write a workout plan for every day of the week",
    "Give me a workout plan for every weekday",
    "Summarize this: I drink coffee every morning and sleep badly.",
    "I need to take this every morning. Is it fine with coffee?",
  ])("doesn't offer to repeat “%s”", (text) => {
    expect(askedForLater(text, now)).toBeNull();
  });
});

describe("a schedule being chosen", () => {
  const now = new Date(2026, 11, 22, 10, 20);
  it("says when it would first run", () => {
    const day = (when: Parameters<typeof firstRun>[0]) =>
      firstRun(when, now)?.toString();
    expect(day({ days: [1], time: "10:20" })).toBe(
      new Date(2026, 11, 29, 10, 20).toString(),
    );
    expect(day({ days: [1, 4], time: "09:00" })).toBe(
      new Date(2026, 11, 25, 9).toString(),
    );
    expect(day({ days: [], date: "2026-12-22", time: "18:00" })).toBe(
      new Date(2026, 11, 22, 18).toString(),
    );
    expect(day({ days: [], date: "2026-12-22", time: "09:00" })).toBe(
      undefined,
    );
    expect(day({ days: [], time: "09:00" })).toBe(undefined);
  });
  it("goes to the server with the weekday of its date", () => {
    expect(
      toSchedule({ days: [], date: "2026-12-23", time: "09:00" }, "UTC"),
    ).toEqual({ days: [2], date: "2026-12-23", time: "09:00", tz: "UTC" });
    expect(toSchedule({ days: [0], time: "09:00" }, "UTC")).toEqual({
      days: [0],
      time: "09:00",
      tz: "UTC",
    });
  });
});

describe("the Scheduled page's order", () => {
  const now = new Date(2026, 11, 22, 10, 0);
  const task = (id: string, next: Date | null, more: Partial<Routine> = {}) =>
    ({
      id,
      enabled: !!next,
      schedule: at([0]),
      next_run_at: next?.toISOString() ?? null,
      last_run_at: null,
      ...more,
    }) as Routine;

  it("is the day each task runs next, then what's off, then what's done", () => {
    const day = (d: number, hour = 7) => new Date(2026, 11, d, hour);
    const groups = agenda(
      [
        task("later", day(30)),
        task("off", null),
        task("friday", day(25)),
        task("evening", day(22, 18)),
        task("noon", day(22, 12)),
        task("tomorrow", day(23)),
        task("done", null, {
          schedule: { ...at([]), date: "2026-12-21" },
          last_run_at: day(21).toISOString(),
        }),
        task("long done", null, {
          schedule: { ...at([]), date: "2026-10-01" },
          last_run_at: new Date(2026, 9, 1, 7).toISOString(),
        }),
      ],
      now,
      "en-US",
    );
    expect(groups.map((g) => [g.label, g.tasks.map((t) => t.id)])).toEqual([
      ["Today", ["noon", "evening"]],
      ["Tomorrow", ["tomorrow"]],
      ["Friday", ["friday"]],
      ["Later", ["later"]],
      ["Off", ["off"]],
      ["Done", ["done"]],
    ]);
  });

  it("only calls a one-time task done after its run", () => {
    const once = { ...at([]), date: "2026-12-23" };
    expect(isDone(task("a", null, { schedule: once }))).toBe(false);
    expect(
      isDone(task("a", null, { schedule: once, last_run_at: "2026-12-23" })),
    ).toBe(true);
    expect(isDone(task("a", null, { last_run_at: "2026-12-23" }))).toBe(false);
  });

  it("says how a run went", () => {
    const run = (more: Partial<RoutineRun>) =>
      runCopy({
        id: "r",
        started_at: "2026-12-22T14:00:00Z",
        status: "complete",
        ...more,
      } as RoutineRun);
    expect(run({ finished_at: "2026-12-22T14:00:42Z" })).toBe(
      "Finished in 42s",
    );
    expect(run({ finished_at: "2026-12-22T14:02:05Z" })).toBe(
      "Finished in 2m 5s",
    );
    expect(run({})).toBe("Finished");
    expect(run({ status: "running" })).toBe("Running now");
    expect(run({ status: "skipped", detail: "The Mac was asleep." })).toBe(
      "Skipped: The Mac was asleep",
    );
    expect(run({ status: "error" })).toBe("Didn't finish");
  });
});
