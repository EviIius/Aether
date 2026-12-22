import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const styles = readdirSync(__dirname)
  .filter((name) => name.endsWith(".css"))
  .map((name) => ({
    name,
    css: readFileSync(join(__dirname, name), "utf8").replace(
      /\/\*[\s\S]*?\*\//g,
      "",
    ),
  }));
const rules = styles.flatMap(({ name, css }) =>
  [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, selector, body]) => ({
    name,
    selector: selector.trim().replace(/\s+/g, " "),
    properties: body
      .split(";")
      .map((line) => line.split(":")[0].trim())
      .filter(Boolean),
  })),
);

describe("stylesheets", () => {
  it("never mix transform with translate, scale or rotate in one rule", () => {
    // The build folds them into one `transform`, so a `translate: none` meant to cancel
    // another rule is lost, and the two add up. That's how the switches' knobs ended up
    // off their tracks in the built app while the dev server looked right.
    expect(
      rules.filter(
        ({ properties }) =>
          properties.includes("transform") &&
          ["translate", "scale", "rotate"].some((p) => properties.includes(p)),
      ),
    ).toEqual([]);
  });

  it("keep transitions for springy controls in motion.css, which loads last", () => {
    // A transition set earlier for the same element is silently overridden there.
    expect(
      rules.filter(
        ({ name, selector, properties }) =>
          name !== "motion.css" &&
          properties.includes("transition") &&
          /^\[data-slot="(switch|slider)-(track|thumb)"\]$/.test(selector),
      ),
    ).toEqual([]);
  });
});
