import { expect, test } from "vitest";
import talk from "@/design/fixtures/talk.json";
import type { SlideParagraph, SlidesModel, SlideWords } from "@/lib/files";
import { itself, over, saying, shaped, type Text } from "./slide-looks";

/** The boxes and cells of a deck that can be typed into, as the server read them
 * (scripts/make_reader_preview.py). */
const model = talk as unknown as SlidesModel;
const boxes = model.slides.flatMap(({ shapes }) =>
  shapes
    .flatMap((shape): Partial<SlideWords>[] => [
      shape,
      ...(shape.rows ?? []).flatMap((row) => row.cells),
    ])
    .filter(({ levels }) => levels !== undefined),
);
const textOf = ({ levels, base = {}, tighter = 0 }: Partial<SlideWords>) => ({
  ...{ levels: model.levels![levels!]!, base, tighter },
  title: false,
});
const held = (text: string) => {
  const box = boxes.find((one) =>
    one.paragraphs!.some((p) => p.runs.some((run) => run.text.includes(text))),
  )!;
  const p = box.paragraphs!.find((one) =>
    one.runs.some((run) => run.text.includes(text)),
  )!;
  return { p, text: textOf(box) };
};
const drawn = (
  p: SlideParagraph,
  text: Pick<Text, "levels" | "base" | "tighter" | "title">,
) =>
  shaped(
    over(text.levels[p.level], p.own),
    p.level,
    p.runs.length
      ? p.runs.map((run) => ({ ...itself(run, p, text), text: run.text }))
      : [{ ...p.end, text: "" }],
    { ...text, title: p.title },
  );

test("the page draws a paragraph as the server says it looks", () => {
  const all = boxes.flatMap((box) =>
    box.paragraphs!.map((p) => [p, drawn(p, textOf(box))] as const),
  );
  expect(all.length).toBeGreaterThan(15);
  for (const [said, made] of all) {
    const { id: _, runs: _r, own: _o, end: _e, ...rest } = said;
    const { id: _i, runs: _s, ...own } = made;
    expect(own).toEqual(rest);
  }
});

test("a run is told apart from what it only looks like", () => {
  const { p, text } = held("Week");
  const [run] = p.runs;
  // A table's style makes its heading bold; the words say nothing.
  expect(run).toMatchObject({ b: true });
  expect(itself(run!, p, text)).toEqual({});
  expect(itself({ ...run!, own: ["b"] }, p, text)).toEqual({ b: true });
  expect(itself({ ...run!, b: false }, p, text)).toEqual({ b: false });
});

test("at another level a paragraph looks as that says, but for what it says itself", () => {
  const { p, text } = held("Sow the beans");
  const at = (level: number, own = p.own) =>
    shaped(over(text.levels[level], own), level, [{ text: "Sow" }], text);
  expect(at(1)).toMatchObject({ size: 24, left: 54, bullet: "•", level: 1 });
  expect(at(1, saying(p.own, { align: "right", line: 1.5 }))).toMatchObject({
    ...{ size: 24, align: "right", line: 1.5 },
  });
});

test("a sign takes the place of the one before, with all that was said of that", () => {
  const own = {
    ...{ left: 27, indent: -27, align: "center" },
    ...{ bullet: { char: "➢" }, bullet_font: null, bullet_color: "#C00000" },
  };
  expect(saying(own, { sign: "bullet" })).toEqual({
    ...{ left: 27, indent: -27, align: "center" },
    ...{ bullet: { char: "•" }, bullet_font: "Arial" },
  });
  expect(saying(own, { sign: "number", first: -36 }, "Georgia")).toEqual({
    ...{ left: 27, indent: -36, align: "center" },
    ...{ bullet: { count: "arabicPeriod", from: 1 }, bullet_font: "Georgia" },
  });
  expect(saying(own, { sign: "" }).bullet).toEqual({});
  // Nothing is as its level has it.
  expect(saying(own, { sign: null, left: null, first: null })).toEqual({
    align: "center",
  });
});

test("lines are as high as their largest words, and a sign looks like the first", () => {
  const { text } = held("Sow the beans");
  const { size, runs, ...sign } = shaped(
    text.levels[0]!,
    0,
    [
      { text: "Small", size: 14, color: "#C00000", i: true },
      { text: " and usual" },
      { text: " and large", size: 56 },
    ],
    text,
  );
  expect(size).toBe(56);
  // Those that say nothing are told how large they are: the paragraph is larger.
  expect(runs.map((run) => run.size)).toEqual([14, 28, 56]);
  expect(sign).toMatchObject({
    ...{ bullet_color: "#C00000", bullet_size: 0.25, bullet_italic: true },
  });
  // Without words it's as high as those will be that come.
  expect(shaped({}, 0, [{ text: "", size: 40 }], text).size).toBe(40);
  expect(shaped({}, 0, [], text).size).toBe(18);
});
