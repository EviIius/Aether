import { test, expect, type Locator, type Page } from "@playwright/test";
import { emptied, open, phone, saved, tool, words } from "./document";

// What's put into a document between its paragraphs: the end of a page, and a line across it.

test.beforeEach(({ request }) => emptied(request));

type Block = {
  type: string;
  runs: { text?: string }[];
  lines?: Record<string, unknown>;
};
const say = ({ runs = [] }: Block) =>
  runs.map((run) => run.text ?? "").join("");

/** Puts something in where the caret is. */
async function insert(page: Page, reader: Locator, what: string) {
  await tool(reader, "Insert").click();
  const menu = page.getByRole("list", { name: "Insert" });
  await menu.getByRole("button", { name: what, exact: true }).click();
  await expect(menu).toHaveCount(0);
}
const sheets = (reader: Locator) => reader.locator(".word-sheet");

test("a page ends where it's asked to, and Backspace takes that back @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const heading = words(reader, "After it");
  await heading.click();
  await page.keyboard.press("Home");
  await insert(page, reader, "Page break");
  await expect(sheets(reader)).toHaveCount(2);
  const below = async (one: Locator) =>
    (await one.boundingBox())!.y >
    (await sheets(reader).last().boundingBox())!.y;
  expect(await below(heading)).toBe(true);
  expect(await below(words(reader, "Then wait"))).toBe(false);
  // What it stands in is no heading, and the caret is still where the page begins.
  let blocks = await saved<Block>(reader, request, ref);
  const at = blocks.findIndex((block) => say(block) === "\f");
  expect(blocks[at]).not.toHaveProperty("heading", 1);
  expect(say(blocks[at + 1]!)).toBe("After it");
  await page.keyboard.press("Backspace");
  await expect(sheets(reader)).toHaveCount(1);
  await expect(heading).toHaveAttribute("data-heading", "1");

  // With the keys, in the middle of some words: they're parted there.
  await words(reader, "Then wait").click();
  await page.keyboard.press("Home");
  for (let at = 0; at < 9; at++) await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ControlOrMeta+Enter");
  await page.keyboard.type("only");
  await expect(sheets(reader)).toHaveCount(2);
  blocks = await saved(reader, request, ref);
  expect(blocks.map(say)).toEqual(
    expect.arrayContaining(["Then wait\f", "only two weeks."]),
  );
  // One by itself stays when there's something typed before it.
  await words(reader, "only two weeks.").click();
  await page.keyboard.press("Home");
  await page.keyboard.press("ControlOrMeta+Enter");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.type("Turn over");
  await expect(sheets(reader)).toHaveCount(3);
  blocks = await saved(reader, request, ref);
  expect(blocks.map(say)).toEqual(
    expect.arrayContaining(["Then wait\f", "Turn over\f", "only two weeks."]),
  );
  for (let times = 0; times < 2; times++) await tool(reader, "Undo").click();
  await expect(sheets(reader)).toHaveCount(2);
  // Delete takes it out from before it.
  await words(reader, "Then wait").click();
  await page.keyboard.press("End");
  await page.keyboard.press("Delete");
  await expect(sheets(reader)).toHaveCount(1);
  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  await expect(words(reader, "Then wait")).toHaveText("Then wait two weeks.");
  await expect(sheets(reader)).toHaveCount(1);
});

test("a line goes across the page, chosen or typed", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  await words(reader, "Sow indoors").click();
  await page.keyboard.press("End");
  await insert(page, reader, "Line");
  await page.keyboard.type("Under it");
  await page.keyboard.press("Enter");
  // Three hyphens and Enter are one, too, and one undo gives them back.
  await page.keyboard.type("---");
  await page.keyboard.press("Enter");
  const typed = reader.locator(".word-run p", { hasText: "---" });
  await expect(typed).toHaveCount(0);
  await tool(reader, "Undo").click();
  await expect(typed).toHaveCount(1);
  await tool(reader, "Redo").click();
  await expect(typed).toHaveCount(0);
  await page.keyboard.type("And under that");
  const blocks = await saved<Block>(reader, request, ref);
  const from = blocks.findIndex((block) => /^Sow indoors/.test(say(block)));
  const line = { bottom: { w: 0.75, color: "#A6A6A6", space: 1 } };
  expect(
    blocks.slice(from + 1, from + 6).map((one) => one.lines ?? say(one)),
  ).toEqual([line, "Under it", line, "And under that", "Fill the trays"]);
});

test("on a phone the text says where a page ends", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, { size: phone });
  await words(reader, "Then wait").click();
  await page.keyboard.press("End");
  await tool(reader, "Insert").click();
  const panel = reader.getByRole("region", { name: "Insert" });
  await panel.getByRole("button", { name: "Page break" }).click();
  await expect(panel).toHaveCount(0);
  await page.keyboard.type("Then plant.");
  const sign = reader.locator('[data-break="page"]');
  await expect(sign).toBeVisible();
  const [above, own, under] = await Promise.all(
    [words(reader, "Then wait"), sign, words(reader, "Then plant.")].map(
      (one) => one.boundingBox(),
    ),
  );
  expect(own!.y).toBeGreaterThan(above!.y + 10);
  expect(under!.y).toBeGreaterThan(own!.y + own!.height);
});
