import AxeBuilder from "@axe-core/playwright";
import { test, expect, type Locator, type Page } from "@playwright/test";
import {
  box,
  choose,
  frame,
  on,
  place,
  saved,
  thing,
  words,
  type Shape,
} from "./deck";
import { desk, drawn, emptied, open, phone, tool } from "./document";
import { settle } from "./helpers";

// Whole slides: added with a layout, copied, moved and taken away, and what's on one copied to
// another. All of it is there at once, and a step to go back.

test.beforeEach(({ request }) => emptied(request));

const slides = (reader: Locator) => reader.locator(".slides-deck > .slide");
/** A new presentation, as Files makes it. */
async function fresh(page: Page, size = desk) {
  await page.setViewportSize(size);
  await page.goto("/files");
  const made = page.waitForResponse(
    (one) =>
      one.url().endsWith("/api/docs") && one.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Blank presentation" }).click();
  const ref = `doc:${(await (await made).json()).id}`;
  const reader = page.locator("[data-slot=reader]");
  await expect(slides(reader)).toHaveCount(1);
  return { reader, ref };
}
/** The menu of the slide that's worked on. */
async function menu(page: Page, reader: Locator, number: number) {
  const name = `Slide ${number}`;
  await tool(reader, name).click();
  return page.getByRole("dialog", { name, exact: true });
}
/** Where the slides are said to be: their numbers under them. */
const numbers = (reader: Locator) =>
  reader.locator(".slide-caption > b").allTextContents();
const undo = "ControlOrMeta+z";
const redo = "ControlOrMeta+Shift+z";

test("slides are added, moved and deleted at once, and come back @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await fresh(page);
  const title = reader.locator(".slide-text[data-prompt='Click to add title']");
  await expect(title).toHaveAttribute("data-empty", "");
  await title.click();
  await page.keyboard.type("Garden co-op");
  await expect(title).not.toHaveAttribute("data-empty", "");

  const first = await menu(page, reader, 1);
  for (const name of ["Move up", "Move down", "Delete slide"])
    await expect(first.getByRole("button", { name })).toBeDisabled();
  await first.getByRole("button", { name: "New slide", exact: true }).click();
  await expect(slides(reader)).toHaveCount(2);
  await expect(tool(reader, "Slide 2")).toBeVisible();
  // After a title comes a slide with content.
  const second = slides(reader).nth(1);
  await expect(second.locator(".slide-text")).toHaveCount(2);
  await second.locator(".slide-text").first().click();
  await page.keyboard.type("Plots");

  // At the end there's always a place for another one: like the one before it.
  await reader.getByRole("button", { name: "New slide", exact: true }).click();
  await expect(slides(reader)).toHaveCount(3);
  await slides(reader).nth(2).locator(".slide-text").first().click();
  await page.keyboard.type("Water");

  await (
    await menu(page, reader, 3)
  )
    .getByRole("button", { name: "Move up" })
    .click();
  await expect(slides(reader).nth(1)).toContainText("Water");
  expect(await numbers(reader)).toEqual(["1", "2", "3"]);
  await (
    await menu(page, reader, 2)
  )
    .getByRole("button", { name: "Delete slide" })
    .click();
  await expect(slides(reader)).toHaveCount(2);
  await expect(reader).not.toContainText("Water");

  // Step by step back, and there again.
  await page.keyboard.press(undo);
  await expect(slides(reader).nth(1)).toContainText("Water");
  await page.keyboard.press(undo);
  await expect(slides(reader).nth(2)).toContainText("Water");
  expect(await numbers(reader)).toEqual(["1", "2", "3"]);
  await page.keyboard.press(redo);
  await expect(slides(reader).nth(1)).toContainText("Water");
  const all = await saved(reader, request, ref);
  expect(all.map(({ shapes }) => words(shapes[0]!))).toEqual([
    "Garden co-op",
    "Water",
    "Plots",
  ]);
});

test("a new slide has the layout that's chosen", async ({ page, request }) => {
  const { reader, ref } = await fresh(page);
  const first = await menu(page, reader, 1);
  const layouts = first.getByRole("region", {
    name: "New slide with a layout",
  });
  await expect(layouts.getByRole("button")).toHaveCount(9);
  // Each is shown as it begins.
  await expect(
    layouts
      .getByRole("button", { name: "Two Content" })
      .locator(".slide-text[data-seat]"),
  ).toHaveCount(3);
  await layouts.getByRole("button", { name: "Two Content" }).click();
  await expect(slides(reader)).toHaveCount(2);
  const [left, right] = [1, 2].map((at) =>
    slides(reader).nth(1).locator(".slide-text").nth(at),
  ) as [Locator, Locator];
  await left.click();
  await page.keyboard.type("Beds");
  await right.click();
  await page.keyboard.type("Pots");
  // The same one again, with the key for it.
  await page.keyboard.press("Control+m");
  await expect(slides(reader)).toHaveCount(3);
  const all = await saved(reader, request, ref);
  const seen = (shape: Shape) => [words(shape), shape.paragraphs![0]!.size];
  expect(all[1]!.shapes.slice(1).map(seen)).toEqual([
    ["Beds", 28],
    ["Pots", 28],
  ]);
  expect(all[2]!.shapes.map(place)).toEqual(all[1]!.shapes.map(place));
});

test("a slide is copied as it is now, and goes its own way", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { name: "beds.pptx" });
  const sort = thing(reader, "Sort the seeds");
  await sort.locator("p").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" well");
  await choose(page, sort);
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Escape");
  await page.keyboard.press("ControlOrMeta+Shift+d");
  await expect(slides(reader)).toHaveCount(3);
  const copy = on(reader, 2);
  await expect(copy).toHaveCount(await on(reader, 1).count());
  const other = copy.filter({ hasText: "Sort the seeds well" });
  expect(await box(other)).toEqual(await box(sort));
  await other.locator("p").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" again");
  await expect(sort).toHaveText("Sort the seeds well");

  const [one, two, three] = await saved(reader, request, ref);
  expect(two!.shapes.map(place)).toEqual(one!.shapes.map(place));
  const said = (shapes: Shape[]) => shapes.map(words).filter(Boolean);
  expect(said(one!.shapes)).toContain("Sort the seeds well");
  expect(said(two!.shapes)).toContain("Sort the seeds well again");
  // Its lines hold on to its own boxes, and it has the picture, too.
  expect(two!.shapes.map(({ start }) => start).filter(Boolean)).toHaveLength(1);
  expect(two!.shapes.filter(({ image }) => image)).toHaveLength(1);
  expect(said(three!.shapes)).toContain("What it looks like");
});

test("what's chosen is copied and cut to another slide", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { name: "beds.pptx" });
  await choose(page, thing(reader, "Ask Avery"));
  const from = await box(thing(reader, "Ask Avery"));
  await page.keyboard.press("ControlOrMeta+c");
  const heading = thing(reader, "What it looks like");
  await choose(page, heading);
  await page.keyboard.press("ControlOrMeta+v");
  const there = on(reader, 2).filter({ hasText: "Ask Avery" });
  await expect(there).toHaveCount(1);
  expect(await box(there)).toEqual(from);
  await expect(frame(reader)).toHaveAccessibleName("Text box: Ask Avery");
  // Beside the first one the second time.
  await page.keyboard.press("ControlOrMeta+v");
  await expect(there).toHaveCount(2);

  // A picture is cut from one slide, and put on the other.
  await choose(page, on(reader).nth(6));
  await page.keyboard.press("ControlOrMeta+x");
  await expect(on(reader).locator("img")).toHaveCount(0);
  await choose(page, heading);
  await page.keyboard.press("ControlOrMeta+v");
  await expect(on(reader, 2).locator("img")).toHaveCount(1);

  const [one, two] = await saved(reader, request, ref);
  expect(one!.shapes.some(({ image }) => image)).toBe(false);
  expect(two!.shapes.filter(({ image }) => image)).toHaveLength(1);
  expect(
    two!.shapes.filter((shape) => words(shape) === "Ask Avery"),
  ).toHaveLength(2);

  // Among words it's words.
  await choose(page, thing(reader, "Sow in trays"));
  await page.keyboard.press("ControlOrMeta+c");
  await heading.locator("p").click();
  await page.keyboard.press("End");
  await page.keyboard.type(": ");
  await page.keyboard.press("ControlOrMeta+v");
  await expect(heading).toHaveText("What it looks like: Sow in trays");
});

test("a layout's place for a picture asks for one, and is filled by it", async ({
  page,
  request,
}) => {
  const { reader, ref } = await fresh(page);
  await (
    await menu(page, reader, 1)
  )
    .getByRole("button", { name: "Picture with Caption" })
    .click();
  const asks = reader.getByRole("button", { name: "Add a picture" });
  const chooser = page.waitForEvent("filechooser");
  await asks.click();
  const photo = await drawn(page, 400, 200, "beds.png");
  await (await chooser).setFiles(photo);
  await expect(asks).toHaveCount(0);
  await expect(on(reader, 2).locator("img")).toBeVisible();
  // It's higher than the picture is: that isn't squeezed, but cut on both sides.
  const [, two] = await saved(reader, request, ref);
  const shown = two!.shapes.find(({ image }) => image)!;
  expect(place(shown)).toEqual([408.1, 77.8, 486, 383.8]);
  const [left, top, right, bottom] = shown.cut!;
  expect(left).toBeCloseTo(right!, 2);
  expect([top, bottom]).toEqual([0, 0]);
  expect((400 * (1 - left! * 2)) / 200).toBeCloseTo(486 / 383.8, 1);
});

test("on a phone slides are added from the panel", async ({
  browser,
  request,
}) => {
  const context = await browser.newContext({
    ...{ viewport: phone, hasTouch: true, isMobile: true },
  });
  const page = await context.newPage();
  const { reader, ref } = await fresh(page, phone);
  await tool(reader, "Insert").tap();
  const panel = page.getByRole("region", { name: "Insert" });
  await panel.getByRole("button", { name: "Two Content" }).tap();
  await expect(slides(reader)).toHaveCount(2);
  await expect(panel).toHaveCount(0);
  // No keyboard comes with it.
  await expect(reader.locator(".slide-text:focus")).toHaveCount(0);
  await tool(reader, "Insert").tap();
  await expect(panel.getByRole("heading", { name: "Slide 2" })).toBeVisible();
  await panel.getByRole("button", { name: "Duplicate" }).tap();
  await expect(slides(reader)).toHaveCount(3);
  await tool(reader, "Undo").tap();
  await expect(slides(reader)).toHaveCount(2);
  expect(await saved(reader, request, ref)).toHaveLength(2);
  await context.close();
});

test("links to slides go where those are now", async ({ page, request }) => {
  const { reader, ref } = await open(page, request, { name: "steps.pptx" });
  const steps = slides(reader).filter({ hasText: "What to do" });
  await slides(reader)
    .nth(1)
    .locator("p", { hasText: "Before you go" })
    .click();
  await (
    await menu(page, reader, 2)
  )
    .getByRole("button", { name: "Move up" })
    .click();
  await expect(steps).toHaveAttribute("data-index", "1");
  await reader
    .getByRole("link", { name: "See the steps" })
    .click({ modifiers: ["ControlOrMeta"] });
  await expect(tool(reader, "Slide 2")).toBeVisible();
  const [first] = await saved(reader, request, ref);
  expect(first!.shapes[1]!.paragraphs![0]!.runs[0]!.link).toBe("#slide-2");
});

for (const colorScheme of ["light", "dark"] as const)
  test(`the menu of a slide can be read and used by everybody in ${colorScheme}`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme });
    const { reader } = await fresh(page);
    await (
      await menu(page, reader, 1)
    )
      .getByRole("button", { name: "Picture with Caption" })
      .click();
    await expect(slides(reader)).toHaveCount(2);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    // With the keys, too.
    await tool(reader, "Slide 2").focus();
    await page.keyboard.press("Enter");
    const own = page.getByRole("dialog", { name: "Slide 2" });
    await expect(
      own.getByRole("button", { name: "New slide", exact: true }),
    ).toBeFocused();
    await expect(own.locator(".reader-thumb > .slide-surface")).toHaveCount(9);
    await settle(page);
    const { violations } = await new AxeBuilder({ page })
      .include("[data-slot=reader]")
      .include("[data-slot=popover-content]")
      .analyze();
    expect(violations).toEqual([]);
  });
