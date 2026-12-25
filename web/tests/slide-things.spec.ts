import AxeBuilder from "@axe-core/playwright";
import {
  test,
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { drawn, emptied, give, open, phone, tool } from "./document";
import { settle } from "./helpers";

// What stands on slides: chosen, pulled, turned, laid over each other, copied, put there and taken
// away. It's on the slide at once, and in the file once it's saved. An invented plan of a garden
// co-op: two boxes with a line between them, an arrow, two pots that are one, and a picture.

test.beforeEach(({ request }) => emptied(request));

const beds = { name: "beds.pptx" };
type Place = { x: number; y: number; w: number; h: number; rotate: number };
type Shape = Place & {
  type: string;
  thing?: string;
  alt?: string;
  start?: string;
  end?: string;
  image?: string;
  paragraphs?: { size: number; runs: { text: string; b?: boolean }[] }[];
};
type Slide = { shapes: Shape[]; things: { id: string; box?: Place }[] };

const on = (reader: Locator, slide = 1) =>
  reader.locator(`.slide:nth-child(${slide}) .slide-surface > [data-thing]`);
const thing = (reader: Locator, text: string) =>
  reader.locator(".slide-surface > [data-thing]", { hasText: text }).first();
const frame = (reader: Locator) => reader.locator(".thing-frame");
const grips = (reader: Locator, kind = "corner") =>
  frame(reader).locator(`> [data-grip="${kind}"]`);
const card = (page: Page) => page.locator(".thing-card");
/** Where something is on its slide: x, y, width, height and its turn. */
const box = async (one: Locator) =>
  (await one.getAttribute("data-box"))!.split(" ").map(Number);

/** What the file has once it's saved. */
async function saved(reader: Locator, request: APIRequestContext, ref: string) {
  await expect(reader.locator(".reader-status")).toHaveText("Saved", {
    timeout: 10_000,
  });
  const got = await request.get("/api/files/model", { params: { ref } });
  return (await got.json()).slides as Slide[];
}
const words = ({ paragraphs = [] }: Shape) =>
  paragraphs.map(({ runs }) => runs.map((run) => run.text).join("")).join("|");
const place = ({ x, y, w, h }: Place) => [x, y, w, h];

/** Where the middle of something is on the screen. */
async function middle(one: Locator) {
  const { x, y, width, height } = (await one.boundingBox())!;
  return [x + width / 2, y + height / 2] as const;
}
/** Pulls from one place of the screen to another with the mouse. `held` is what's done before it's
 * let go. */
async function pull(
  page: Page,
  [x, y]: readonly [number, number],
  [right, down]: readonly [number, number],
  held?: () => Promise<void>,
) {
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + right / 2, y + down / 2);
  await page.mouse.move(x + right, y + down);
  await held?.();
  await page.mouse.up();
}
/** Chooses something as a whole: a text box by Escape, from its words. */
async function choose(page: Page, one: Locator) {
  await page.mouse.click(...(await middle(one)));
  const own = page.locator(".thing-frame");
  if (!(await own.getAttribute("data-whole")))
    await page.keyboard.press("Escape");
  await expect(own).toHaveAttribute("data-whole", "true");
  await expect(own).toBeFocused();
}
/** How large a point of a slide is on the screen. */
const each = async (reader: Locator) => {
  const { width } = (await reader
    .locator(".slide-surface")
    .first()
    .boundingBox())!;
  return width / 960;
};

test("a text box is put on a slide, written in, and moved with the keys @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const { keyboard } = page;
  await tool(reader, "Insert").click();
  await page.getByRole("button", { name: "Text box" }).click();
  await expect(on(reader).last().locator(".slide-text")).toBeFocused();
  await keyboard.type("Bring gloves");
  await keyboard.press("Enter");
  await keyboard.type("- a hat");
  const fresh = thing(reader, "Bring gloves");
  // It's as high as its words, and is moved by its edges while it's typed into.
  const [x, y, , h] = await box(fresh);
  expect(h).toBeCloseTo(50.4, 0);
  await expect(frame(reader)).not.toHaveAttribute("data-whole", "true");
  await keyboard.press("Escape");
  await expect(frame(reader)).toBeFocused();
  await expect(frame(reader)).toHaveAccessibleName(
    "Text box: Bring glovesa hat",
  );
  await keyboard.press("ArrowRight");
  await keyboard.press("ArrowRight");
  await keyboard.press("ControlOrMeta+ArrowDown");
  expect((await box(fresh)).slice(0, 2)).toEqual([x! + 12, y! + 1]);

  // What the tools do is done to all of its words.
  await tool(reader, "Bold").click();
  await expect(fresh.locator("b")).toHaveCount(2);
  await expect(frame(reader)).toHaveAttribute("data-whole", "true");
  await keyboard.press("Enter");
  await expect(fresh.locator(".slide-text")).toBeFocused();
  await keyboard.press("ArrowRight");
  await keyboard.type(" and tea");

  const [slide] = await saved(reader, request, ref);
  const last = slide!.shapes.at(-1)!;
  expect(words(last)).toBe("Bring gloves|a hat and tea");
  expect(place(last)).toEqual([x! + 12, y! + 1, 384, 50.4]);
  expect(last.paragraphs![0]!.runs[0]!.b).toBe(true);

  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  await expect(fresh).toHaveCount(0);
  await expect(frame(reader)).toHaveCount(0);
});

test("a new text box that nothing was written in is gone again", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, beds);
  const before = await on(reader).count();
  await tool(reader, "Insert").click();
  await page.getByRole("button", { name: "Text box" }).click();
  await expect(on(reader)).toHaveCount(before + 1);
  await thing(reader, "Ask Avery").locator("p").click();
  await expect(on(reader)).toHaveCount(before);
});

test("something is pulled where it belongs, and the line between goes along", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const sort = thing(reader, "Sort the seeds");
  const line = reader.locator('.slide-surface > [data-kind="line"]');
  const point = await each(reader);
  const { x, y, width, height } = (await sort.boundingBox())!;
  // Beside its words it's the box that's pulled, at once.
  const beside = [x + width - 12, y + height - 12] as const;
  await pull(page, beside, [30 * point, 292 * point], async () => {
    await expect(card(page)).toHaveCount(0);
    expect(await box(sort)).toEqual([102, 400, 180, 72, 0]);
    expect(await box(line)).toEqual([282, 144, 150, 292, 0]);
    await expect(line).toHaveAttribute("data-flip", "v");
  });
  await expect(card(page)).toBeVisible();

  // Near to being in line with the other one, it is, and one sees with what.
  const under = [beside[0], beside[1] + 292 * point] as const;
  await pull(page, under, [0, -289 * point], async () => {
    await expect(reader.locator(".thing-line").first()).toBeVisible();
  });
  expect(await box(sort)).toEqual([102, 108, 180, 72, 0]);
  await expect(reader.locator(".thing-line")).toHaveCount(0);

  // With Escape it's as if it hadn't been pulled.
  await pull(page, beside, [80, 80], () => page.keyboard.press("Escape"));
  expect(await box(sort)).toEqual([102, 108, 180, 72, 0]);
  await expect(line).not.toHaveAttribute("data-flip", /./);

  const [slide] = await saved(reader, request, ref);
  const [, box_, , held] = slide!.shapes;
  expect(place(box_!)).toEqual([102, 108, 180, 72]);
  expect([...place(held!), held!.start]).toEqual([282, 144, 150, 0, "s0o3"]);
  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  expect(await box(sort)).toEqual([72, 108, 180, 72, 0]);
  expect(await box(line)).toEqual([252, 144, 180, 0, 0]);
});

test("it's made larger by its sides and corners, and turned", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const point = await each(reader);
  const arrow = on(reader).nth(4);
  await page.mouse.click(...(await middle(arrow)));
  await expect(frame(reader)).toHaveAccessibleName("Shape");
  const head = async () => (await arrow.locator("path").getAttribute("d"))!;
  const drawnFirst = await head();
  await pull(
    page,
    await middle(grips(reader, "y").first()),
    [72 * point, 0],
    async () => {
      await expect(reader.locator(".thing-size")).toHaveText("3.0 × 1.0 in");
    },
  );
  expect(await box(arrow)).toEqual([72, 252, 216, 72, 0]);
  // The head of the arrow isn't longer for that: the server says how it looks.
  const tip = /L?180 0/;
  await expect.poll(head).toMatch(tip);
  expect(drawnFirst).not.toMatch(tip);

  // A picture stays as wide for its height as it was, and only has corners.
  const gate = on(reader).nth(6);
  await page.mouse.click(...(await middle(gate)));
  await expect(grips(reader)).toHaveCount(4);
  await expect(grips(reader, "y")).toHaveCount(0);
  await pull(page, await middle(grips(reader).nth(2)), [
    -60 * point,
    -10 * point,
  ]);
  const [, , w, h] = await box(gate);
  expect(w! / h!).toBeCloseTo(2, 2);
  expect(w!).toBeLessThan(140);

  await pull(page, await middle(grips(reader, "turn")), [-400, -60]);
  const turn = (await box(gate))[4]!;
  expect(turn).toBeGreaterThan(20);
  await page.keyboard.press("Alt+ArrowRight");
  expect((await box(gate))[4]).toBe(turn + 15);

  const [slide] = await saved(reader, request, ref);
  expect(place(slide!.shapes[4]!)).toEqual([72, 252, 216, 72]);
  const image = slide!.shapes.find((one) => one.type === "picture")!;
  expect(image.rotate).toBe(turn + 15);
});

test("two that are one go together, and a line is pulled by its ends", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const point = await each(reader);
  const pots = reader.locator(".slide-group");
  const first = pots.locator(".slide-shape").first();
  await page.mouse.click(...(await middle(first)));
  await expect(frame(reader)).toHaveAccessibleName("Group");
  await page.keyboard.press("Shift+ArrowRight");
  expect(await box(pots)).toEqual([360, 252, 222, 74, 0]);
  await pull(page, await middle(first), [0, 40 * point]);
  const now = await box(pots);
  expect(now[1]).toBeGreaterThan(285);

  const line = reader.locator('.slide-surface > [data-kind="line"]');
  const at = (await line.boundingBox())!;
  await page.mouse.click(at.x + at.width / 2, at.y);
  await expect(frame(reader)).toHaveAccessibleName("Line");
  await expect(grips(reader)).toHaveCount(2);
  // Its end lets go of the box it held on to.
  await pull(page, await middle(grips(reader).nth(1)), [
    -40 * point,
    100 * point,
  ]);
  const [slide] = await saved(reader, request, ref);
  const held = slide!.shapes.find((one) => one.type === "line")!;
  expect(held.start).toBe("s0o3");
  expect(held.end).toBeUndefined();
  expect(held.h).toBeGreaterThan(90);
  expect(place(slide!.things[0]!.box!)).toEqual(now.slice(0, 4));
});

test("a picture is pasted, described, laid under the others, copied and deleted", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  await thing(reader, "Sow in trays").locator("p").click();
  await give(page, await drawn(page, 400, 200, "rows.png"));
  const all = on(reader);
  await expect(all).toHaveCount(9);
  const rows = all.nth(8);
  expect(await box(rows)).toEqual([330, 195, 300, 150, 0]);
  await expect(frame(reader)).toHaveAccessibleName("Picture");

  await card(page).getByRole("button", { name: "Describe it" }).click();
  await page.keyboard.type("Beans in rows");
  await page.keyboard.press("Enter");
  await expect(frame(reader)).toHaveAccessibleName("Picture: Beans in rows");
  await expect(frame(reader)).toBeFocused();

  await card(page).getByRole("button", { name: "Send backward" }).click();
  // Past the pots, that it lay over.
  const name = (await reader
    .locator("[data-chosen]")
    .getAttribute("data-thing"))!;
  const order = () =>
    all.evaluateAll((some) =>
      some.map((one) => (one as HTMLElement).dataset.thing),
    );
  expect((await order()).indexOf(name)).toBe(5);
  await page.keyboard.press("ControlOrMeta+Shift+[");
  expect((await order())[0]).toBe(name);

  await page.keyboard.press("ControlOrMeta+d");
  await expect(all).toHaveCount(10);
  expect((await box(all.nth(9))).slice(0, 2)).toEqual([348, 213]);
  await page.keyboard.press("Delete");
  await expect(all).toHaveCount(9);
  await expect(frame(reader)).toHaveCount(0);

  const [slide] = await saved(reader, request, ref);
  const own = slide!.shapes.filter((one) => one.thing);
  expect(own[0]).toMatchObject({ type: "picture", alt: "Beans in rows" });
  expect(own).toHaveLength(10); // Two of them are a group.
  const image = await request.get("/api/files/picture", {
    params: { ref, name: own[0]!.image! },
  });
  expect(image.ok()).toBe(true);
});

test("a picture takes the place that nothing is in yet, or is dropped somewhere", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  const second = on(reader, 2);
  await second.nth(1).scrollIntoViewIfNeeded();
  await second.first().locator("p").click();
  await tool(reader, "Insert").click();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Picture", exact: true }).click();
  await (await chooser).setFiles(await drawn(page, 400, 200, "rows.png"));
  // As large as there's room, in its middle.
  await expect(second).toHaveCount(2);
  expect(await box(second.nth(1))).toEqual([72, 144, 432, 216, 0]);

  const surface = (await reader
    .locator(".slide-surface")
    .nth(1)
    .boundingBox())!;
  const point = await each(reader);
  await give(page, await drawn(page, 96, 96, "pot.png"), {
    x: surface.x + 700 * point,
    y: surface.y + 200 * point,
  });
  await expect(second).toHaveCount(3);
  // Where it was let go, but for a part of a pixel.
  const [x, y] = await box(second.nth(2));
  expect(Math.abs(x! - 664)).toBeLessThan(2);
  expect(Math.abs(y! - 164)).toBeLessThan(2);
  const [, slide] = await saved(reader, request, ref);
  expect(slide!.shapes.map(({ type }) => type)).toEqual([
    ...["text", "picture", "picture"],
  ]);
});

test("a copy goes its own way, from the words on", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, beds);
  await choose(page, thing(reader, "Ask Avery"));
  await card(page).getByRole("button", { name: "Duplicate" }).click();
  await expect(on(reader)).toHaveCount(9);
  await card(page).getByRole("button", { name: "Edit its text" }).click();
  await page.keyboard.type("Ask Blake");
  const [slide] = await saved(reader, request, ref);
  const [one, other] = slide!.shapes.slice(-2);
  expect([words(one!), words(other!)]).toEqual(["Ask Avery", "Ask Blake"]);
  expect(other!.x - one!.x).toBe(18);
  // Alt and a pull is another one as well.
  const point = await each(reader);
  const blake = thing(reader, "Ask Blake");
  await choose(page, blake);
  await page.keyboard.down("Alt");
  await pull(page, await middle(blake), [0, 90 * point]);
  await page.keyboard.up("Alt");
  await expect(on(reader)).toHaveCount(10);
});

test("a table is taken by its edge, and typed into by its cells", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { name: "talk.pptx" });
  const table = reader.locator('.slide-surface > [data-kind="table"]');
  const point = await each(reader);
  await table.locator("p", { hasText: "Avery" }).click();
  await page.keyboard.type("Drew and ");
  await expect(frame(reader)).not.toHaveAttribute("data-whole", "true");
  const { x, y } = (await table.boundingBox())!;
  await pull(page, [x + 60, y], [100 * point, -20 * point]);
  await expect(frame(reader)).toHaveAttribute("data-whole", "true");
  const [left, top, , high] = await box(table);
  expect(left).toBeGreaterThan(150);
  // It's only made wider: its rows are as high as their words.
  await expect(grips(reader)).toHaveCount(0);
  await expect(grips(reader, "turn")).toHaveCount(0);
  await pull(page, await middle(grips(reader, "y").first()), [-100 * point, 0]);
  const wide = (await box(table))[2]!;
  expect(wide).toBeLessThan(560);
  const [slide] = await saved(reader, request, ref);
  const held = slide!.shapes.find((one) => one.type === "table")!;
  expect(place(held).map(Math.round)).toEqual(
    [left, top, wide, high].map((one) => Math.round(one!)),
  );
});

test("on a phone something is chosen with a tap and pulled with a finger", async ({
  browser,
  request,
}) => {
  const context = await browser.newContext({
    ...{ viewport: phone, hasTouch: true, isMobile: true },
  });
  const page = await context.newPage();
  const { reader, ref } = await open(page, request, { ...beds, size: phone });
  const point = await each(reader);
  const finger = await context.newCDPSession(page);
  const touch = (type: string, at?: readonly [number, number]) =>
    finger.send("Input.dispatchTouchEvent", {
      type: type as "touchStart",
      touchPoints: at ? [{ x: at[0], y: at[1] }] : [],
    });
  const drag = async (
    [x, y]: readonly [number, number],
    [right, down]: readonly [number, number],
  ) => {
    await touch("touchStart", [x, y]);
    for (const part of [0.3, 0.6, 1])
      await touch("touchMove", [x + right * part, y + down * part]);
    await touch("touchEnd");
  };

  const gate = on(reader).nth(6);
  await page.touchscreen.tap(...(await middle(gate)));
  await expect(frame(reader)).toHaveAccessibleName("Picture: The gate");
  await expect(card(page)).toBeVisible();
  await drag(await middle(gate), [-60, 80]);
  const [x, y] = await box(gate);
  expect(x).toBeLessThan(684 - 50 / point);
  expect(y).toBeGreaterThan(108 + 60 / point);

  // While it's typed into, a box has something to take it by.
  const note = thing(reader, "Ask Avery");
  await note.locator("p").tap();
  await expect(note.locator(".slide-text")).toBeFocused();
  await expect(grips(reader)).toHaveCount(0);
  await drag(await middle(grips(reader, "move")), [-40, 20]);
  await expect(frame(reader)).toHaveAttribute("data-whole", "true");
  expect((await box(note))[0]).toBeLessThan(684);

  await tool(reader, "Insert").tap();
  await page.getByRole("button", { name: "Text box" }).tap();
  await page.keyboard.type("Hello");
  await expect(thing(reader, "Hello")).toBeVisible();
  const [slide] = await saved(reader, request, ref);
  expect(words(slide!.shapes.at(-1)!)).toBe("Hello");
  await context.close();
});

for (const colorScheme of ["light", "dark"] as const)
  test(`what's chosen can be worked with by everybody, ${colorScheme}`, async ({
    page,
    request,
  }) => {
    await page.emulateMedia({ colorScheme });
    const { reader } = await open(page, request, beds);
    await page.mouse.click(...(await middle(on(reader).nth(6))));
    await expect(card(page)).toBeVisible();
    await settle(page);
    const { violations } = await new AxeBuilder({ page })
      .include("[data-slot=reader]")
      .include(".thing-card")
      .analyze();
    expect(violations).toEqual([]);
    // Tab goes from one thing to the next, and another key to what can be done to it.
    await page.keyboard.press("Tab");
    await expect(frame(reader)).toHaveAccessibleName("Text box: Ask Avery");
    await page.keyboard.press("Shift+F10");
    await expect(
      card(page).getByRole("button", { name: "Edit its text" }),
    ).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(frame(reader)).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(frame(reader)).toHaveCount(0);
  });
