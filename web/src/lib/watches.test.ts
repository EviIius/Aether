import { describe, expect, it } from "vitest";
import { itemCopy } from "./inbox";
import { agenda, isDone, type Routine } from "./routines";
import { ledBy } from "./tools";
import {
  agoLabel,
  asksToWatch,
  everyLabel,
  saidAt,
  splitAddress,
  watchList,
  whereLabel,
} from "./watches";

const now = new Date(2026, 11, 22, 14, 30);
const at = (day: number, hour: number, minute = 0) =>
  new Date(2026, 11, day, hour, minute).toISOString();

const watch = (more: Partial<Routine> = {}, state = {}): Routine => ({
  id: "w",
  chat_id: "c",
  chat_title: "Larch 250",
  prompt: "Tell me when it's back",
  schedule: { days: [0], time: "00:00", tz: "UTC", every: 60 },
  enabled: true,
  web: true,
  library: false,
  retrying: false,
  created_at: at(20, 9),
  kind: "watch",
  watch: {
    what: "Tell me when it's back",
    url: "https://www.larch.example/bikes",
    once: false,
    title: "Larch 250",
    now: "Out of stock",
    looking: false,
    ...state,
  },
  ...more,
});

describe("watches", () => {
  it("says how often and how long ago in plain words", () => {
    expect([15, 60, 120, 1440].map(everyLabel)).toEqual([
      "Every 15 minutes",
      "Every hour",
      "Every 2 hours",
      "Once a day",
    ]);
    const ago = (iso: string) => agoLabel(iso, now, "en-US");
    expect(ago(at(22, 14, 30))).toBe("just now");
    expect(ago(at(22, 14, 18))).toBe("12 min ago");
    expect(ago(at(22, 13, 10))).toBe("1 hour ago");
    expect(ago(at(22, 9))).toBe("5 hours ago");
    expect(ago(at(21, 23))).toBe("yesterday");
    expect(ago(at(20, 9))).toBe("on Sunday");
    expect(ago(at(2, 9))).toBe("on Dec 2");
    expect(ago("")).toBe("");
    expect(saidAt(at(22, 14, 19), now, "en-US")).toBe("2:19 PM");
    expect(saidAt(at(21, 9, 5), now, "en-US")).toBe("Yesterday, 9:05 AM");
    expect(saidAt(at(2, 9, 5), now, "en-US")).toBe("Dec 2, 9:05 AM");
  });

  it("names where it looks", () => {
    expect(whereLabel("https://www.larch.example/a?b=1")).toBe("larch.example");
    expect(whereLabel(null)).toBe("The news");
  });

  it("lists what has something to tell first, and what's off last", () => {
    const alert = { head: "Back in stock", message_id: "m", at: at(22, 14) };
    const rows = [
      watch({ id: "off", enabled: false, created_at: at(22, 1) }),
      watch({ id: "old" }),
      watch({ id: "new", created_at: at(21, 9) }),
      watch({ id: "told", created_at: at(1, 9) }, { alert }),
      { ...watch({ id: "task", kind: "chat" }), watch: null },
    ];
    expect(watchList(rows).map((row) => row.id)).toEqual([
      "told",
      "new",
      "old",
      "off",
    ]);
    // They aren't in the agenda: they look all the time.
    expect(agenda(rows, now).flatMap((day) => day.tasks)).toHaveLength(1);
    const once = watch({ enabled: false }, { once: true, told_at: at(21, 9) });
    expect(isDone(once)).toBe(true);
    expect(isDone(watch({ enabled: false }))).toBe(false);
  });

  it("takes an address out of the words around it", () => {
    const url = "https://larch.example/bikes/larch-250";
    expect(splitAddress(`Tell me when it's back: ${url}.`)).toEqual({
      text: "Tell me when it's back",
      url,
    });
    expect(splitAddress(`${url} tell me when it's back`)).toEqual({
      text: "tell me when it's back",
      url,
    });
    expect(splitAddress("Tell me when it's back on")).toEqual({
      text: "Tell me when it's back on",
      url: "",
    });
  });

  it.each([
    "Let me know when the Larch 250 is back in stock",
    "tell me when https://larch.example/bikes changes",
    "Can you notify me when tickets for Harbor Lights go on sale?",
    "Tell me as soon as registration opens for the spring class",
    "please let me know if the price drops below $3,000",
    "Tell me when the Harbor 2 gets cheaper",
    "Alert me when the council decides on the bike lane",
    "Keep an eye on https://larch.example/bikes for me",
    "Tell me when there's news about the ferry",
    "let me know when Larkspur 4 is released",
  ])("offers to watch for it: %s", (text) => {
    expect(asksToWatch(text)).toBe(true);
  });

  it.each([
    "Tell me when the French Revolution started",
    "Tell me when Easter is this year",
    "Let me know when you're done",
    "Let me know if this email sounds okay",
    "let me know if you need the numbers for the update",
    "Tell me about changes in the tax law",
    "When does the shop open?",
    "Tell me when the last release came out",
    "Let me know when it's ready",
    "Write a watch review",
    "Remind me tomorrow at 9 to call the bank",
    "Tell me when it changes. ".repeat(30),
  ])("leaves a question alone: %s", (text) => {
    expect(asksToWatch(text)).toBe(false);
  });

  it("reads a tool named at the start of a message", () => {
    expect(ledBy("@Watch tell me when it's back")).toEqual({
      tool: "watch",
      text: "tell me when it's back",
    });
    expect(ledBy("  @deep research: cargo bikes")).toEqual({
      tool: "research",
      text: "cargo bikes",
    });
    expect(ledBy("@Word document a letter to the co-op")?.tool).toBe("word");
    expect(ledBy("@Watch")).toBeNull();
    expect(ledBy("@Watchmaker near me")).toBeNull();
    expect(ledBy("@Search's results")).toBeNull();
    expect(ledBy("Ask @Watch about it")).toBeNull();
  });

  it("waits on Home under the watch's name", () => {
    expect(
      itemCopy(
        {
          kind: "watch",
          id: "w",
          text: "Back in stock",
          chat_title: "Larch 250",
          values: 0,
          now: "Out of stock",
          created_at: at(22, 14, 18),
        },
        now,
      ),
    ).toEqual({
      kind: "Larch 250",
      title: "Back in stock",
      detail: "Told you 12 min ago · Now: Out of stock",
    });
  });
});
