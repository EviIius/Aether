import { describe, expect, it } from "vitest";
import {
  magnet,
  offersThinking,
  thinkingGlow,
  thinkingIndex,
  thinkingStops,
  thinkingTag,
} from "./thinking";

const qwen4 = {
  options: ["off", "low", "medium", "high", "xhigh", "max"],
  default: "high",
};
const oss = { options: ["low", "medium", "high"], default: "medium" };
const toggle = { options: ["off", "on"], default: "on" };
const unnamed = { options: ["off", "low", "medium", "high"], default: null };

describe("a chat's level on another model", () => {
  it("only goes along when that model offers it", () => {
    expect(offersThinking(qwen4, "xhigh")).toBe(true);
    expect(offersThinking(oss, "xhigh")).toBe(false);
    expect(offersThinking(null, "high")).toBe(false);
    // Nothing chosen, or no thinking on a model that never thinks, is always fine.
    expect(offersThinking(null, "off")).toBe(true);
    expect(offersThinking(oss, undefined)).toBe(true);
    expect(offersThinking(oss, null)).toBe(true);
  });
});

describe("thinking stops", () => {
  it("are the model's own levels, its everyday one sending nothing", () => {
    expect(thinkingStops(qwen4).map((stop) => [stop.name, stop.level])).toEqual(
      [
        ["Off", "off"],
        ["Low", "low"],
        ["Medium", "medium"],
        ["High", null],
        ["Extra high", "xhigh"],
        ["Max", "max"],
      ],
    );
    expect(thinkingStops(null)).toEqual([]);
    expect(thinkingStops(qwen4).every((stop) => stop.hint)).toBe(true);
  });

  it("find a value's place", () => {
    const stops = thinkingStops(qwen4);
    expect(thinkingIndex(stops, undefined)).toBe(3);
    expect(thinkingIndex(stops, "default")).toBe(3);
    expect(thinkingIndex(stops, "high")).toBe(3);
    expect(thinkingIndex(stops, "max")).toBe(5);
    // The model decides and doesn't say how much.
    expect(thinkingIndex(thinkingStops(unnamed), undefined)).toBe(-1);
  });
});

describe("the light round the composer", () => {
  it("starts above the model's own level", () => {
    expect(thinkingGlow(qwen4, "high")).toBeUndefined();
    expect(thinkingGlow(qwen4, "xhigh")).toBe("deep");
    expect(thinkingGlow(qwen4, "max")).toBe("ultra");
    expect(thinkingGlow(qwen4, "off")).toBeUndefined();
    expect(thinkingGlow(qwen4, undefined)).toBeUndefined();
    expect(thinkingGlow(oss, "high")).toBe("deep");
    expect(thinkingGlow(unnamed, "high")).toBe("deep");
    expect(thinkingGlow(unnamed, "low")).toBeUndefined();
    expect(thinkingGlow(null, "high")).toBeUndefined();
  });
});

describe("the level beside the model's name", () => {
  it("names what the message will go out with", () => {
    expect(thinkingTag(qwen4)).toBe("High");
    expect(thinkingTag(qwen4, "xhigh")).toBe("Extra high");
    expect(thinkingTag(qwen4, "off")).toBe("No thinking");
    expect(thinkingTag(toggle)).toBeUndefined();
    expect(thinkingTag(toggle, "off")).toBe("No thinking");
    expect(thinkingTag(unnamed)).toBeUndefined();
    expect(thinkingTag(null)).toBeUndefined();
  });
});

describe("the magnet", () => {
  it("clings to stops and lets go halfway", () => {
    // Six stops: the first is at 0, the second at 0.2.
    expect(magnet(0, 5)).toBe(0);
    expect(magnet(0.2, 5)).toBeCloseTo(0.2);
    expect(magnet(1, 5)).toBe(1);
    // A little way off a stop, the knob has barely moved.
    expect(magnet(0.23, 5) - 0.2).toBeLessThan(0.01);
    expect(magnet(0.23, 5)).toBeGreaterThan(0.2);
    // Halfway, it's where the finger is, from either side.
    expect(magnet(0.2999, 5)).toBeCloseTo(0.3, 2);
    expect(magnet(0.3001, 5)).toBeCloseTo(0.3, 2);
    // Past the ends it stays on the track.
    expect(magnet(-0.4, 5)).toBe(0);
    expect(magnet(1.7, 5)).toBe(1);
  });
});
