import { describe, expect, it } from "vitest";
import type { Source } from "./api";
import {
  byDay,
  called,
  clock,
  dayLabel,
  findable,
  length,
  linesAt,
  meetingName,
  momentOf,
  named,
  questions,
  split,
  type Meeting,
  type MeetingLine,
} from "./meetings";

const now = new Date(2026, 11, 22, 21, 0);
const meeting = (
  id: string,
  at: Date,
  more: Partial<Meeting> = {},
): Meeting => ({
  id,
  title: id,
  filename: `${id}.m4a`,
  at: at.toISOString(),
  timed: true,
  added: false,
  writing: false,
  status: "ready",
  ...more,
});

describe("times", () => {
  it("reads like a player's clock and like a person's words", () => {
    expect([0, 341, 3723].map(clock)).toEqual(["0:00", "5:41", "1:02:03"]);
    expect([null, 40, 720, 3900, 7200].map(length)).toEqual([
      "",
      "40 s",
      "12 min",
      "1 h 5 min",
      "2 h",
    ]);
  });
  it("names days the way people do", () => {
    const label = (y: number, m: number, d: number) =>
      dayLabel(new Date(y, m, d, 9).toISOString(), now);
    expect(label(2026, 11, 22)).toBe("Today");
    expect(label(2026, 11, 21)).toBe("Yesterday");
    expect(label(2026, 11, 16)).toBe("Wednesday");
    expect(label(2026, 11, 9)).toMatch(/Wed.*Dec 9/);
    expect(label(2025, 11, 9)).toMatch(/Dec 9.*2025/);
  });
});

describe("the list", () => {
  const list = [
    meeting("a", new Date(2026, 11, 22, 15)),
    meeting("b", new Date(2026, 11, 22, 9)),
    meeting("c", new Date(2026, 11, 2, 9)),
  ];
  it("goes day by day", () => {
    expect(
      byDay(list, now).map(({ day, items }) => [
        day,
        items.map((one) => one.id).join(""),
      ]),
    ).toEqual([
      ["Today", "ab"],
      [expect.stringMatching(/Dec 2/), "c"],
    ]);
  });
  it("suggests what there are recordings for", () => {
    expect(questions([], now)).toEqual([]);
    expect(questions([{ ...list[0]!, status: "transcribing" }], now)).toEqual(
      [],
    );
    expect(questions([list[0]!], now)[1]).toBe("What was decided?");
    expect(questions(list, now)[1]).toBe("What was decided this week?");
    expect(questions(list.slice(1), now)[1]).toBe("What was decided lately?");
  });
});

const source = {
  n: 1,
  url: "/meetings/a",
  title: "Storage sync",
  site_name: "Storage sync",
  domain: "",
  fetched_at: "",
  kind: "recording",
  cited: true,
  passages: [
    {
      source_url: "a",
      ord: 0,
      heading: "",
      start: 0,
      end: 100,
      text: "Good morning everybody. The bill for November came to 18,400 dollars. In June it was 11,200.",
    },
    {
      source_url: "a",
      ord: 1,
      heading: "",
      start: 341,
      end: 401,
      text: "Then the test area, that's where the old folders are. Mara wrote to eleven managers and seven answered.",
    },
  ],
} as unknown as Source;

describe("one field to ask and to find", () => {
  it("looks for a few words, and leaves questions to be asked", () => {
    expect(["a", "audit", "cold storage", "thirty days"].map(findable)).toEqual(
      [false, true, true, true],
    );
    expect(findable("Who buys the seeds?")).toBe(false);
    expect(findable("tell me what we said about the fence and the gate")).toBe(
      false,
    );
  });
  it("finds a meeting by its title or its file's name", () => {
    const list = [
      meeting("Storage sync 3: The Bill", now),
      meeting("Garden", now, { filename: "2026-12-20 Plot walk.m4a" }),
    ];
    const ids = (typed: string) => named(list, typed).map((one) => one.id);
    expect(ids("bill storage")).toEqual(["Storage sync 3: The Bill"]);
    expect(ids("plot")).toEqual(["Garden"]);
    expect(ids("fence")).toEqual([]);
  });
  it("calls it by the meeting alone where there's little room", () => {
    expect(meetingName("Storage sync 3: The Bill")).toBe("Storage sync 3");
    expect(meetingName("Call at 9:30")).toBe("Call at 9:30");
  });
});

describe("the moment a sentence rests on", () => {
  it("is where its words were said", () => {
    const { moment, text } = momentOf(
      source,
      "Mara wrote to eleven managers, seven of whom answered",
    );
    expect(text).toContain("eleven managers");
    expect(Math.round(moment!.at)).toBeGreaterThanOrEqual(341);
    expect(moment!.until).toBe(401);
  });
  it("isn't made up for a sentence about the whole", () => {
    expect(momentOf(source, "It was a short meeting").moment).toBeNull();
  });
});

describe("the transcript", () => {
  const lines: MeetingLine[] = [0, 20, 45, 90, 600].map((start, n) => ({
    n,
    text: `Line ${n}`,
    speaker: "",
    start,
    end: start + 15,
  }));
  it("marks the lines of a moment", () => {
    expect(linesAt(lines, { at: 47 })).toEqual({ first: 2, last: 2 });
    expect(linesAt(lines, { at: 21, until: 95 })).toEqual({
      first: 1,
      last: 3,
    });
    expect(linesAt(lines, undefined)).toBeNull();
    expect(
      linesAt([{ n: 0, text: "No times", speaker: "" }], { at: 4 }),
    ).toBeNull();
  });
  it("marks the words looked for", () => {
    expect(split("The fence, the Fence", "fence")).toEqual([
      ["The ", false],
      ["fence", true],
      [", the ", false],
      ["Fence", true],
    ]);
    expect(split("Nothing", " ")).toEqual([["Nothing", false]]);
  });
});

describe("a recording's name", () => {
  it("is what its file is called, without the date and time", () => {
    expect(called("2026-12-16 093000 Storage sync.m4a")).toBe("Storage sync");
    expect(called("Storage sync_2026-12-16_09-30.m4a")).toBe("Storage sync");
    expect(called("Team sync.m4a")).toBe("Team sync");
  });
  it("is when it was, where a recorder only numbers its files", () => {
    for (const name of [
      "2026-12-16_093000_000.wav",
      "20261216-093000.m4a",
      "2026-12-16 093000 (2).wav",
    ])
      expect(called(name)).toBe("Recording, Dec 16");
    expect(called("0042.wav")).toBe("0042");
  });
});
