import { describe, expect, it } from "vitest";
import {
  aside,
  ASKED,
  DONE,
  LOOK,
  goodbye,
  PATIENT,
  soundsFinished,
  STEP,
  Turns,
  type Heard,
} from "./turns";

/** A stretch of sound: what happened in it, each with when it did, in milliseconds. */
function play(turns: Turns, parts: [number, Partial<Heard>][], from = 0) {
  const told: string[] = [];
  let at = from;
  for (const [ms, heard] of parts)
    for (let t = 0; t < ms; t += STEP) {
      at += STEP;
      const turn = turns.feed({
        level: 0.003,
        voiced: false,
        own: 0,
        ...heard,
      });
      if (turn) told.push(`${turn.kind} ${at}`);
    }
  return told;
}
const voice = { level: 0.09, voiced: true };
const between = { level: 0.004 };

describe("someone talks", () => {
  it("begins with a voice, and ends when it's been quiet for a while", () => {
    const told = play(new Turns(), [
      [1000, {}],
      [900, voice],
      [200, between],
      [600, voice],
      [1200, between],
    ]);
    expect(told).toEqual([
      "begin 1140",
      `quiet ${2700 + LOOK}`,
      `end ${2700 + DONE}`,
    ]);
  });
  it("waits longer after a sentence that isn't finished", () => {
    const turns = new Turns();
    expect(
      play(turns, [
        [1000, {}],
        [800, voice],
        [400, between],
      ]),
    ).toEqual(["begin 1140", `quiet ${1800 + LOOK}`]);
    turns.finished(false);
    expect(
      play(
        turns,
        [
          [900, between],
          [500, voice],
        ],
        2200,
      ),
    ).toEqual(["again 3120"]);
    turns.finished(false);
    expect(play(turns, [[2000, between]], 3600)).toEqual([
      `quiet ${3600 + LOOK}`,
      `end ${3600 + PATIENT}`,
    ]);
  });
  it("is answered sooner after a question", () => {
    const turns = new Turns();
    play(turns, [
      [1000, {}],
      [800, voice],
      [300, between],
    ]);
    turns.finished("asked");
    expect(play(turns, [[600, between]], 2100)).toEqual([
      `end ${1800 + ASKED}`,
    ]);
    // What was asked is written down later than that: then at once.
    play(turns, [
      [800, voice],
      [600, between],
    ]);
    turns.finished("asked");
    expect(play(turns, [[600, between]])).toEqual([`end ${STEP}`]);
  });
  it("doesn't take a click, a door or a steady hum for a voice", () => {
    expect(
      play(new Turns(), [
        [500, {}],
        [40, { level: 0.5 }],
        [500, {}],
        [400, { level: 0.2 }],
        [500, {}],
      ]),
    ).toEqual([]);
    // A fan that starts is learnt, and a voice is still heard over it.
    const turns = new Turns();
    const fan = { level: 0.009 };
    expect(play(turns, [[8000, fan]])).toEqual([]);
    expect(
      play(
        turns,
        [
          [600, voice],
          [900, fan],
        ],
        8000,
      ),
    ).toEqual(["begin 8140", `quiet ${8600 + LOOK}`, `end ${8600 + DONE}`]);
  });
  it("hears a quiet voice in a quiet room", () => {
    expect(
      play(new Turns(), [
        [1000, { level: 0.001 }],
        [500, { level: 0.014, voiced: true }],
      ]),
    ).toEqual(["begin 1140"]);
  });
});

describe("over Aether's own voice", () => {
  const own = (level: number) => ({ own: 0.3, level, voiced: true });
  it("isn't fooled by itself", () => {
    const turns = new Turns();
    // A tenth of it comes back in, louder and softer as it speaks.
    const parts = Array.from(
      { length: 40 },
      (_, n): [number, Partial<Heard>] => [
        100,
        {
          own: 0.1 + 0.2 * (n % 3),
          level: 0.1 * (0.1 + 0.2 * (n % 3)),
          voiced: true,
        },
      ],
    );
    expect(play(turns, parts)).toEqual([]);
  });
  it("a word is let go, and someone who goes on talking is heard", () => {
    const turns = new Turns();
    play(turns, [[2000, own(0.008)]]);
    expect(
      play(
        turns,
        [
          [240, own(0.12)],
          [600, own(0.008)],
        ],
        2000,
      ),
    ).toEqual(["begin 2140", "nothing 2600"]);
    expect(play(turns, [[800, own(0.12)]], 3000)).toEqual([
      "begin 3140",
      "firm 3320",
    ]);
  });
});

describe("what the words say about it", () => {
  it("knows a sentence that isn't done", () => {
    for (const text of [
      "I was thinking about",
      "So, um",
      "Can you tell me,",
      "It's the",
      "Well…",
    ])
      expect(soundsFinished(text), text).toBe(false);
    expect(soundsFinished("What time is it?")).toBe("asked");
    expect(soundsFinished("“Is it open today?”")).toBe("asked");
    for (const text of ["Yes please.", "Tell me more", "Thanks."])
      expect(soundsFinished(text), text).toBe(true);
  });
  it("tells a nod from a stop", () => {
    for (const text of ["Yeah.", "Mm-hmm.", "Okay, right.", "Oh, I see."])
      expect(aside(text), text).toBe("go on");
    for (const text of [
      "Stop.",
      "Okay, stop.",
      "Wait a second.",
      "Hold on!",
      "Never mind.",
    ])
      expect(aside(text), text).toBe("quiet");
    for (const text of [
      "Yes, but what about Friday?",
      "Stop the timer",
      "Okay, and then?",
    ])
      expect(aside(text), text).toBeNull();
  });
  it("knows a goodbye", () => {
    for (const text of [
      "Thanks, that’s all.",
      "Okay, bye!",
      "Good night, Aether.",
      "That's all for today.",
      "Great, thank you so much for your help, talk to you later!",
      "Alright, I gotta go. Bye bye.",
    ])
      expect(goodbye(text), text).toBe(true);
    for (const text of [
      "What's the word for goodbye in French?",
      "How do you say goodbye?",
      "Is that all?",
      "That's all?",
      "That's it.",
      "Thanks.",
      "Tell me a good night story",
      "Say goodbye to Priya in an email.",
    ])
      expect(goodbye(text), text).toBe(false);
  });
});
