import {
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";

/** What the tests of slides share: how what stands on them is found, chosen and pulled, and what the
 * file has of it. */

export type Place = {
  x: number;
  y: number;
  w: number;
  h: number;
  rotate: number;
};
export type Shape = Place & {
  type: string;
  thing?: string;
  alt?: string;
  start?: string;
  end?: string;
  image?: string;
  cut?: number[];
  paragraphs?: {
    size: number;
    runs: { text: string; b?: boolean; link?: string }[];
  }[];
};
export type Slide = { shapes: Shape[]; things: { id: string; box?: Place }[] };

export const slides = (reader: Locator) =>
  reader.locator(".slides-deck > .slide");
export const on = (reader: Locator, slide = 1) =>
  reader.locator(`.slide:nth-child(${slide}) .slide-surface > [data-thing]`);
export const thing = (reader: Locator, text: string) =>
  reader.locator(".slide-surface > [data-thing]", { hasText: text }).first();
export const frame = (reader: Locator) => reader.locator(".thing-frame");
export const grips = (reader: Locator, kind = "corner") =>
  frame(reader).locator(`> [data-grip="${kind}"]`);
export const card = (page: Page) => page.locator(".thing-card");
/** Where something is on its slide: x, y, width, height and its turn. */
export const box = async (one: Locator) =>
  (await one.getAttribute("data-box"))!.split(" ").map(Number);

/** What the file has once it's saved. */
export async function saved(
  reader: Locator,
  request: APIRequestContext,
  ref: string,
) {
  await expect(reader.locator(".reader-status")).toHaveText("Saved", {
    timeout: 10_000,
  });
  const got = await request.get("/api/files/model", { params: { ref } });
  return (await got.json()).slides as Slide[];
}
export const words = ({ paragraphs = [] }: Shape) =>
  paragraphs.map(({ runs }) => runs.map((run) => run.text).join("")).join("|");
export const place = ({ x, y, w, h }: Place) => [x, y, w, h];

/** Where the middle of something is on the screen. */
export async function middle(one: Locator) {
  const { x, y, width, height } = (await one.boundingBox())!;
  return [x + width / 2, y + height / 2] as const;
}
/** Pulls from one place of the screen to another with the mouse. `held` is what's done before it's
 * let go. */
export async function pull(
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
export async function choose(page: Page, one: Locator) {
  await page.mouse.click(...(await middle(one)));
  const own = page.locator(".thing-frame");
  if (!(await own.getAttribute("data-whole")))
    await page.keyboard.press("Escape");
  await expect(own).toHaveAttribute("data-whole", "true");
  await expect(own).toBeFocused();
}
/** How large a point of a slide is on the screen. */
export const each = async (reader: Locator) => {
  const { width } = (await reader
    .locator(".slide-surface")
    .first()
    .boundingBox())!;
  return width / 960;
};
