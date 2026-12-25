import AxeBuilder from "@axe-core/playwright";
import {
  test,
  expect,
  type APIRequestContext,
  type Locator,
} from "@playwright/test";
import { desk, emptied, open, phone, saved, tool, words } from "./document";
import { settle } from "./helpers";

// The tools over a document: styles, lists, the side its paragraphs stand at, and how letters look.
// What they do is on the page at once, and in the file once it's saved. An invented planting plan,
// and a new blank document.

test.beforeEach(({ request }) => emptied(request));

/** Selects some letters of a paragraph, as if with the mouse. */
const select = (p: Locator, from: number, to: number) =>
  p.evaluate(
    (one, [from, to]) => {
      one.closest<HTMLElement>("[contenteditable]")!.focus();
      const walk = document.createTreeWalker(one, NodeFilter.SHOW_TEXT);
      const spots: [Node, number][] = [];
      let sum = 0;
      while (walk.nextNode()) {
        const node = walk.currentNode as Text;
        for (const at of [from!, to!].slice(spots.length))
          if (at <= sum + node.length) spots.push([node, at - sum]);
        sum += node.length;
      }
      getSelection()!.setBaseAndExtent(...spots[0]!, ...spots[1]!);
    },
    [from, to],
  );

type Run = { text?: string } & Record<string, unknown>;
type Block = Record<string, unknown> & { type: string; runs: Run[] };
/** The paragraphs outside of tables, as the file has them. */
async function kept(reader: Locator, request: APIRequestContext, ref: string) {
  const blocks = await saved<Block>(reader, request, ref);
  return blocks.filter((block) => block.type === "p");
}
const said = (blocks: Block[], text: string) =>
  blocks.find((block) =>
    block.runs
      .map((run) => run.text)
      .join("")
      .includes(text),
  )!;

test("a paragraph is given a style, a side and an indent @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const p = words(reader, "Then wait two weeks.");
  await p.click();
  await tool(reader, "Style: Normal text").click();
  const menu = page.getByRole("dialog", { name: /^Style/ });
  // Those everybody knows, though this document has no quote, and only two headings.
  await expect(menu.getByRole("button")).toHaveText([
    "Normal text",
    "Title",
    "Subtitle",
    "Heading 1",
    "Heading 2",
    "Heading 3",
    "Quote",
  ]);
  await menu.getByRole("button", { name: "Heading 3" }).click();
  await expect(menu).toHaveCount(0);
  await expect(p).toHaveAttribute("data-heading", "3");
  await expect(tool(reader, "Style: Heading 3")).toBeVisible();
  // The caret is where it was.
  await page.keyboard.press("End");
  await page.keyboard.type(" Or three.");
  await tool(reader, "Paragraph").click();
  await page.getByRole("button", { name: "Center" }).click();
  await page.getByRole("button", { name: "1.5", exact: true }).click();
  await page.keyboard.press("Escape");
  await expect(p).toHaveCSS("text-align", "center");
  await words(reader, "Sow indoors").click();
  await tool(reader, "Paragraph").click();
  await page.getByRole("button", { name: "More indent" }).click();

  const blocks = await kept(reader, request, ref);
  expect(said(blocks, "Then wait two weeks. Or three.")).toMatchObject({
    heading: 3,
    style: "Heading3",
    align: "center",
    line: 1.5,
  });
  expect(said(blocks, "Sow indoors")).toMatchObject({ left: 36 });

  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  await expect(p).toHaveText("Then wait two weeks.");
  await expect(p).not.toHaveAttribute("data-heading");
});

test("lines become a list and lines again", async ({ page, request }) => {
  const { reader, ref } = await open(page, request);
  const signs = () =>
    reader
      .locator(".word-run > p")
      .evaluateAll((all) =>
        all.map((p) => (p as HTMLElement).dataset.marker ?? ""),
      );
  const before = await signs();
  await words(reader, "Then wait two weeks.").click();
  await tool(reader, "Numbered list").click();
  // It's beside one with numbers, and goes on in it.
  await expect(words(reader, "Then wait")).toHaveAttribute("data-marker", "4.");
  await expect(tool(reader, "Numbered list")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await words(reader, "Ask Priya for the key").click();
  await tool(reader, "Numbered list").click();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Bring it back");
  // Nothing is beside this one: it begins by itself.
  expect((await signs()).slice(-2)).toEqual(["1.", "2."]);
  await tool(reader, "Bulleted list").click();
  expect((await signs()).slice(-2)).toEqual(["1.", "•"]);
  const blocks = await kept(reader, request, ref);
  expect(blocks.slice(-2).map(({ marker }) => marker)).toEqual(["1.", "•"]);
  expect(said(blocks, "Then wait")).toMatchObject({
    marker: "4.",
    style: "ListParagraph",
  });
  await tool(reader, "Bulleted list").click();
  await words(reader, "Then wait").click();
  await tool(reader, "Numbered list").click();
  expect((await signs()).slice(0, before.length - 1)).toEqual(
    before.slice(0, -1),
  );
  expect(said(await kept(reader, request, ref), "Then wait")).toMatchObject({
    marker: "",
    left: 0,
  });
});

test("letters have the size and the color they're given", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const p = words(reader, "Sow indoors, by a window");
  await select(p, 0, 3);
  await tool(reader, "Letters").click();
  const menu = page.getByRole("dialog", { name: "Letters" });
  await menu.getByRole("button", { name: "Larger letters" }).click();
  await menu.getByRole("button", { name: "Larger letters" }).click();
  await expect(menu.locator("output")).toHaveText("14");
  await menu
    .getByRole("group", { name: "Color" })
    .getByRole("button", { name: "Red" })
    .click();
  await menu
    .getByRole("group", { name: "Highlight" })
    .getByRole("button", { name: "Yellow" })
    .click();
  await expect(
    menu
      .getByRole("group", { name: "Highlight" })
      .getByRole("button", { name: "Yellow" }),
  ).toHaveAttribute("aria-pressed", "true");
  // They're still selected.
  expect(await page.evaluate(() => getSelection()!.toString())).toBe("Sow");
  await page.keyboard.press("Escape");

  // With nothing selected it's for what's typed next.
  await words(reader, "Then wait two weeks.").click();
  await page.keyboard.press("End");
  await tool(reader, "Letters").click();
  await menu
    .getByRole("group", { name: "Color" })
    .getByRole("button", { name: "Green" })
    .click();
  await page.keyboard.press("Escape");
  await page.keyboard.type(" Or three.");
  await expect(
    words(reader, "Then wait").locator("span", { hasText: /^ Or three\.$/ }),
  ).toHaveCSS("color", "rgb(46, 125, 50)");
  let blocks = await kept(reader, request, ref);
  expect(said(blocks, "Sow indoors").runs).toMatchObject([
    { text: "Sow", size: 14, color: "#C00000", hl: "#FFF2A8" },
    { text: " indoors, by a window that has sun." },
  ]);
  expect(said(blocks, "Then wait").runs).toMatchObject([
    { text: "Then wait two weeks." },
    { text: " Or three.", color: "#2E7D32" },
  ]);

  await select(p, 0, 10);
  await tool(reader, "Letters").click();
  await menu.getByRole("button", { name: "Clear formatting" }).click();
  await page.keyboard.press("Escape");
  blocks = await kept(reader, request, ref);
  expect(said(blocks, "Sow indoors").runs).toEqual([
    { text: "Sow indoors, by a window that has sun." },
  ]);
});

test("letters have the font they're given, from the document's or others", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const p = words(reader, "Sow indoors, by a window");
  await select(p, 0, 3);
  await tool(reader, "Letters").click();
  const menu = page.getByRole("dialog", { name: "Letters" });
  const font = menu.getByRole("button", { name: /^Font/ });
  const [own] = (await font.textContent())!.split("\n");
  await font.click();
  // The one there is comes first, and the others are offered after the document's own.
  const list = menu.getByRole("list", { name: "Fonts" });
  await expect(list.getByRole("button").first()).toHaveText(own!);
  await expect(list.locator("[aria-pressed=true]")).toHaveText(own!);
  await menu.getByRole("button", { name: "Font", exact: true }).click();
  await expect(list).toHaveCount(0);
  await font.click();
  await list.getByRole("button", { name: "Georgia" }).click();
  await expect(list).toHaveCount(0);
  await expect(font).toHaveAccessibleName("Font: Georgia");
  expect(await page.evaluate(() => getSelection()!.toString())).toBe("Sow");
  await expect(p.locator("span", { hasText: /^Sow$/ })).toHaveCSS(
    "font-family",
    /^Georgia/,
  );
  await page.keyboard.press("Escape");
  const blocks = await kept(reader, request, ref);
  expect(said(blocks, "Sow indoors").runs).toEqual([
    { text: "Sow", font: "Georgia" },
    { text: " indoors, by a window that has sun." },
  ]);

  // Opened with the keyboard, it's gone through with the arrows.
  await tool(reader, "Letters").focus();
  await page.keyboard.press("Enter");
  await expect(font).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(list.locator("[aria-pressed=true]")).toBeFocused();
  await expect(list.locator("[aria-pressed=true]")).toHaveText("Georgia");
  await settle(page);
  const scan = await new AxeBuilder({ page }).include(".word-menu").analyze();
  expect(scan.violations).toEqual([]);
  await page.keyboard.press("ArrowDown");
  const next = (await list.locator(":focus").textContent())!;
  await page.keyboard.press("Enter");
  // Then it's the text's turn again.
  await expect(menu).toHaveCount(0);
  await expect(reader.locator(".word-page").first()).toBeFocused();
  await tool(reader, "Letters").click();
  await expect(font).toHaveAccessibleName(`Font: ${next}`);
});

test("a sign and a space make a list or a heading, and an undo the sign again", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  await words(reader, "Ask Priya for the key").click();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.type("- Bring it back");
  const line = words(reader, "Bring it back");
  await expect(line).toHaveText("Bring it back");
  await expect(line).toHaveAttribute("data-marker", "•");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await page.keyboard.type("## In autumn");
  await expect(words(reader, "In autumn")).toHaveAttribute("data-heading", "2");
  await page.keyboard.press("Enter");
  await page.keyboard.type("1. ");
  const last = reader.locator(".word-run > p").last();
  await expect(last).toHaveAttribute("data-marker", "1.");
  await page.keyboard.press("ControlOrMeta+z");
  await expect(last).toHaveText("1. ");
  await expect(last).not.toHaveAttribute("data-marker");
  await page.keyboard.type("and only");
  await expect(last).toHaveText("1. and only");
  const blocks = await kept(reader, request, ref);
  expect(
    blocks.slice(-3).map(({ marker, heading }) => [marker, heading]),
  ).toEqual([
    ["•", 0],
    ["", 2],
    ["", 0],
  ]);
});

test("the keys of Word and Google Docs do the same", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request);
  const p = words(reader, "Then wait two weeks.");
  await p.click();
  await page.keyboard.press("ControlOrMeta+Alt+2");
  await expect(p).toHaveAttribute("data-heading", "2");
  await page.keyboard.press("ControlOrMeta+Alt+0");
  await expect(p).not.toHaveAttribute("data-heading");
  await page.keyboard.press("ControlOrMeta+Shift+8");
  await expect(p).toHaveAttribute("data-marker", "•");
  await page.keyboard.press("ControlOrMeta+]");
  await expect(p).toHaveAttribute("data-marker", "◦");
  await page.keyboard.press("ControlOrMeta+Shift+8");
  await expect(p).not.toHaveAttribute("data-marker");
  await page.keyboard.press("ControlOrMeta+Shift+e");
  await expect(p).toHaveCSS("text-align", "center");
});

test("a new document can have all of it", async ({ page, request }) => {
  await page.setViewportSize(desk);
  await page.goto("/files");
  await page.getByRole("button", { name: "Blank document" }).click();
  const reader = page.locator("[data-slot=reader]");
  await reader.locator(".word-run p").first().click();
  await page.keyboard.type("# Shopping");
  await page.keyboard.press("Enter");
  await page.keyboard.type("1. Twine");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Labels");
  const [{ id }] = await (await request.get("/api/docs")).json();
  const blocks = await kept(reader, request, `doc:${id}`);
  expect(
    blocks.map((one) => [
      one.marker,
      one.runs.map((run) => run.text).join(""),
      one.heading,
    ]),
  ).toEqual([
    ["", "Shopping", 1],
    ["1.", "Twine", 0],
    ["2.", "Labels", 0],
  ]);
});

test("on a phone they're in a panel where the keyboard was", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { size: phone });
  const text = reader.locator(".word-page");
  const p = words(reader, "Then wait two weeks.");
  await p.click();
  await tool(reader, "Format").click();
  const panel = reader.getByRole("region", { name: "Format" });
  await expect(panel).toBeVisible();
  // The caret stays, and a phone keeps its keyboard away.
  await expect(text).toHaveAttribute("inputmode", "none");
  await expect(text).toBeFocused();
  await expect(p).toBeInViewport();
  await panel.getByRole("button", { name: "Heading 2" }).click();
  await panel.getByRole("button", { name: "Align right" }).click();
  await expect(p).toHaveAttribute("data-heading", "2");
  await expect(p).toHaveCSS("text-align", "right");
  // The fonts take the place of the rest, and are no higher.
  const { height } = (await panel.boundingBox())!;
  await panel.getByRole("button", { name: /^Font:/ }).click();
  await expect(panel.getByRole("list", { name: "Fonts" })).toBeVisible();
  expect(Math.abs((await panel.boundingBox())!.height - height)).toBeLessThan(
    2,
  );
  const scan = await new AxeBuilder({ page }).include(".word").analyze();
  expect(scan.violations).toEqual([]);
  await panel.getByRole("button", { name: "Verdana" }).click();
  await expect(
    panel.getByRole("button", { name: "Font: Verdana" }),
  ).toBeVisible();
  // Another paragraph can be gone to meanwhile.
  await words(reader, "Sow indoors").click();
  await expect(
    panel.getByRole("button", { name: "Normal text" }),
  ).toHaveAttribute("aria-pressed", "true");
  await panel.getByRole("button", { name: "Close the panel" }).click();
  await expect(panel).toHaveCount(0);
  await expect(text).not.toHaveAttribute("inputmode", "none");
  await expect(text).toBeFocused();
  await page.keyboard.press("End");
  await page.keyboard.type(" Or south.");
  const blocks = await kept(reader, request, ref);
  expect(said(blocks, "Then wait")).toMatchObject({
    heading: 2,
    align: "right",
  });
  expect(said(blocks, "Sow indoors").runs[0]!.text).toMatch(/Or south\.$/);
});

for (const theme of ["light", "dark"] as const)
  test(`the tools can be read and reached by everybody, ${theme}`, async ({
    page,
    request,
  }) => {
    await page.emulateMedia({ colorScheme: theme });
    const { reader } = await open(page, request);
    await words(reader, "Then wait").click();
    for (const name of [/^Style/, "Letters", "Paragraph"]) {
      await tool(reader, name).click();
      await settle(page);
      const scan = await new AxeBuilder({ page })
        .include(".word-menu")
        .include(".word-tools")
        .analyze();
      expect(scan.violations).toEqual([]);
      await page.keyboard.press("Escape");
    }
    // With the keyboard, the arrows go through them.
    await tool(reader, /^Style/).focus();
    await page.keyboard.press("Enter");
    const menu = page.getByRole("dialog", { name: /^Style/ });
    await expect(menu.getByRole("button").first()).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(
      menu.getByRole("button", { name: "Title" }).first(),
    ).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(words(reader, "Then wait")).toHaveAttribute(
      "data-heading",
      "1",
    );
    await page.setViewportSize(phone);
    await words(reader, "Then wait").click();
    await tool(reader, "Format").click();
    await settle(page);
    const scan = await new AxeBuilder({ page }).include(".word").analyze();
    expect(scan.violations).toEqual([]);
  });
