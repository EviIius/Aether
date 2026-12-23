import { describe, expect, it } from "vitest";
import fixtures from "./flows.fixtures.json";
import { defaultCaption, LIMITS, parseFlow, periods, sentence } from "./flows";

/** The same cases the server runs (server/tests/test_flows.py), so a flow reads the same in
 * the chat as in a Word file. */
describe("drafted flows", () => {
  for (const fixture of fixtures)
    it(`reads like the server: ${fixture.name}`, () => {
      expect(parseFlow(fixture.source)).toEqual(fixture.expect);
    });

  it("names a figure without a caption from its content", () => {
    const named = (source: string) => defaultCaption(parseFlow(source)!);
    expect(named("- Plan: a\n- Do: b")).toBe("Plan → Do");
    expect(named("Before:\n- a\nAfter:\n- b")).toBe("Before and After");
    expect(named("- 2025 | a\n- 2027 | b")).toBe("2025 to 2027");
    expect(named("top: Committee\nA:\n- x")).toBe("Committee");
    expect(named("center: The sheet\n- x")).toBe("The sheet");
    expect(named("caption: Figure 3. Given\n- x")).toBe("Given");
    expect(named("- just text")).toBe("just text");
  });

  it("starts a box's words with a capital, but leaves names alone", () => {
    expect(sentence("keys if ready, build first if not")).toBe(
      "Keys if ready, build first if not",
    );
    expect(sentence("iPhone photos go up")).toBe("iPhone photos go up");
    expect(sentence("2.1 unopened")).toBe("2.1 unopened");
    expect(sentence("")).toBe("");
  });

  it("keeps a flow drawable", () => {
    const many = Array.from(
      { length: 30 },
      (_, n) => `- Step ${n}: happens`,
    ).join("\n");
    expect(parseFlow(many)!.sections[0]!.items).toHaveLength(LIMITS.items);
    const long = parseFlow("- " + "word ".repeat(200))!;
    expect(long.sections[0]!.items[0]!.text.length).toBeLessThanOrEqual(
      LIMITS.text,
    );
    expect(periods(parseFlow("- a | x\n- b | y\n- a | z")!)).toEqual([
      "a",
      "b",
    ]);
  });
});
