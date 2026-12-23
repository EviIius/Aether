import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Findings } from "./Findings";

describe("what a close reading found", () => {
  it("shows headings, points and bold words without their signs", () => {
    const text = [
      "Kind: training",
      "",
      "## People",
      "- **Front desk:** Avery (runs it)",
      "  - Blake?",
      "",
      "## Actions",
      "| Action | Who |",
      "|---|---|",
      "| Send the link | Avery |",
    ].join("\n");
    expect(renderToStaticMarkup(<Findings text={text} />)).toBe(
      [
        '<p data-row="head">People</p>',
        '<p data-row="point"><strong>Front desk:</strong> Avery (runs it)</p>',
        '<p data-row="point" data-deep="true">Blake?</p>',
        '<p data-row="head">Actions</p>',
        '<p data-row="line">Action · Who</p>',
        '<p data-row="line">Send the link · Avery</p>',
      ].join(""),
    );
  });
});
