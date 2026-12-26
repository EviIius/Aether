import AxeBuilder from "@axe-core/playwright";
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
  thing,
  words,
} from "./deck";
import { emptied, open, phone, tool } from "./document";
import { settle } from "./helpers";

// Several things on a slide at once: chosen, moved, put in line, copied, coloured and taken away. The
// plan of an invented garden co-op has two boxes with a line between them, an arrow, two pots that
// are one, a picture and a note.

test.beforeEach(({ request }) => emptied(request));

const beds = { name: "beds.pptx" };
/** Its things, from the lowest. */
const [SORT, SOW, LINE, ARROW, POTS, GATE, NOTE] = [1, 2, 3, 4, 5, 6, 7];
const places = async (reader: Locator, ...which: number[]) =>
  Promise.all(which.map(async (at) => box(on(reader).nth(at))));

/** Near the lower edge of something, away from its words. */
async function low(one: Locator) {
  const { x, y, width, height } = (await one.boundingBox())!;
  return [x + width / 2, y + height - 4] as const;
}
/** Chooses some with the mouse. */
async function choose(page: Page, reader: Locator, ...which: number[]) {
  const [first, ...more] = which;
  await page.mouse.click(...(await low(on(reader).nth(first!))));
  await page.keyboard.down("Shift");
  for (const at of more)
    await page.mouse.click(...(await low(on(reader).nth(at))));
  await page.keyboard.up("Shift");
  await expect(page.locator(".thing-one")).toHaveCount(which.length);
  await expect(frame(reader)).toBeFocused();
}

test("several are chosen with Shift, and go together with the line between them @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const point = await each(reader);
  await choose(page, reader, SORT, SOW);
  await expect(frame(reader)).toHaveAccessibleName(
    "2 together: Shape: Sort the seeds, Shape: Sow in trays",
  );
  await pull(page, await low(on(reader).nth(SOW)), [40 * point, 47 * point]);
  const [sort, sow, line] = await places(reader, SORT, SOW, LINE);
  expect(sort![0]).toBeGreaterThan(72 + 30);
  expect(sort![1]).toBeGreaterThan(108 + 30);
  expect(sow![0]! - sort![0]!).toBe(360);
  expect(sow![1]).toBe(sort![1]);
  // The line goes from one to the other still.
  expect(line!.slice(0, 2)).toEqual([sort![0]! + 180, sort![1]! + 36]);

  // Pressed once more with Shift, one of them isn't any more; pressed alone, only that one is.
  await page.keyboard.down("Shift");
  await page.mouse.click(...(await low(on(reader).nth(SORT))));
  await page.keyboard.up("Shift");
  await expect(frame(reader)).toHaveAccessibleName("Shape: Sow in trays");
  await page.keyboard.press("Escape");
  await choose(page, reader, SORT, ARROW, GATE);
  await page.mouse.click(...(await low(on(reader).nth(ARROW))));
  await expect(frame(reader)).toHaveAccessibleName("Shape");
  await expect(page.locator(".thing-one")).toHaveCount(0);

  const [slide] = await saved(reader, request, ref);
  const now = slide!.shapes.filter((one) => one.thing);
  expect(place(now[2]!)).toEqual(sow!.slice(0, 4));
  expect(now[3]).toMatchObject({ start: "s0o3", end: "s0o4" });
  // It was one step.
  await tool(reader, "Undo").click();
  expect(await places(reader, SORT, SOW)).toEqual([
    [72, 108, 180, 72, 0],
    [432, 108, 180, 72, 0],
  ]);
  await expect(tool(reader, "Undo")).toBeDisabled();
});

test("a frame that's pulled around some chooses what's altogether in it", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, beds);
  const surface = (await reader
    .locator(".slide-surface")
    .first()
    .boundingBox())!;
  const point = await each(reader);
  const at = (x: number, y: number) =>
    [surface.x + x * point, surface.y + y * point] as const;
  const net = page.locator(".thing-net");
  // The line is in it, too, but only half of the second box.
  await pull(page, at(40, 90), [200 * point, 130 * point], async () => {
    await expect(net).toBeVisible();
    await expect(page.locator(".thing-one")).toHaveCount(0);
    await page.mouse.move(...at(700, 220));
    await expect(page.locator(".thing-one")).toHaveCount(3);
    await expect(card(page)).toHaveCount(0);
  });
  await expect(net).toHaveCount(0);
  await expect(card(page)).toBeVisible();
  await expect(frame(reader)).toHaveAccessibleName(/^3 together: .*Line$/);

  // With Shift there are more of them; given up, it's as it was.
  await page.keyboard.down("Shift");
  await pull(page, at(40, 240), [600 * point, 100 * point], async () => {
    await expect(page.locator(".thing-one")).toHaveCount(5);
    await page.keyboard.press("Escape");
  });
  await expect(page.locator(".thing-one")).toHaveCount(3);
  await pull(page, at(40, 240), [600 * point, 100 * point]);
  await page.keyboard.up("Shift");
  await expect(page.locator(".thing-one")).toHaveCount(5);
  // Pressed where nothing is, nothing is chosen.
  await page.mouse.click(...at(900, 500));
  await expect(frame(reader)).toHaveCount(0);

  // Beside its words, a box that isn't seen lets a frame begin, too; pressed there, it has the
  // caret.
  const note = thing(reader, "Ask Avery");
  const far = async () => {
    const { x, y, width, height } = (await note.boundingBox())!;
    return [x + width * 0.8, y + height / 2] as const;
  };
  await pull(page, await far(), [-100 * point, -200 * point]);
  await expect(note.locator(".slide-text")).not.toBeFocused();
  await page.mouse.click(...(await far()));
  await expect(note.locator(".slide-text")).toBeFocused();
  await page.keyboard.type("!");
  await expect(note).toHaveText("Ask Avery!");
});

test("they're put in line with each other, and one with its slide", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const arrange = (name: string) =>
    page.getByRole("group", { name: "Arrange" }).getByRole("button", { name });
  await choose(page, reader, SOW, ARROW, GATE);
  await card(page).getByRole("button", { name: "Arrange" }).click();
  await settle(page);
  expect(
    (await new AxeBuilder({ page }).include(".thing-paints").analyze())
      .violations,
  ).toEqual([]);
  await arrange("Align bottom").click();
  const [sow, arrow, gate] = await places(reader, SOW, ARROW, GATE);
  expect([sow, arrow, gate].map((one) => one![1]! + one![3]!)).toEqual([
    324, 324, 324,
  ]);
  await arrange("Distribute horizontally").click();
  const [between] = await places(reader, SOW);
  // As much room on either side of the one in the middle.
  expect(between![0]! - (72 + 144)).toBeCloseTo(684 - between![0]! - 180, 1);
  expect(await places(reader, ARROW, GATE)).toEqual([arrow, gate]);
  // The line that holds on to it went along.
  const [line] = await places(reader, LINE);
  expect(line![0]! + line![2]!).toBeCloseTo(between![0]!, 1);

  await arrange("Arrange").click();
  await tool(reader, "Undo").click();
  await page.keyboard.press("Escape");
  const { x, y, height } = (await on(reader).nth(POTS).boundingBox())!;
  await page.mouse.click(x + height / 2, y + height / 2); // Between them is nothing.
  await card(page).getByRole("button", { name: "Arrange" }).click();
  await expect(arrange("Distribute vertically")).toBeDisabled();
  await arrange("Align center").click();
  await arrange("Align middle").click();
  expect(await places(reader, POTS)).toEqual([[372, 234, 216, 72, 0]]);
  const [slide] = await saved(reader, request, ref);
  const pots = slide!.things.find(({ id }) => id === "s0o7")!;
  expect(place(pots.box!)).toEqual([372, 234, 216, 72]);
});

test("they get larger as one, and are copied, coloured and deleted together", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const { keyboard } = page;
  const point = await each(reader);
  await choose(page, reader, SORT, SOW, LINE);
  await expect(grips(reader)).toHaveCount(4);
  await expect(grips(reader, "x")).toHaveCount(0);
  await pull(page, await middle(grips(reader).nth(2)), [
    -270 * point,
    -36 * point,
  ]);
  const [sort, sow, line] = await places(reader, SORT, SOW, LINE);
  for (const one of [sort!, sow!]) {
    expect(one[2]).toBeCloseTo(90, 0);
    expect(one[3]! / one[2]!).toBeCloseTo(72 / 180, 2);
  }
  expect(sort!.slice(0, 2)).toEqual([72, 108]);
  expect(line![0]).toBeCloseTo(sort![0]! + sort![2]!, 1);

  await keyboard.press("ControlOrMeta+d");
  await expect(on(reader)).toHaveCount(11);
  await expect(page.locator(".thing-one")).toHaveCount(3);
  await keyboard.press("ArrowDown");
  await card(page).getByRole("button", { name: "Fill" }).click();
  await page.getByRole("button", { name: "Accent 2", exact: true }).click();
  await keyboard.press("Escape");
  await tool(reader, "Italic").click();
  // What's typed isn't for any of them.
  await keyboard.press("x");

  const [slide] = await saved(reader, request, ref);
  const fresh = slide!.shapes.slice(-3);
  expect(fresh.map((one) => (one as unknown as { fill: string }).fill)).toEqual(
    ["#ED7D31", "#ED7D31", ""],
  );
  expect(fresh.map(words)).toEqual(["Sort the seeds", "Sow in trays", ""]);
  const [run] = fresh[0]!.paragraphs![0]!.runs;
  expect((run as unknown as { i: boolean }).i).toBe(true);
  // The line between the copies is theirs.
  expect(fresh[2]).toMatchObject({
    ...{ start: fresh[0]!.thing, end: fresh[1]!.thing },
  });
  expect(place(fresh[0]!)[1]).toBeCloseTo(108 + 18 + 6, 1);

  await keyboard.press("Delete");
  await expect(on(reader)).toHaveCount(8);
  await expect(frame(reader)).toHaveCount(0);
  await tool(reader, "Undo").click();
  await expect(on(reader)).toHaveCount(11);
  // The copies are cut, and pasted on another slide.
  await choose(page, reader, 8, 9, 10);
  await page.evaluate(() => {
    const data = new DataTransfer();
    const act = (type: string) =>
      document.activeElement!.dispatchEvent(
        new ClipboardEvent(type, {
          ...{ clipboardData: data, bubbles: true, cancelable: true },
        }),
      );
    act("cut");
    document.querySelectorAll(".slide")[1]!.scrollIntoView({ block: "center" });
    (window as unknown as { paste: () => void }).paste = () => act("paste");
  });
  await expect(on(reader)).toHaveCount(8);
  const there = on(reader, 2);
  const before = await there.count();
  await there.first().locator("p").click();
  await keyboard.press("Escape");
  await page.evaluate(() =>
    (window as unknown as { paste: () => void }).paste(),
  );
  await expect(there).toHaveCount(before + 3);
  const [, next] = await saved(reader, request, ref);
  const [first, second, between] = next!.shapes.slice(-3);
  expect([first!, second!].map(words)).toEqual([
    "Sort the seeds",
    "Sow in trays",
  ]);
  expect(between).toMatchObject({
    ...{ type: "line", start: first!.thing, end: second!.thing },
  });
});

test("all of them are chosen and moved with the keys alone", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, beds);
  const { keyboard } = page;
  await on(reader).first().locator("p").click();
  await keyboard.press("Escape");
  await keyboard.press("ControlOrMeta+a");
  await expect(page.locator(".thing-one")).toHaveCount(8);
  await expect(frame(reader)).toBeFocused();
  const was = await places(reader, SORT, NOTE);
  await keyboard.press("ArrowRight");
  await keyboard.press("ControlOrMeta+ArrowDown");
  const now = await places(reader, SORT, NOTE);
  now.forEach((one, at) => {
    expect(one[0]! - was[at]![0]!).toBe(6);
    expect(one[1]! - was[at]![1]!).toBe(1);
  });
  await keyboard.press("Shift+F10");
  await expect(card(page).getByRole("button").first()).toBeFocused();
  await keyboard.press("Escape");
  await expect(frame(reader)).toBeFocused();
  // To the next one from the last of them, by itself.
  await keyboard.press("Tab");
  await expect(page.locator(".thing-one")).toHaveCount(0);
  await expect(frame(reader)).toHaveAccessibleName(
    "Text box: Where the beds go",
  );
  await keyboard.press("Escape");
  await keyboard.press("ControlOrMeta+a");
  await expect(page.locator(".thing-one")).toHaveCount(8);
});

test("on a phone others are chosen with a tap, and the card is out of their way", async ({
  browser,
  request,
}) => {
  const context = await browser.newContext({
    ...{ viewport: phone, hasTouch: true, isMobile: true },
  });
  const page = await context.newPage();
  const { reader, ref } = await open(page, request, { ...beds, size: phone });
  const tap = async (at: number) =>
    page.touchscreen.tap(...(await middle(on(reader).nth(at))));
  await tap(ARROW);
  await expect(card(page)).toBeVisible();
  const slide = (await reader.locator(".slide-surface").first().boundingBox())!;
  await settle(page);
  const bar = (await card(page).boundingBox())!;
  expect(bar.y).toBeGreaterThan(slide.y + slide.height);
  expect(bar.y + bar.height).toBeLessThanOrEqual(phone.height);
  await expect(reader.locator(".reader-pill")).toBeHidden();

  const more = card(page).getByRole("button", { name: "Select more" });
  await more.tap();
  await expect(more).toHaveAttribute("aria-pressed", "true");
  await tap(GATE);
  await tap(SORT);
  await expect(page.locator(".thing-one")).toHaveCount(3);
  // Tapped again, one isn't any more.
  await tap(GATE);
  await expect(page.locator(".thing-one")).toHaveCount(2);
  await tap(GATE);
  await expect(page.locator(".thing-one")).toHaveCount(3);

  await card(page).getByRole("button", { name: "Arrange" }).tap();
  const rows = page.getByRole("group", { name: "Arrange" });
  await settle(page);
  for (const button of await rows.getByRole("button").all()) {
    const { width, height } = (await button.boundingBox())!;
    expect(Math.min(width, height)).toBeGreaterThanOrEqual(43.5);
  }
  await rows.getByRole("button", { name: "Align left" }).tap();
  const [sort, arrow, gate] = await places(reader, SORT, ARROW, GATE);
  expect([sort![0], arrow![0], gate![0]]).toEqual([72, 72, 72]);
  await rows.getByRole("button", { name: "Arrange" }).tap();

  // Where nothing is, a tap ends that; another one lets go of them.
  const nowhere = [slide.x + slide.width / 2, slide.y + slide.height - 12];
  await page.touchscreen.tap(nowhere[0]!, nowhere[1]!);
  await expect(more).toHaveAttribute("aria-pressed", "false");
  await expect(page.locator(".thing-one")).toHaveCount(3);
  await page.touchscreen.tap(nowhere[0]!, nowhere[1]!);
  await expect(frame(reader)).toHaveCount(0);
  await expect(reader.locator(".reader-pill")).toBeVisible();
  const [first] = await saved(reader, request, ref);
  expect(first!.shapes.find(({ type }) => type === "picture")!.x).toBe(72);
  await context.close();
});
