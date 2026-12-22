import { describe, expect, it } from "vitest";
import {
  checkedSummary,
  headings,
  progress,
  questionNow,
  researchNow,
  researchSummary,
  type Research,
  type ResearchQuestion,
} from "./research";

const question = (patch: Partial<ResearchQuestion> = {}): ResearchQuestion => ({
  text: "How far do they go with a full load?",
  state: "waiting",
  finding: "",
  pages: 0,
  sources: [],
  added: false,
  ...patch,
});
const info = (patch: Partial<Research> = {}): Research => ({
  title: "Cargo bikes for a garden co-op",
  depth: "standard",
  state: "looking",
  questions: [
    question({ state: "done", pages: 4 }),
    question({ state: "reading", pages: 1 }),
    question(),
  ],
  searches: 5,
  pages: 5,
  checked: 0,
  corrected: 0,
  ...patch,
});

describe("deep research, in words", () => {
  it("says what it's at", () => {
    expect(researchNow(info({ state: "planning", questions: [] }))).toBe(
      "Planning the research",
    );
    expect(researchNow(info())).toBe("1 of 3 questions done");
    expect(researchNow(info({ questions: [question()] }))).toBe(
      "Looking into 1 question",
    );
    expect(researchNow(info({ state: "proving", checked: 34 }))).toBe(
      "Checking 34 statements against their sources",
    );
    expect(researchNow(info({ state: "proving", checked: 1 }))).toBe(
      "Checking 1 statement against its sources",
    );
  });
  it("says what a question is at", () => {
    expect(questionNow(question())).toBe("");
    expect(questionNow(question({ state: "reading" }))).toBe("Reading");
    expect(questionNow(question({ state: "reading", pages: 1 }))).toBe(
      "Reading · 1 page",
    );
    expect(questionNow(question({ state: "noting", pages: 4 }))).toBe(
      "Taking notes from 4 pages",
    );
  });
  it("sums it up in one line", () => {
    const done = info({
      state: "done",
      started_at: "2026-12-22T10:00:00Z",
      finished_at: "2026-12-22T10:04:12Z",
    });
    expect(researchSummary(done, "complete")).toBe("Read 5 pages in 4m 12s");
    expect(researchSummary(done, "stopped")).toBe("Stopped after 5 pages");
    expect(researchSummary(info({ started_at: null }), "stopped")).toBe(
      "Stopped before the research began",
    );
    expect(checkedSummary(info({ checked: 34, corrected: 2 }))).toBe(
      "34 statements checked against their sources, 2 corrected",
    );
    expect(checkedSummary(info())).toBe("");
  });
  it("only moves forward while questions get done", () => {
    const at = [
      info({ state: "planned" }),
      info({ questions: [question(), question()] }),
      info({ questions: [question({ state: "reading" }), question()] }),
      info({ questions: [question({ state: "done" }), question()] }),
      info({
        questions: [question({ state: "done" }), question({ state: "done" })],
      }),
    ].map(progress);
    expect(at).toEqual([...at].sort((a, b) => a - b));
    expect(at[0]).toBe(0);
    expect(at.at(-1)).toBeLessThan(1);
  });
  it("lists a report's headings without their Markdown", () => {
    expect(
      headings(
        "# Title\n\n## What **each** bike carries [1]\n\n### Not this\n\n```\n## code\n```\n\n## [Prices](https://a.example) ##",
      ),
    ).toEqual(["What each bike carries", "Prices"]);
  });
});
