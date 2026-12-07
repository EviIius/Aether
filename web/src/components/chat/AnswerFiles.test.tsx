import { describe, expect, it } from "vitest";
import { answerTitle, downloadUrl, hasTable } from "./AnswerFiles";

// The card itself is checked in the browser (tests/office.spec.ts).
describe("answer files", () => {
  it("names the file after the first top-level heading, outside code", () => {
    expect(answerTitle("## Intro\n# **Weekly** notes\n")).toBe("Weekly notes");
    expect(
      answerTitle("```\n# not a heading\n```\n## Real [one](https://x.y)"),
    ).toBe("Real one");
    expect(answerTitle("No headings here.")).toBe("");
  });

  it("knows when an answer has a table", () => {
    expect(hasTable("| a | b |\n|---|:-:|\n| 1 | 2 |")).toBe(true);
    expect(hasTable("a | b without a divider")).toBe(false);
  });

  it("downloads from the answer itself", () => {
    expect(downloadUrl({ id: "answer-1" }, "xlsx")).toBe(
      "/api/messages/answer-1/download?format=xlsx",
    );
  });
});
