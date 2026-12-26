import AxeBuilder from "@axe-core/playwright";
import { test, expect, type Locator, type Page } from "@playwright/test";
import {
  box,
  card,
  choose,
  each,
  frame,
  middle,
  on,
  pull,
  saved,
  thing,
  words,
} from "./deck";
import { emptied, open, phone, tool } from "./document";
import { settle } from "./helpers";

// Shapes on slides: put there beside each other, written in, and given other colours. The plan of
// an invented garden co-op has a few already.

test.beforeEach(({ request }) => emptied(request));

const beds = { name: "beds.pptx" };
type Look = { fill?: string; line?: { color: string; width: number } };

/** Puts a shape on the slide from the menu. */
async function put(page: Page, reader: Locator, name: string) {
  const before = await on(reader).count();
  await tool(reader, "Insert").click();
  const shape = page.getByRole("button", { name, exact: true });
  await shape.click();
  await expect(shape).toHaveCount(0);
  await expect(on(reader)).toHaveCount(before + 1);
  return on(reader).nth(before);
}
/** The colours it's drawn in. */
const drawn = (one: Locator) =>
  one.evaluate((thing) => {
    const ground = thing.querySelector<HTMLElement>(":scope > .slide-ground");
    const path = ground?.querySelector("path");
    return {
      fill: path ? path.getAttribute("fill") : ground?.style.backgroundColor,
      line: path?.getAttribute("stroke") ?? null,
      width: path?.getAttribute("stroke-width") ?? null,
    };
  });

test("shapes are put beside each other and written in @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const { keyboard } = page;
  await on(reader, 1).first().locator("p").click();
  await keyboard.press("Escape");
  await keyboard.press("Escape");
  await expect(frame(reader)).toHaveCount(0);

  const store = await put(page, reader, "Cylinder");
  // In the middle of the slide, chosen as a whole; what's typed is written in it.
  expect(await box(store)).toEqual([435, 216, 90, 108, 0]);
  await expect(frame(reader)).toHaveAttribute("data-whole", "true");
  await keyboard.type("Seed store");
  await expect(store.locator(".slide-text")).toBeFocused();
  await expect(store).toHaveText("Seed store");

  // The next ones follow it to the right.
  const arrow = await put(page, reader, "Arrow");
  expect(await box(arrow)).toEqual([555, 270, 162, 0, 0]);
  await expect(frame(reader)).toHaveAccessibleName("Line");
  const sow = await put(page, reader, "Rounded rectangle");
  expect(await box(sow)).toEqual([747, 225, 144, 90, 0]);
  await keyboard.type("Sow");
  await keyboard.press("Enter");
  await keyboard.type("in trays");
  // There's no more room beside it: the next one is under it.
  await keyboard.press("Escape");
  const star = await put(page, reader, "Star");
  expect((await box(star)).slice(0, 2)).toEqual([765, 345]);

  // Written in anew, what was there goes.
  await sow.locator("p").first().click();
  await expect(sow.locator(".slide-text")).toBeFocused();
  await keyboard.press("Escape");
  await expect(frame(reader)).toHaveAccessibleName("Shape: Sow in trays");
  await keyboard.type("Plant out");
  await expect(sow).toHaveText("Plant out");

  const [slide] = await saved(reader, request, ref);
  const own = slide!.shapes.filter((one) => one.thing).slice(-4);
  expect(own.map(words)).toEqual(["Seed store", "", "Plant out", ""]);
  expect(own.map(({ type }) => type)).toEqual(["text", "line", "text", "text"]);
  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  await expect(store).toHaveCount(0);
});

test("a shape gets other colours, and its words stay in sight", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const sort = await put(page, reader, "Rectangle");
  await page.keyboard.type("Sort");
  await page.keyboard.press("Escape");
  const letters = () =>
    sort.locator("p").evaluate((p) => {
      const words = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
      return getComputedStyle(words.nextNode()!.parentElement!).color;
    });
  expect(await letters()).toBe("rgb(255, 255, 255)");

  await card(page).getByRole("button", { name: "Fill" }).click();
  const paints = page.getByRole("group", { name: "Fill" });
  await expect(
    paints.getByRole("button", { name: "Accent 1", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await settle(page);
  expect(
    (await new AxeBuilder({ page }).include(".thing-paints").analyze())
      .violations,
  ).toEqual([]);
  await paints.getByRole("button", { name: "Accent 1, lighter 80%" }).click();
  expect((await drawn(sort)).fill).toBe("rgb(218, 227, 243)");
  // White words wouldn't be seen on that.
  expect(await letters()).toBe("rgb(0, 0, 0)");
  await paints.getByRole("button", { name: "Fill" }).click();

  await card(page).getByRole("button", { name: "Outline" }).click();
  const outline = page.getByRole("group", { name: "Outline" });
  await expect(outline.getByRole("button", { name: "None" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await outline.getByRole("button", { name: "Accent 1", exact: true }).click();
  await outline.getByRole("button", { name: "2 pt" }).click();
  expect(await drawn(sort)).toEqual({
    ...{ fill: "#DAE3F3", line: "#4472C4", width: "2" },
  });

  // They stay as it's made larger, and go along with a copy.
  await page.keyboard.press("Escape");
  await page.keyboard.press("Shift+ArrowRight");
  expect((await drawn(sort)).fill).toBe("#DAE3F3");
  await page.keyboard.press("ControlOrMeta+d");
  const [slide] = await saved(reader, request, ref);
  const looks = slide!.shapes.slice(-2) as unknown as Look[];
  for (const one of looks)
    expect(one).toMatchObject({
      fill: "#DAE3F3",
      line: { color: "#4472C4", width: 2 },
    });
  // One step takes both the ground and the letters back.
  for (let times = 0; times < 5; times++) await tool(reader, "Undo").click();
  expect((await drawn(sort)).fill).toBe("rgb(68, 114, 196)");
  expect(await letters()).toBe("rgb(255, 255, 255)");
});

test("what was there already, a line and a picture have colours too", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const line = reader.locator('.slide-surface > [data-kind="line"]');
  const at = (await line.boundingBox())!;
  await page.mouse.click(at.x + at.width / 2, at.y);
  // It's nothing but a line: it can't have none.
  await card(page).getByRole("button", { name: "Line", exact: true }).click();
  const paints = page.locator(".paint-card");
  await expect(paints.getByRole("button", { name: "None" })).toHaveCount(0);
  await paints.getByRole("button", { name: "Accent 2", exact: true }).click();
  await paints.getByRole("button", { name: "4 pt" }).click();
  await page.keyboard.press("Escape");
  await page.keyboard.press("Escape");

  await choose(page, thing(reader, "Sow in trays"));
  await card(page).getByRole("button", { name: "Fill" }).click();
  await paints.getByRole("button", { name: "None" }).click();
  await paints.getByRole("button", { name: "Fill" }).click();
  await expect(
    card(page).getByRole("button", { name: "Duplicate" }),
  ).toBeVisible();

  const gate = on(reader).nth(6);
  await page.mouse.click(...(await middle(gate)));
  await expect(card(page).getByRole("button", { name: "Fill" })).toHaveCount(0);
  await card(page).getByRole("button", { name: "Outline" }).click();
  await paints.getByRole("button", { name: "2 pt" }).click();

  const [slide] = await saved(reader, request, ref);
  const looks = slide!.shapes as unknown as (Look & { type: string })[];
  expect(looks.find(({ type }) => type === "line")!.line).toMatchObject({
    ...{ color: "#ED7D31", width: 4 },
  });
  expect(looks[2]!.fill).toBe("");
  expect(looks.find(({ type }) => type === "picture")!.line).toMatchObject({
    ...{ color: "#000000", width: 2 },
  });
});

test("with the keys alone, from the menu to its colours", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const { keyboard } = page;
  const before = await on(reader).count();
  await tool(reader, "Insert").focus();
  await keyboard.press("Enter");
  await page.getByRole("button", { name: "Diamond" }).focus();
  await keyboard.press("Enter");
  await expect(on(reader)).toHaveCount(before + 1);
  await expect(frame(reader)).toBeFocused();
  await keyboard.press("Shift+F10");
  await expect(
    card(page).getByRole("button", { name: "Edit its text" }),
  ).toBeFocused();
  await keyboard.press("Tab");
  await keyboard.press("Enter");
  const paints = page.getByRole("group", { name: "Fill" });
  await expect(paints.getByRole("button", { name: "Fill" })).toBeFocused();
  await paints.getByRole("button", { name: "Accent 6", exact: true }).focus();
  await keyboard.press("Enter");
  // Back to the shape itself.
  await keyboard.press("Escape");
  await expect(frame(reader)).toBeFocused();
  await expect(card(page)).toBeVisible();
  const [slide] = await saved(reader, request, ref);
  expect((slide!.shapes.at(-1) as unknown as Look).fill).toBe("#70AD47");
});

test("on a phone a shape comes from the panel and is coloured there", async ({
  browser,
  request,
}) => {
  const context = await browser.newContext({
    ...{ viewport: phone, hasTouch: true, isMobile: true },
  });
  const page = await context.newPage();
  const { reader, ref } = await open(page, request, { ...beds, size: phone });
  const before = await on(reader).count();
  const panel = reader.getByRole("region", { name: "Insert" });
  await tool(reader, "Insert").tap();
  await panel.getByRole("button", { name: "Shape" }).tap();
  await panel.getByRole("button", { name: "Speech bubble" }).tap();
  await expect(on(reader)).toHaveCount(before + 1);
  await expect(panel).toHaveCount(0);
  const says = on(reader).last();
  await card(page).getByRole("button", { name: "Fill" }).tap();
  const paints = page.getByRole("group", { name: "Fill" });
  await settle(page);
  for (const button of await paints.getByRole("button").all()) {
    const { width, height } = (await button.boundingBox())!;
    expect(Math.min(width, height)).toBeGreaterThanOrEqual(40);
  }
  await paints.getByRole("button", { name: "Accent 4", exact: true }).tap();
  await paints.getByRole("button", { name: "Fill" }).tap();
  await page.touchscreen.tap(...(await middle(says)));
  await expect(says.locator(".slide-text")).toBeFocused();
  await page.keyboard.type("Water me");
  const [slide] = await saved(reader, request, ref);
  const last = slide!.shapes.at(-1)!;
  expect(words(last)).toBe("Water me");
  expect((last as unknown as Look).fill).toBe("#FFC000");
  await context.close();
});

test("a new shape is pulled larger, and its outline is right at that size", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const bubble = await put(page, reader, "Cylinder");
  const point = await each(reader);
  const [x, y] = await middle(
    frame(reader).locator('> [data-grip="corner"]').nth(2),
  );
  await pull(page, [x, y], [60 * point, 40 * point]);
  const [, , w, h] = await box(bubble);
  expect(w).toBeGreaterThan(140);
  // Its lid is as high for its width as PowerPoint has it: the server says so.
  const lid = () =>
    bubble
      .locator("path")
      .nth(1)
      .evaluate((path) => (path as SVGPathElement).getBBox().height);
  await expect.poll(lid).toBeCloseTo(Math.min(w!, h!) * 0.25, 0);
  const [slide] = await saved(reader, request, ref);
  expect(slide!.shapes.at(-1)!.w).toBeCloseTo(w!, 1);
});

test("how its words will look is said before there are any", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const { keyboard } = page;
  const bold = tool(reader, "Bold");
  const pressed = (on: boolean) =>
    expect(bold).toHaveAttribute("aria-pressed", String(on));
  const sow = await put(page, reader, "Hexagon");
  await expect(bold).toBeEnabled();
  await bold.click();
  await pressed(true);
  await bold.click();
  await pressed(false);
  await bold.click();
  await keyboard.type("Sow");
  await expect(sow).toHaveText("Sow");
  await keyboard.press("Escape");
  await pressed(true);

  // A list stays one, though nothing is in it yet.
  const list = await put(page, reader, "Rectangle");
  await pressed(false);
  await tool(reader, "Bulleted list").click();
  await expect(list.locator("p")).toHaveAttribute("data-bullet", "•");
  let [slide] = await saved(reader, request, ref);
  expect(slide!.shapes.at(-2)!.paragraphs![0]!.runs[0]!.b).toBe(true);
  await keyboard.type("rake");
  await keyboard.press("Enter");
  await keyboard.type("hoe");
  [slide] = await saved(reader, request, ref);
  expect(words(slide!.shapes.at(-1)!)).toBe("rake|hoe");
  const [first] = slide!.shapes.at(-1)!.paragraphs!;
  expect((first as unknown as { bullet: string }).bullet).toBe("•");
});

test("a list counts on when its words get another colour with the fill", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, beds);
  const steps = await put(page, reader, "Rectangle");
  await page.keyboard.type("1. Sort");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Sow");
  await page.keyboard.press("Escape");
  const signs = () =>
    steps
      .locator("p")
      .evaluateAll((all) =>
        all.map((p) => (p as HTMLElement).dataset.bullet).join(" "),
      );
  expect(await signs()).toBe("1. 2.");
  await card(page).getByRole("button", { name: "Fill" }).click();
  await page.getByRole("button", { name: "Accent 4, lighter 80%" }).click();
  expect(await signs()).toBe("1. 2.");
  await page.keyboard.press("Escape");

  // The card goes along as the slides are scrolled, and isn't there without it.
  const above = async () => {
    const [own, bar] = await Promise.all([
      steps.boundingBox(),
      card(page).boundingBox(),
    ]);
    return own!.y - bar!.y;
  };
  await settle(page);
  const was = await above();
  await page.mouse.move(...(await middle(steps)));
  await page.mouse.wheel(0, 60);
  await expect.poll(above).toBeCloseTo(was, 0);
  await page.mouse.wheel(0, 600);
  await expect(card(page)).toBeHidden();
});

test("all of its colours are in view, however little room there is beside it", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, {
    ...{ ...beds, size: { width: 1280, height: 600 } },
  });
  const sort = await put(page, reader, "Rectangle");
  for (let times = 0; times < 24; times++)
    await page.keyboard.press("Shift+ArrowUp");
  await card(page).getByRole("button", { name: "Outline" }).click();
  await settle(page);
  const paints = (await page.locator(".thing-paints").boundingBox())!;
  const all = (await reader.locator(".slides-frame").boundingBox())!;
  const own = (await sort.boundingBox())!;
  expect(paints.y).toBeGreaterThanOrEqual(all.y);
  expect(paints.y + paints.height).toBeLessThanOrEqual(all.y + all.height);
  // It goes into that no further than it has to.
  expect(own.y + own.height).toBeGreaterThan(paints.y + paints.height);
});
