import { describe, expect, it } from "vitest";
import { thinkingGlow, thinkingMode, thinkingModes } from "./thinking-modes";

const qwen4 = {
  options: ["off", "low", "medium", "high", "xhigh", "max"],
  default: "high",
};
const oss = { options: ["low", "medium", "high"], default: "medium" };
const toggle = { options: ["off", "on"], default: "on" };
const unnamed = { options: ["off", "on"], default: null };
const row = (reasoning: Parameters<typeof thinkingModes>[0]) =>
  thinkingModes(reasoning).map((mode) => [mode.label, mode.level]);

describe("thinking modes", () => {
  it("come from the levels a model offers, around its own default", () => {
    expect(row(qwen4)).toEqual([
      ["Quick", "off"],
      ["Balanced", null],
      ["Deep", "xhigh"],
      ["Ultra", "max"],
    ]);
    expect(row(oss)).toEqual([
      ["Quick", "low"],
      ["Balanced", null],
      ["Deep", "high"],
    ]);
    expect(row(toggle)).toEqual([
      ["Quick", "off"],
      ["Balanced", null],
    ]);
    expect(row(unnamed)).toEqual([
      ["Quick", "off"],
      ["Balanced", null],
      ["Deep", "on"],
    ]);
  });
  it("are left out when the model doesn't think, or has nothing to choose", () => {
    expect(thinkingModes(null)).toEqual([]);
    expect(thinkingModes({ options: ["on"], default: "on" })).toEqual([]);
  });
  it("follow the level chosen in Tools, and claim nothing for one in between", () => {
    expect(thinkingMode(qwen4, undefined)?.id).toBe("balanced");
    expect(thinkingMode(qwen4, "default")?.id).toBe("balanced");
    expect(thinkingMode(qwen4, "high")?.id).toBe("balanced");
    expect(thinkingMode(qwen4, "max")?.id).toBe("ultra");
    expect(thinkingMode(qwen4, "low")).toBeUndefined();
  });
  it("light the composer only above the model's everyday level", () => {
    expect(thinkingGlow(qwen4, undefined)).toBeUndefined();
    expect(thinkingGlow(qwen4, "high")).toBeUndefined();
    expect(thinkingGlow(qwen4, "xhigh")).toBe("deep");
    expect(thinkingGlow(qwen4, "max")).toBe("ultra");
    expect(thinkingGlow(oss, "high")).toBe("deep");
    expect(thinkingGlow(toggle, "on")).toBeUndefined();
    expect(thinkingGlow(null, "max")).toBeUndefined();
  });
});
