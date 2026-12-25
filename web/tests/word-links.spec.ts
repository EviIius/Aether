import AxeBuilder from "@axe-core/playwright";
import { test, expect, type Locator, type Page } from "@playwright/test";
import { emptied, open, phone, saved, tool, words } from "./document";

// Links in a document: made of words, typed and pasted, changed, taken away, and gone to.

test.beforeEach(({ request }) => emptied(request));

type Block = { runs?: { text?: string; link?: string; color?: string }[] };
const SHED = "https://larch.example/shed";
const BEDS = "https://larch.example/beds";

/** What a paragraph says, and where its links go. */
const told = (blocks: Block[], text: string) =>
  blocks
    .map(({ runs = [] }) => runs.map((run) => [run.text, run.link ?? ""]))
    .find((runs) =>
      runs
        .map(([said]) => said)
        .join("")
        .includes(text),
    );

/** Selects some letters of a paragraph, with the keys. */
async function select(page: Page, line: Locator, from: number, count: number) {
  await line.click();
  await page.keyboard.press("Home");
  for (let at = 0; at < from; at++) await page.keyboard.press("ArrowRight");
  for (let at = 0; at < count; at++)
    await page.keyboard.press("Shift+ArrowRight");
}
const box = (page: Page) => page.getByRole("dialog", { name: "Link" });
const links = (reader: Locator) => reader.locator(".word-run a");

test("words are made a link, sent somewhere else, and words again @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const line = words(reader, "Sow indoors");
  await select(page, line, "Sow indoors, by a ".length, "window".length);
  await page.keyboard.press("ControlOrMeta+k");
  const address = box(page).getByRole("textbox", { name: "Address" });
  await expect(address).toBeFocused();
  await page.keyboard.type("the shed");
  await page.keyboard.press("Enter");
  await expect(box(page).getByRole("alert")).toBeVisible();
  await address.fill("larch.example/shed");
  await page.keyboard.press("Enter");
  await expect(box(page)).toHaveCount(0);
  // The caret is after it, and what's typed there isn't of the link.
  await page.keyboard.type(" sill");
  expect(told(await saved(reader, request, ref), "Sow indoors")).toEqual([
    ["Sow indoors, by a ", ""],
    ["window", SHED],
    [" sill that has sun.", ""],
  ]);

  await links(reader).first().click();
  const goes = box(page).getByRole("link", { name: "larch.example/shed" });
  await expect(goes).toHaveAttribute("href", SHED);
  await box(page).getByRole("button", { name: "Change the link" }).click();
  await expect(address).toHaveValue(SHED);
  await address.fill("avery@larch.example");
  await box(page).getByRole("textbox", { name: "Text" }).fill("south window");
  await box(page).getByRole("button", { name: "Save" }).click();
  expect(told(await saved(reader, request, ref), "Sow indoors")).toEqual([
    ["Sow indoors, by a ", ""],
    ["south window", "mailto:avery@larch.example"],
    [" sill that has sun.", ""],
  ]);

  await links(reader).first().click();
  await box(page).getByRole("button", { name: "Remove the link" }).click();
  await expect(links(reader)).toHaveCount(0);
  expect(told(await saved(reader, request, ref), "Sow indoors")).toEqual([
    ["Sow indoors, by a south window sill that has sun.", ""],
  ]);
  const undo = tool(reader, "Undo");
  await undo.click();
  await expect(links(reader)).toHaveText("south window");
  while (!(await undo.isDisabled())) await undo.click();
  await expect(line).toHaveText("Sow indoors, by a window that has sun.");
  await expect(links(reader)).toHaveCount(0);
});

test("what's selected right before the keys for a link is what gets it", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const line = words(reader, "Sow indoors");
  await select(page, line, 0, 3);
  await page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => done(null))),
  );
  // Before the next frame, when the tools look at what's selected.
  await line.evaluate((p) => {
    const words = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
    getSelection()!.setBaseAndExtent(
      words.nextNode()!,
      0,
      words.currentNode,
      11,
    );
    const held = { ctrlKey: true, bubbles: true, cancelable: true };
    p.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ...held }));
  });
  await expect(
    box(page).getByRole("textbox", { name: "Address" }),
  ).toBeFocused();
  await page.keyboard.type("larch.example/shed");
  await page.keyboard.press("Enter");
  const [first] = told(await saved(reader, request, ref), "Sow indoors")!;
  expect(first).toEqual(["Sow indoors", SHED]);
});

test("an address that's typed or pasted is a link", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const line = words(reader, "Then wait");
  await line.click();
  await page.keyboard.press("End");
  await page.keyboard.type(` See ${BEDS}. Or`);
  await expect(links(reader)).toHaveAttribute("href", BEDS);
  // One undo leaves the words, and what's typed on doesn't make it one again.
  await tool(reader, "Undo").click();
  await tool(reader, "Undo").click();
  await expect(links(reader)).toHaveCount(0);
  await expect(line).toHaveText(`Then wait two weeks. See ${BEDS}. `);
  await page.keyboard.type("or ask");
  await expect(links(reader)).toHaveCount(0);

  // Pasted over some words it's where those go, and else it's put in.
  const paste = (text: string) =>
    page.evaluate((said) => {
      const data = new DataTransfer();
      data.setData("text/plain", said);
      const event = { clipboardData: data, bubbles: true, cancelable: true };
      const { anchorNode: at } = getSelection()!;
      at!.parentElement!.dispatchEvent(new ClipboardEvent("paste", event));
    }, text);
  await select(page, words(reader, "Ask Priya"), 0, "Ask Priya".length);
  await paste(SHED);
  await expect(links(reader)).toHaveText("Ask Priya");
  await words(reader, "It's quicker").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" ");
  await paste(SHED);
  await expect(links(reader)).toHaveCount(2);
  const blocks = await saved<Block>(reader, request, ref);
  expect(told(blocks, "Ask Priya")).toEqual([
    ["Ask Priya", SHED],
    [" for the key to the shed.", ""],
  ]);
  expect(told(blocks, "It's quicker")!.slice(-1)).toEqual([[SHED, SHED]]);
});

test("a link goes to its place in the document, or to its page", async ({
  page,
  request,
}) => {
  // It doesn't glide there: what's asked for next would come in between.
  await page.emulateMedia({ reducedMotion: "reduce" });
  const { reader, ref } = await open(page, request, { name: "visits.docx" });
  const heading = words(reader, /^Water$/);
  await expect(heading).not.toBeInViewport();
  await links(reader).click();
  await box(page).getByRole("button", { name: "Water" }).click();
  await expect(box(page)).toHaveCount(0);
  await expect(heading).toBeInViewport();
  // With the key that opens links elsewhere, at once; and from the caret.
  for (const go of [
    () => links(reader).click({ modifiers: ["ControlOrMeta"] }),
    async () => {
      await links(reader).click();
      await page.keyboard.press("Alt+Enter");
    },
  ]) {
    await words(reader, "Visiting").evaluate((title) =>
      title.scrollIntoView({ block: "end" }),
    );
    await expect(heading).not.toBeInViewport();
    await go();
    await expect(heading).toBeInViewport();
  }

  await page.keyboard.press("Escape");
  await words(reader, "Ring at").click();
  await page.keyboard.press("End");
  await page.keyboard.type(` ${SHED} `);
  await page
    .context()
    .route("https://larch.example/**", (route) =>
      route.fulfill({ body: "The shed" }),
    );
  const other = page.context().waitForEvent("page");
  await links(reader)
    .last()
    .click({ modifiers: ["ControlOrMeta"] });
  await expect((await other).getByText("The shed")).toBeVisible();
  expect((await other).url()).toBe(SHED);
  // What was there goes on looking as it did, and going where it went.
  const blocks = await saved<Block>(reader, request, ref);
  const [, link] = blocks[1]!.runs!;
  expect(link).toMatchObject({ text: "the notes on water", color: "#1F6F54" });
});

test("on a phone a link is written in a sheet, and the caret comes back", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { size: phone });
  await words(reader, "Then wait").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" ");
  await tool(reader, "Insert").click();
  const panel = reader.getByRole("region", { name: "Insert" });
  await panel.getByRole("button", { name: "Link" }).click();
  await expect(panel).toHaveCount(0);
  const sheet = page.getByRole("dialog", { name: "Link" });
  await expect(sheet.getByRole("textbox", { name: "Address" })).toBeFocused();
  await page.keyboard.type("larch.example/beds");
  await sheet.getByRole("textbox", { name: "Text" }).fill("The beds");
  await sheet.getByRole("button", { name: "Add link" }).click();
  await expect(sheet).toHaveCount(0);
  await page.keyboard.type(" can wait, too.");
  expect(told(await saved(reader, request, ref), "Then wait")).toEqual([
    ["Then wait two weeks. ", ""],
    ["The beds", BEDS],
    [" can wait, too.", ""],
  ]);
  await links(reader).click();
  await box(page).getByRole("button", { name: "Change the link" }).click();
  const change = page.getByRole("dialog", { name: "Change the link" });
  await change.getByRole("button", { name: "Remove" }).click();
  await expect(links(reader)).toHaveCount(0);
  await expect(words(reader, "Then wait")).toHaveText(
    "Then wait two weeks. The beds can wait, too.",
  );
});

for (const theme of ["light", "dark"] as const)
  for (const size of [undefined, phone])
    test(`what's said of a link can be read by everybody, ${theme}${size ? ", on a phone" : ""}`, async ({
      page,
      request,
    }) => {
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      const { reader } = await open(page, request, { size });
      await words(reader, "Then wait").click();
      await page.keyboard.press("End");
      await page.keyboard.type(` ${BEDS} `);
      const scan = async (what: string) => {
        const all = await new AxeBuilder({ page }).include(what).analyze();
        expect(all.violations).toEqual([]);
      };
      await links(reader).click();
      await expect(box(page)).toBeVisible();
      await scan(".link-card");
      await box(page).getByRole("button", { name: "Change the link" }).click();
      const address = page.getByRole("textbox", { name: "Address" });
      await address.fill("nowhere at all");
      await page.keyboard.press("Enter");
      await expect(page.getByRole("alert")).toBeVisible();
      await scan("[role=dialog]:has(.link-fields)");
    });
