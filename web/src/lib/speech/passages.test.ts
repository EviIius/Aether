import { describe, expect, it } from "vitest";
import { timeLeft } from "@/components/speech/SpeechBar";
import type { BriefInfo } from "@/lib/brief";
import { spokenBrief } from "./brief";
import { grouped, sentences } from "./passages";

const cut = (text: string, spans: [number, number][]) =>
  spans.map(([from, to]) => text.slice(from, to).trim());

describe("sentences", () => {
  it("ends one at its full stop, not at an initial, a title or an abbreviation", () => {
    const text =
      "Dr. Avery met J. Blake on Dec. 22. They agreed on No. 5, e.g. the rota. Done!";
    expect(cut(text, sentences(text))).toEqual([
      "Dr. Avery met J. Blake on Dec. 22.",
      "They agreed on No. 5, e.g. the rota.",
      "Done!",
    ]);
  });
  it("keeps every character", () => {
    const text = "One. Two?  Three… and “four.” Five";
    const spans = sentences(text);
    expect(spans.map(([from, to]) => text.slice(from, to)).join("")).toBe(text);
  });
});

describe("what's read in one go", () => {
  it("joins short sentences, and lets an answer's first stand alone", () => {
    const text =
      "The change went live on Friday. It works. Drew checks the copies.";
    expect(cut(text, grouped(text))).toEqual([text]);
    expect(cut(text, grouped(text, true))).toEqual([
      "The change went live on Friday.",
      "It works. Drew checks the copies.",
    ]);
    // A first word alone would leave a gap before the rest.
    expect(cut("Yes. It works.", grouped("Yes. It works.", true))).toEqual([
      "Yes. It works.",
    ]);
  });
  it("cuts a sentence that never ends between two words", () => {
    const text = "word ".repeat(600).trim();
    const parts = cut(text, grouped(text));
    expect(parts.length).toBe(3);
    expect(parts.every((part) => part.length <= 1200)).toBe(true);
    expect(parts.join(" ")).toBe(text);
  });
});

describe("the time that's left", () => {
  it("is told in whole minutes, at the speed that's chosen", () => {
    expect(timeLeft(40)).toBe("Less than a minute left");
    expect(timeLeft(62)).toBe("1 min left");
    expect(timeLeft(300)).toBe("5 min left");
    expect(timeLeft(300, 1.5)).toBe("3 min left");
  });
});

describe("the daily brief, told", () => {
  const info = {
    day: "2026-12-23",
    topics: [{ topic: "Space" }, { topic: "Gardens" }, { topic: "Trains" }],
    weather: null,
  } as unknown as BriefInfo;
  it("names the day, then each topic with its stories in full, without sources", () => {
    const told = spokenBrief(
      info,
      "A quiet Wednesday [1].\n\n## Space\n- **A probe woke up.** It answered after 40 days [2].\n- **A launch moved.** It's now on January 9 [3][4].\n\n## Gardens\n- **Seeds are early.** The co-op has them in [the shed](https://larch.example/shed) [5].\n\n## Trains\nNothing new.\n",
    );
    expect(told.map((one) => one.text)).toEqual([
      expect.stringMatching(/December 23\.$/),
      "A quiet Wednesday.",
      "Space.",
      "A probe woke up. It answered after 40 days.",
      "A launch moved. It's now on January 9.",
      "Gardens.",
      "Seeds are early. The co-op has them in the shed.",
    ]);
    expect(told.map((one) => one.key)).toEqual([
      undefined,
      undefined,
      "Space",
      "Space",
      "Space",
      "Gardens",
      "Gardens",
    ]);
  });
});
