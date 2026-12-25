import AxeBuilder from "@axe-core/playwright";
import {
  test,
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { emptied, open, phone, tool } from "./document";
import { settle } from "./helpers";

// The tools over a deck: lists and their levels, the side paragraphs stand at, how letters look,
// and links. What they do is on the slide at once, and in the file once it's saved. An invented talk
// at a garden co-op.

test.beforeEach(({ request }) => emptied(request));

type Run = { text: string } & Record<string, unknown>;
type Paragraph = { runs: Run[] } & Record<string, unknown>;
type Box = { paragraphs?: Paragraph[]; rows?: { cells: Box[] }[] };

const talk = { name: "talk.pptx" };
const said = (reader: Locator, text: string | RegExp) =>
  reader.locator(".slide p", { hasText: text }).first();
const words = ({ runs }: Paragraph) => runs.map((run) => run.text).join("");

/** The paragraphs of all slides, as the file has them once it's saved. */
async function saved(reader: Locator, request: APIRequestContext, ref: string) {
  await expect(reader.locator(".reader-status")).toHaveText("Saved", {
    timeout: 10_000,
  });
  const got = await request.get("/api/files/model", { params: { ref } });
  const { slides } = (await got.json()) as { slides: { shapes: Box[] }[] };
  const inside = ({ paragraphs = [], rows = [] }: Box): Paragraph[] => [
    ...paragraphs,
    ...rows.flatMap(({ cells }) => cells.flatMap(inside)),
  ];
  return slides.flatMap(({ shapes }) => shapes.flatMap(inside));
}
const find = (all: Paragraph[], text: string) =>
  all.find((one) => words(one).includes(text))!;

/** Puts the caret at an end of a paragraph. */
async function goTo(page: Page, p: Locator, end: "Home" | "End") {
  await p.click();
  await page.keyboard.press(end);
}

test("words on a slide become a list, and its items go in and out @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, talk);
  const { keyboard } = page;
  const dots = tool(reader, "Bulleted list");
  const gloves = said(reader, "Bring gloves");
  await goTo(page, gloves, "End");
  await expect(dots).toHaveAttribute("aria-pressed", "false");
  await dots.click();
  await expect(gloves).toHaveAttribute("data-bullet", "•");
  await expect(dots).toHaveAttribute("aria-pressed", "true");
  await keyboard.press("Enter");
  await keyboard.type("A hat");
  await keyboard.press("Home");
  await keyboard.press("Tab");
  await expect(said(reader, "A hat")).toHaveAttribute("data-level", "1");

  // The deck's own points know what each level looks like: letters are smaller further in.
  const beans = said(reader, "Sow the beans");
  await goTo(page, beans, "Home");
  await keyboard.press("Tab");
  await expect(beans).toHaveCSS("font-size", /^32px$/);
  await tool(reader, "Numbered list").click();
  await expect(beans).toHaveAttribute("data-bullet", "1.");
  const pot = said(reader, "Two seeds");
  await goTo(page, pot, "Home");
  await tool(reader, "Numbered list").click();
  await expect(pot).toHaveAttribute("data-bullet", "2.");
  await keyboard.press("Shift+Tab");
  // One that's further out counts by itself.
  await expect(pot).toHaveAttribute("data-bullet", "1.");
  await expect(pot).toHaveCSS("font-size", /^37\.3/);

  const all = await saved(reader, request, ref);
  const told = (text: string) => {
    const { bullet, level, size, left, indent } = find(all, text);
    return [bullet, level, size, left, indent];
  };
  expect(told("Bring gloves")).toEqual(["•", 0, 24, 27, -27]);
  expect(told("A hat")).toEqual(["•", 1, 24, 63, -27]);
  expect(told("Sow the beans")).toEqual(["1.", 1, 24, 63, -36]);
  expect(told("Two seeds")).toEqual(["1.", 0, 28, 36, -36]);
});

test("a list ends where nothing is typed, and at the start of a line", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, talk);
  const { keyboard } = page;
  const water = said(reader, "Water them");
  await goTo(page, water, "End");
  await keyboard.press("Enter");
  await keyboard.press("Enter");
  await keyboard.type("No sign here");
  const plain = said(reader, "No sign here");
  await expect(plain).not.toHaveAttribute("data-bullet", /./);
  // First the sign goes, then how far in it is, and then it's of the line before.
  await goTo(page, water, "Home");
  await keyboard.press("Backspace");
  await expect(water).not.toHaveAttribute("data-bullet", /./);
  await expect(water).toHaveCSS("padding-left", "36px");
  await keyboard.press("Backspace");
  await expect(water).toHaveCSS("padding-left", "0px");
  await keyboard.press("Backspace");
  await expect(said(reader, "Two seeds")).toHaveText(
    "Two seeds to a potWater them early in the day",
  );
  const all = await saved(reader, request, ref);
  expect(find(all, "No sign here")).toMatchObject({ bullet: "", left: 0 });
  expect(find(all, "Two seeds").runs.map((run) => run.b)).toEqual([
    ...[undefined, undefined, true, undefined],
  ]);

  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  await expect(water).toHaveText("Water them early in the day");
  await expect(water).toHaveAttribute("data-bullet", "•");
  await expect(plain).toHaveCount(0);
});

test("a sign and a space begin a list, as in a document", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, talk);
  const ask = said(reader, "Ask at the");
  await goTo(page, ask, "Home");
  await page.keyboard.type("1. ");
  await expect(ask).toHaveAttribute("data-bullet", "1.");
  await expect(ask).toHaveText("Ask at the shed.");
  await tool(reader, "Undo").click();
  await expect(ask).toHaveText("1. Ask at the shed.");
  await expect(ask).not.toHaveAttribute("data-bullet", /./);
});

test("letters have the look they're given, and the colors are the deck's own", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, talk);
  await said(reader, "Water them").locator("b").dblclick();
  await expect(tool(reader, "Bold")).toHaveAttribute("aria-pressed", "true");
  await tool(reader, "Letters").click();
  const menu = page.getByRole("dialog", { name: "Letters" });
  await expect(menu.locator("output")).toHaveText("28");
  await menu.getByRole("button", { name: "Larger letters" }).click();
  await expect(menu.locator("output")).toHaveText("32");
  await menu.getByRole("button", { name: "Strikethrough" }).click();
  const colors = menu.getByRole("group", { name: "Color" });
  await colors.getByRole("button", { name: "Accent 2" }).click();
  await menu.getByRole("button", { name: /^Font/ }).click();
  // The deck's own fonts are first.
  const list = menu.getByRole("list", { name: "Fonts" });
  await expect(list.getByRole("button").nth(0)).toHaveText("Calibri");
  await expect(list.getByRole("button").nth(1)).toHaveText("Georgia");
  await list.getByRole("button", { name: "Verdana" }).click();
  await page.keyboard.press("Escape");
  await tool(reader, "Paragraph").click();
  await page.getByRole("button", { name: "Center" }).click();
  await page.getByRole("button", { name: "1.5", exact: true }).click();
  await page.keyboard.press("Escape");
  await expect(said(reader, "Water them")).toHaveCSS("text-align", "center");

  const water = find(await saved(reader, request, ref), "Water them");
  expect(water).toMatchObject({ align: "center", line: 1.5, size: 32 });
  expect(water.runs[1]).toMatchObject({
    ...{ text: "early", b: true, s: true, size: 32 },
    ...{ color: "#ED7D31", font: "Verdana" },
  });

  // With nothing selected it's for what's typed next, and plain again takes all of it back.
  await goTo(page, said(reader, "Two seeds"), "End");
  await tool(reader, "Letters").click();
  await colors.getByRole("button", { name: "Accent 1" }).click();
  await page.keyboard.press("Escape");
  await page.keyboard.type(", or three");
  await said(reader, "Water them").locator("b").dblclick();
  await page.keyboard.press("ControlOrMeta+\\");
  const all = await saved(reader, request, ref);
  expect(find(all, "Two seeds").runs).toEqual([
    { text: "Two seeds to a pot" },
    { text: ", or three", color: "#4472C4" },
  ]);
  expect(find(all, "Water them").runs.every((run) => !run.b && !run.size)).toBe(
    true,
  );
});

test("words on a slide are made a link, and a link is gone to", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, talk);
  const box = page.getByRole("dialog", { name: "Link" });
  const address = box.getByRole("textbox", { name: "Address" });
  await said(reader, "Sow the beans").dblclick({ position: { x: 45, y: 12 } });
  expect(await page.evaluate(() => getSelection()!.toString())).toBe("Sow");
  await tool(reader, "Insert").click();
  await page.getByRole("button", { name: "Link" }).click();
  await expect(address).toBeFocused();
  await address.fill("larch.example/beans");
  await page.keyboard.press("Enter");
  await expect(box).toHaveCount(0);
  const beans = said(reader, "Sow the beans").getByRole("link");
  await expect(beans).toHaveText("Sow");

  await said(reader, "Ask at the").getByRole("link").click();
  await expect(box.getByRole("link")).toHaveText("larch.example/shed");
  await box.getByRole("button", { name: "Remove the link" }).click();
  await expect(said(reader, "Ask at the").getByRole("link")).toHaveCount(0);
  const all = await saved(reader, request, ref);
  expect(find(all, "Sow the beans").runs[0]).toMatchObject({
    ...{ text: "Sow", link: "https://larch.example/beans", color: "#0563C1" },
  });
  const ask = find(all, "Ask at the shed.");
  expect(ask.runs.some((run) => run.link || run.color)).toBe(false);

  // An address that's typed is one, too.
  await goTo(page, said(reader, "Bring gloves"), "End");
  await page.keyboard.type(" from www.larch.example ");
  await expect(said(reader, "Bring gloves").getByRole("link")).toHaveText(
    "www.larch.example",
  );
});

test("Tab goes from cell to cell, and a held Enter from box to box", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, talk);
  const { keyboard } = page;
  await said(reader, "Casey").click();
  await keyboard.press("Tab");
  await keyboard.type("Drew");
  await keyboard.press("Shift+Tab");
  // All of a cell is selected then: it's typed over.
  await keyboard.type("Blake");
  await said(reader, "Spring at").click();
  await keyboard.press("ControlOrMeta+Enter");
  await keyboard.type("Beans");
  const all = (await saved(reader, request, ref)).map(words);
  expect(all).toContain("Drew");
  expect(all).not.toContain("Casey");
  expect(all.slice(0, 3)).toEqual([
    ...["Spring at the co-op", "Beans", "Bring gloves"],
  ]);
});

test("several lines that are pasted are as many paragraphs", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, talk);
  await goTo(page, said(reader, "Two seeds"), "End");
  await page.evaluate(() => {
    const data = new DataTransfer();
    data.setData("text/plain", ", no more\nLabel them\nThen wait");
    getSelection()!.anchorNode!.parentElement!.dispatchEvent(
      new ClipboardEvent("paste", {
        ...{ clipboardData: data, bubbles: true, cancelable: true },
      }),
    );
  });
  const all = await saved(reader, request, ref);
  expect(all.slice(2, 5).map((one) => [words(one), one.level])).toEqual([
    ["Two seeds to a pot, no more", 1],
    ["Label them", 1],
    ["Then wait", 1],
  ]);
});

test("on a phone they're in panels where the keyboard was", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { ...talk, size: phone });
  await said(reader, "Ask at the").click();
  await tool(reader, "Format").click();
  const format = reader.getByRole("region", { name: "Format" });
  await format.getByRole("button", { name: "Bulleted list" }).click();
  await format.getByRole("button", { name: "Align right" }).click();
  await format.getByRole("button", { name: "Accent 6" }).click();
  await format.getByRole("button", { name: "Close the panel" }).click();
  await page.keyboard.type("!");
  const ask = find(await saved(reader, request, ref), "Ask at the");
  expect(ask).toMatchObject({ bullet: "•", align: "right" });

  await tool(reader, "Insert").click();
  const panel = reader.getByRole("region", { name: "Insert" });
  await expect(panel.getByRole("heading")).toHaveText("Slide 1");
  await expect(panel.getByRole("button", { name: "Move up" })).toBeDisabled();
  await panel.getByRole("button", { name: "Move down" }).click();
  await expect(panel).toHaveCount(0);
  await expect(reader.locator(".slide p").first()).toHaveText("What we need");
});

for (const theme of ["light", "dark"] as const)
  test(`the tools over a deck can be read and reached by everybody, ${theme}`, async ({
    page,
    request,
  }) => {
    await page.emulateMedia({ colorScheme: theme });
    const { reader } = await open(page, request, talk);
    await said(reader, "Bring gloves").click();
    for (const name of ["Letters", "Paragraph"]) {
      await tool(reader, name).click();
      await settle(page);
      const scan = await new AxeBuilder({ page })
        .include(".word-menu")
        .include(".word-tools")
        .analyze();
      expect(scan.violations).toEqual([]);
      await page.keyboard.press("Escape");
    }
    await page.setViewportSize(phone);
    await said(reader, "Bring gloves").click();
    for (const name of ["Format", "Insert"]) {
      await tool(reader, name).click();
      await settle(page);
      const scan = await new AxeBuilder({ page })
        .include(".word-panel")
        .include(".word-tools")
        .analyze();
      expect(scan.violations).toEqual([]);
    }
  });
