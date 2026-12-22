import { describe, expect, it } from "vitest";
import {
  briefName,
  degrees,
  dayLabel,
  hourLabel,
  isNight,
  parseBrief,
  placeOnHome,
  skyLine,
  type Brief,
} from "./brief";

const text = `Larkspur 3 fits on a laptop, and banks have until June.

### Small AI models

- **Larkspur 3 runs on a laptop.** It needs 6 GB of memory [1].
  The older model needed 14.
- **Finch: open weights** anyone can use them [2].

### Data rules for banks

- The deadline moved from March to June. The yearly audit is gone for small banks [3].

### Rooftop gardens

Nothing new.`;

describe("the brief's shape", () => {
  it("is a first sentence, then topics with their stories", () => {
    const brief = parseBrief(text);
    expect(brief.lead).toBe(
      "Larkspur 3 fits on a laptop, and banks have until June.",
    );
    expect(brief.sections.map((s) => [s.topic, s.items.length])).toEqual([
      ["Small AI models", 2],
      ["Data rules for banks", 1],
      ["Rooftop gardens", 0],
    ]);
    expect(brief.sections[0]!.items[0]).toEqual({
      headline: "Larkspur 3 runs on a laptop",
      text: "It needs 6 GB of memory [1].\n  The older model needed 14.",
    });
    // Without a bold headline, the first sentence is it.
    expect(brief.sections[1]!.items[0]!.headline).toBe(
      "The deadline moved from March to June",
    );
    expect(brief.sections[2]!.quiet).toBe("Nothing new.");
  });

  it("reads while it's still being written", () => {
    expect(parseBrief("Larkspur 3 fits on").lead).toBe("Larkspur 3 fits on");
    expect(parseBrief("").sections).toEqual([]);
    const half = parseBrief("Lead.\n\n### Small AI mod");
    expect(half.sections).toEqual([
      { topic: "Small AI mod", items: [], quiet: undefined },
    ]);
    // The model's own way of marking a topic, before the server has put it right.
    const loose = parseBrief(
      "Lead.\n\n**small AI models:**\n\n* **Larkspur 3 fits.** It does [1].\n\n**Rooftop",
      ["Small AI models", "Rooftop gardens"],
    );
    expect(loose.lead).toBe("Lead.");
    expect(loose.sections.map((s) => [s.topic, s.items[0]?.headline])).toEqual([
      ["Small AI models", "Larkspur 3 fits"],
    ]);
    expect(parseBrief("Lead.\n\n**Small").lead).toBe("Lead.");
    expect(
      parseBrief("Lead.\n\n### A\n\n- **Larksp").sections[0]!.items[0],
    ).toEqual({ headline: "Larksp", text: "" });
  });

  it("drops the dash a small model puts after a headline, not a minus", () => {
    const item = (line: string) =>
      parseBrief(`Lead.\n\n### A\n\n- ${line}`).sections[0]!.items[0];
    for (const dash of [" \u2014 ", " \u2013 ", ": ", ". ", " - ", ".\n"])
      expect(item(`**Kilns cool faster**${dash}By a third [1].`)).toEqual({
        headline: "Kilns cool faster",
        text: "By a third [1].",
      });
    expect(item("**Glaze sales fell** -5% this year [1].")!.text).toBe(
      "-5% this year [1].",
    );
  });
});

describe("the weather in it", () => {
  it("uses the place's unit and its own clock", () => {
    expect(degrees(-2)).toBe("28°");
    expect(degrees(-0.2, false)).toBe("0°");
    expect(hourLabel("2026-12-22T15:00", "en-US")).toBe("3 PM");
    expect(isNight("2026-12-22T21:00")).toBe(true);
    expect(isNight("2026-12-22T09:00")).toBe(false);
    expect(dayLabel("2026-12-22", "en-US")).toBe("Tuesday, December 22");
    const name = (day: number) =>
      briefName("2026-12-22", new Date(2026, 11, day, 9), "en-US");
    expect(name(22)).toBe("Today’s brief");
    expect(name(23)).toBe("Tuesday’s brief");
  });
  it("says what changes, or how it is", () => {
    const weather = {
      place: "Denver, CO",
      source: "Apple Weather",
      fahrenheit: true,
      now: -2,
      condition: "light snow",
      sky: "snow" as const,
      note: "Snow until 2 PM",
      hours: [],
    };
    expect(skyLine(weather)).toBe("Snow until 2 PM");
    expect(skyLine({ ...weather, note: "" })).toBe("Light snow");
  });
});

describe("where Home puts it", () => {
  const now = new Date(2026, 11, 22, 9);
  const brief = (
    day: string,
    status = "complete",
    seen_at: string | null = null,
  ) =>
    ({
      routine: { id: "r" },
      place: "",
      topics: [],
      latest: {
        message: { status, brief: { day, topics: [], seen_at, place: "" } },
        sources: [],
      },
    }) as unknown as Brief;
  it("shows today's until it's read, then a line", () => {
    expect(placeOnHome(brief("2026-12-22"), now)).toBe("full");
    expect(placeOnHome(brief("2026-12-22", "complete", "x"), now)).toBe("line");
    expect(placeOnHome(brief("2026-12-21"), now)).toBe("line");
    expect(placeOnHome(brief("2026-12-19"), now)).toBe("none");
    expect(placeOnHome(brief("2026-12-22", "streaming"), now)).toBe("full");
    expect(placeOnHome(brief("2026-12-22", "error"), now)).toBe("full");
    expect(placeOnHome(brief("2026-12-21", "error"), now)).toBe("none");
    expect(placeOnHome(brief("2026-12-22", "error", "x"), now)).toBe("none");
    expect(placeOnHome(undefined, now)).toBe("none");
    expect(
      placeOnHome({ ...brief("2026-12-22"), routine: null } as Brief, now),
    ).toBe("none");
  });
});
