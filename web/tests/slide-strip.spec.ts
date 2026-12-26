import AxeBuilder from "@axe-core/playwright";
import { test, expect, type Locator } from "@playwright/test";
import { middle, pull, saved, slides, words } from "./deck";
import { emptied, open, phone, tool } from "./document";
import { settle } from "./helpers";

// The slides in small: beside the deck on a wide screen, and in a list on a phone. They're gone to,
// and pulled into another order. An invented deck: a rota, a flow with the harvest, an open day.

test.beforeEach(({ request }) => emptied(request));

const season = { name: "season.pptx", size: { width: 1920, height: 1080 } };
const strip = (reader: Locator) =>
  reader.getByRole("navigation", { name: "Slides" });
const small = (list: Locator) => list.locator("li > button");
/** The slides by what they were called at first, as they follow each other now. */
const order = (reader: Locator) =>
  slides(reader).evaluateAll((all) =>
    all.map((one) => (one as HTMLElement).dataset.slide).join(" "),
  );
const undo = "ControlOrMeta+z";

test("with room for them the slides are beside the deck in small @smoke", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, season);
  const all = small(strip(reader));
  await expect(all).toHaveCount(3);
  await expect(all.first()).toHaveAttribute("aria-current", "location");
  await expect(all.first()).toHaveAccessibleName("Slide 1: Who waters when");
  await expect(all.nth(1).locator(".slide-chart")).toHaveCount(1);

  await all.nth(2).click();
  await expect(tool(reader, "Slide 3")).toBeVisible();
  await expect(slides(reader).nth(2)).toBeInViewport();
  await expect(all.nth(2)).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(all.nth(1)).toBeFocused();
  await expect(tool(reader, "Slide 2")).toBeVisible();

  // What's typed is seen there, too.
  const last = slides(reader).nth(1).locator("p", { hasText: "Plant out" });
  await last.click({ position: { x: 12, y: 10 } });
  await page.keyboard.press("End");
  await page.keyboard.type(" in May");
  await expect(all.nth(1).locator(".reader-thumb")).toContainText(
    "Plant out in May",
  );

  // Without them the deck has all the room, also the next time.
  const wide = async () => (await slides(reader).first().boundingBox())!.width;
  const before = await wide();
  const pill = reader.getByRole("group", { name: "View" });
  await pill.getByRole("button", { name: /Hide the slides/ }).click();
  await expect(strip(reader)).toHaveCount(0);
  await expect.poll(wide).toBeGreaterThan(before + 100);
  await page.reload();
  await page.getByRole("button", { name: "Open season.pptx" }).click();
  await expect(slides(reader)).toHaveCount(3);
  await expect(strip(reader)).toHaveCount(0);
  await pill.getByRole("button", { name: /Show the slides/ }).click();
  await expect(all).toHaveCount(3);
});

test("a slide is pulled elsewhere among the small ones", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, season);
  const all = small(strip(reader));
  const line = reader.locator(".slide-seam");
  const first = await middle(all.first());
  const down = (await middle(all.nth(2)))[1] - first[1] + 20;
  // Put back while it's held.
  await pull(page, first, [0, down], async () => {
    await expect(line).toHaveCount(1);
    await page.keyboard.press("Escape");
    await expect(line).toHaveCount(0);
  });
  expect(await order(reader)).toBe("0 1 2");
  await settle(page);

  await pull(page, first, [0, down]);
  await expect(line).toHaveCount(0);
  await expect.poll(() => order(reader)).toBe("1 2 0");
  await expect(all.nth(2)).toHaveAccessibleName("Slide 3: Who waters when");
  await expect(all.nth(2)).toHaveAttribute("aria-current", "location");
  const told = await saved(reader, request, ref);
  expect(words(told[2]!.shapes.at(-2)!)).toBe("Who waters when");
  await page.keyboard.press(undo);
  await expect.poll(() => order(reader)).toBe("0 1 2");
});

test("the small slides have the keys of PowerPoint, and a menu", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, season);
  const all = small(strip(reader));
  await all.first().click();
  await page.keyboard.press("ControlOrMeta+ArrowDown");
  await expect.poll(() => order(reader)).toBe("1 0 2");
  await expect(all.nth(1)).toBeFocused();
  await page.keyboard.press("ControlOrMeta+Shift+ArrowDown");
  await expect.poll(() => order(reader)).toBe("1 2 0");
  await page.keyboard.press("Home");
  await expect(all.first()).toBeFocused();
  await page.keyboard.press("Delete");
  await expect.poll(() => order(reader)).toBe("2 0");
  await expect(all.first()).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(slides(reader)).toHaveCount(3);
  await expect(all.nth(1)).toBeFocused();
  for (const now of ["2 0", "1 2 0", "1 0 2", "0 1 2"]) {
    await page.keyboard.press(undo);
    await expect.poll(() => order(reader)).toBe(now);
  }

  await all.nth(2).click({ button: "right" });
  const menu = page.getByRole("menu", { name: "Slide 3" });
  await expect(
    menu.getByRole("menuitem", { name: "Move down" }),
  ).toBeDisabled();
  await menu.getByRole("menuitem", { name: "Duplicate" }).click();
  await expect(all).toHaveCount(4);
  await expect(all.nth(3)).toHaveAccessibleName("Slide 4: Open day");
  await expect(all.nth(3)).toBeFocused();
});

test("on a phone a slide that's held is moved in the list", async ({
  browser,
  request,
}) => {
  const context = await browser.newContext({
    ...{ viewport: phone, hasTouch: true, isMobile: true },
  });
  const page = await context.newPage();
  const { reader, ref } = await open(page, request, { ...season, size: phone });
  await expect(strip(reader)).toHaveCount(0);
  await reader.getByRole("button", { name: /^Slide 1 of 3/ }).tap();
  const list = page.getByRole("dialog", { name: "Slides" });
  const all = small(list);
  await expect(list.getByText("Hold a slide to move it")).toBeVisible();
  await settle(page);
  const finger = await context.newCDPSession(page);
  const touch = (type: string, at?: readonly [number, number]) =>
    finger.send("Input.dispatchTouchEvent", {
      type: type as "touchStart",
      touchPoints: at ? [{ x: at[0], y: at[1] }] : [],
    });
  const [from, to] = [await middle(all.nth(0)), await middle(all.nth(1))];
  await touch("touchStart", from);
  await expect(list.locator("li[data-pulled]")).toHaveCount(1);
  // However long it's held.
  await page.waitForTimeout(600);
  for (const part of [0.3, 0.7, 1.1])
    await touch("touchMove", [
      from[0] + (to[0] - from[0]) * part,
      from[1] + (to[1] - from[1]) * part,
    ]);
  await expect(list.locator(".slide-seam")).toHaveCount(1);
  await touch("touchEnd");
  await expect(all.nth(1)).toHaveAccessibleName("Slide 2: Who waters when");
  expect(await order(reader)).toBe("1 0 2");
  // Held and let go, it's asked what to do with it.
  await touch("touchStart", await middle(all.nth(2)));
  await expect(list.locator("li[data-pulled]")).toHaveCount(1);
  await touch("touchEnd");
  const menu = page.getByRole("menu", { name: "Slide 3" });
  await expect(menu.getByRole("menuitem")).toHaveCount(5);
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  // The list stays open for the next one. A tap goes there, and closes it.
  await all.nth(2).tap();
  await expect(list).toHaveCount(0);
  await expect(tool(reader, "Insert")).toBeVisible();
  await expect(
    reader.getByRole("button", { name: /^Slide 3 of 3/ }),
  ).toBeVisible();
  const told = await saved(reader, request, ref);
  expect(words(told[1]!.shapes.at(-2)!)).toBe("Who waters when");
  await context.close();
});

for (const colorScheme of ["light", "dark"] as const)
  test(`the small slides can be read and used by everybody in ${colorScheme}`, async ({
    page,
    request,
  }) => {
    await page.emulateMedia({ colorScheme });
    const { reader } = await open(page, request, season);
    await expect(small(strip(reader))).toHaveCount(3);
    await settle(page);
    const { violations } = await new AxeBuilder({ page })
      .include("[data-slot=reader]")
      .analyze();
    expect(violations).toEqual([]);
  });
