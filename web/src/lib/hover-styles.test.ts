import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const styles = join(import.meta.dirname, "../styles");

/** Rules with :hover that a phone would apply too. After a tap its browser keeps an
 * element "hovered", so the button stays lit until the next tap somewhere else. */
function loose(css: string) {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const found: string[] = [];
  const open: string[] = [];
  let last = "";
  for (const char of text) {
    if (char === "{") {
      const rule = last.trim();
      if (
        rule.includes(":hover") &&
        !open.some((parent) => parent.includes("(hover: hover)"))
      )
        found.push(rule);
      open.push(rule);
      last = "";
    } else if (char === "}") {
      open.pop();
      last = "";
    } else if (char === ";") last = "";
    else last += char;
  }
  return found;
}

it("lights nothing up on hover where there's no pointer", () => {
  for (const file of readdirSync(styles).filter((name) =>
    name.endsWith(".css"),
  ))
    expect([file, loose(readFileSync(join(styles, file), "utf8"))]).toEqual([
      file,
      [],
    ]);
  expect(loose("a:hover { color: red }")).toEqual(["a:hover"]);
});
