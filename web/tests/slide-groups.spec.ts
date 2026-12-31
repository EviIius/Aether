import { test, expect, type Locator, type Page } from "@playwright/test";
import {
  box,
  card,
  each,
  frame,
  grips,
  middle,
  on,
  place,
  pull,
  saved,
  words,
  type Slide,
} from "./deck";
import { emptied, open, phone, tool } from "./document";

// Things on a slide that become one, and groups that are taken apart, those of the deck and those
// made here. The plan of an invented garden co-op has two boxes with a line between them and two
// pots that are one.

test.beforeEach(({ request }) => emptied(request));

const beds = { name: "beds.pptx" };
const [SORT, SOW, LINE, ARROW, POTS] = [1, 2, 3, 4, 5];

async function low(one: Locator) {
  const { x, y, width, height } = (await one.boundingBox())!;
  return [x + width / 2, y + height - 4] as const;
}
async function choose(page: Page, reader: Locator, ...which: number[]) {
  const [first, ...more] = which;
  await page.mouse.click(...(await low(on(reader).nth(first!))));
  await page.keyboard.down("Shift");
  for (const at of more)
    await page.mouse.click(...(await low(on(reader).nth(at))));
  await page.keyboard.up("Shift");
  await expect(frame(reader)).toBeFocused();
}
/** The two pots, by themselves or not. */
const pots = (reader: Locator) =>
  on(reader).filter({ has: reader.page().locator(".slide-ground") });
const groups = ({ things }: Slide) =>
  things.filter((one) => (one as { parts?: boolean }).parts);

test("things are one, go together, and are taken apart again @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const point = await each(reader);
  await choose(page, reader, SORT, SOW, LINE);
  await card(page).getByRole("button", { name: "Group", exact: true }).click();
  await expect(on(reader)).toHaveCount(6);
  await expect(frame(reader)).toHaveAccessibleName(/^Group: Sort the seeds/);
  // Where the highest of them was.
  const one = on(reader).nth(SORT);
  expect(await box(one)).toEqual([72, 108, 540, 72, 0]);
  const part = one.locator("[data-part]").first();
  await pull(page, await low(part), [36 * point, 180 * point]);
  await pull(page, await middle(grips(reader).nth(2)), [
    -270 * point,
    -36 * point,
  ]);
  await page.keyboard.press("Alt+ArrowRight");
  const [x, y, w, h, turn] = await box(one);
  expect(w).toBeCloseTo(270, 0);
  expect(turn).toBe(15);
  // What's written in it is written as before.
  const sown = one.locator("p", { hasText: "Sow in trays" });
  await page.mouse.click(...(await middle(sown)));
  await expect(frame(reader)).not.toHaveAttribute("data-whole");
  await page.keyboard.press("ControlOrMeta+End");
  await page.keyboard.type(" early");

  let [slide] = await saved(reader, request, ref);
  const [, made] = groups(slide!).sort((a, b) => a.box!.y - b.box!.y);
  const stands = [made!, groups(slide!)[0]!].map((each) => place(each.box!));
  expect(
    stands.some((own) => Math.hypot(own[0]! - x!, own[1]! - y!) < 0.2),
  ).toBe(true);
  expect(slide!.shapes.map(words)).toContain("Sow in trays early");

  await page.keyboard.press("Escape");
  await expect(frame(reader)).toHaveAttribute("data-whole", "true");
  await page.keyboard.press("ControlOrMeta+Shift+g");
  await expect(on(reader)).toHaveCount(8);
  await expect(page.locator(".thing-one")).toHaveCount(3);
  [slide] = await saved(reader, request, ref);
  expect(groups(slide!)).toHaveLength(1);
  const sort = slide!.shapes.find((each) => words(each) === "Sort the seeds")!;
  expect(sort.rotate).toBe(15);
  // The line holds on to it as it did before.
  const line = slide!.shapes.find(({ type }) => type === "line")!;
  expect(line.start).toBe(sort.thing);
  expect(sort.w).toBeCloseTo((180 * w!) / 540, 0);
  expect(h! / w!).toBeCloseTo(72 / 540, 2);
  // And all of it is taken back, step by step.
  for (let at = 0; at < 6; at++) await tool(reader, "Undo").click();
  await expect(on(reader)).toHaveCount(8);
  [slide] = await saved(reader, request, ref);
  expect(slide!.shapes.slice(1, 4).map(place)).toEqual([
    [72, 108, 180, 72],
    [432, 108, 180, 72],
    [252, 144, 180, 0],
  ]);
});

test("a group of the deck is taken apart, and what was in it goes its own way", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const point = await each(reader);
  const own = on(reader).nth(POTS);
  const [left, top, wide, high] = await box(own);
  const { x, y, height } = (await own.boundingBox())!;
  await page.mouse.click(x + height / 2, y + height / 2);
  // It's taken apart as it is now.
  await page.keyboard.press("Alt+ArrowRight");
  await card(page).getByRole("button", { name: "Ungroup" }).click();
  await expect(on(reader)).toHaveCount(9);
  await expect(page.locator(".thing-one")).toHaveCount(2);
  const [first, last] = [on(reader).nth(POTS), on(reader).nth(POTS + 1)];
  const [one, other] = [await box(first), await box(last)];
  expect([one[4], other[4]]).toEqual([15, 15]);
  expect((one[0]! + other[0]! + other[2]!) / 2).toBeCloseTo(
    left! + wide! / 2,
    0,
  );
  expect((one[1]! + other[1]! + other[3]!) / 2).toBeCloseTo(
    top! + high! / 2,
    0,
  );

  await page.keyboard.press("Escape");
  await page.mouse.click(...(await middle(last)));
  await page.keyboard.press("Delete");
  await expect(on(reader)).toHaveCount(8);
  await pull(page, await middle(first), [0, 60 * point]);
  await card(page).getByRole("button", { name: "Fill" }).click();
  await page.getByRole("button", { name: "Accent 2", exact: true }).click();
  await page.keyboard.press("Escape");
  let [slide] = await saved(reader, request, ref);
  expect(groups(slide!)).toHaveLength(0);
  expect(slide!.shapes).toHaveLength(8);
  const pot = slide!.shapes[POTS]! as Slide["shapes"][0] & { fill: string };
  expect([pot.rotate, pot.fill]).toEqual([15, "#ED7D31"]);
  expect(pot.y).toBeCloseTo((await box(first))[1]!, 1);

  // One of them that's copied, and the group again.
  await page.keyboard.press("ControlOrMeta+d");
  await expect(on(reader)).toHaveCount(9);
  [slide] = await saved(reader, request, ref);
  expect(slide!.shapes.at(-1)).toMatchObject({ rotate: 15, fill: "#ED7D31" });
  while (await tool(reader, "Undo").isEnabled())
    await tool(reader, "Undo").click();
  await expect(on(reader)).toHaveCount(8);
  [slide] = await saved(reader, request, ref);
  expect(groups(slide!).map((each) => place(each.box!))).toEqual([
    [left, top, wide, high],
  ]);
});

test("a copy of a group is one, and can be taken apart, and slides with either are copied", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const own = on(reader).nth(POTS);
  const { x, y, height } = (await own.boundingBox())!;
  await page.mouse.click(x + height / 2, y + height / 2);
  await page.keyboard.press("ControlOrMeta+d");
  await page.keyboard.press("ControlOrMeta+Shift+g");
  await expect(on(reader)).toHaveCount(10);
  // One of these, and what the deck had, are one now.
  await page.keyboard.press("Escape");
  await choose(page, reader, SORT, ARROW);
  await page.keyboard.press("ControlOrMeta+g");
  await expect(on(reader)).toHaveCount(9);
  await page.keyboard.press("ControlOrMeta+d");
  await expect(on(reader)).toHaveCount(10);
  let [slide] = await saved(reader, request, ref);
  expect(groups(slide!)).toHaveLength(3);
  const said = slide!.shapes.map(words).filter(Boolean);
  expect(said.filter((one) => one === "Sort the seeds")).toHaveLength(2);

  await page.keyboard.press("ControlOrMeta+Shift+d");
  await expect(reader.locator(".slides-deck > .slide")).toHaveCount(3);
  const [, copy] = await saved(reader, request, ref);
  [slide] = await saved(reader, request, ref);
  expect(copy!.shapes.map((one) => [place(one), words(one)])).toEqual(
    slide!.shapes.map((one) => [place(one), words(one)]),
  );
  expect(await pots(reader).count()).toBeGreaterThan(0);
});

test("on a phone they become one from the card", async ({
  browser,
  request,
}) => {
  const context = await browser.newContext({
    ...{ viewport: phone, hasTouch: true, isMobile: true },
  });
  const page = await context.newPage();
  const { reader, ref } = await open(page, request, { ...beds, size: phone });
  await page.touchscreen.tap(...(await middle(on(reader).nth(ARROW))));
  const own = card(page);
  await expect(own.getByRole("button", { name: "Group" })).toHaveCount(0);
  await own.getByRole("button", { name: "Select more" }).tap();
  await page.touchscreen.tap(...(await low(on(reader).nth(SOW))));
  await own.getByRole("button", { name: "Group", exact: true }).tap();
  await expect(on(reader)).toHaveCount(7);
  const [slide] = await saved(reader, request, ref);
  expect(groups(slide!)).toHaveLength(2);
  await own.getByRole("button", { name: "Ungroup" }).tap();
  await expect(on(reader)).toHaveCount(8);
  await context.close();
});
