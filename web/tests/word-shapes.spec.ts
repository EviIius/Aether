import { readFileSync } from "node:fs";
import {
  test,
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";

// What Enter, Tab and Backspace do to the paragraphs of a document: its lists count on, and what
// the page shows is what the file says. An invented planting plan (server/tests/papers.py): two
// headings, a list in a list, one in a table, words that begin further in, and a text box.
const FIXTURES = "../server/tests/fixtures/documents";
const desk = { width: 1440, height: 900 };
const phone = { width: 393, height: 852 };

test.beforeEach(async ({ request }) => {
  for (const item of await (await request.get("/api/docs")).json())
    await request.delete(`/api/docs/${item.id}`);
});

async function open(
  page: Page,
  request: APIRequestContext,
  name = "plan.docx",
  size = desk,
) {
  const made = await request.post("/api/docs/upload", {
    multipart: {
      file: {
        name,
        mimeType: "application/octet-stream",
        buffer: readFileSync(`${FIXTURES}/${name}`),
      },
    },
  });
  await page.setViewportSize(size);
  await page.goto("/files");
  await page.getByRole("button", { name: `Open ${name}` }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.locator(".word-run p, .slide p").first()).toBeVisible();
  return { reader, ref: `doc:${(await made.json()).id}` };
}

const words = (reader: Locator, text: string | RegExp) =>
  reader.locator(".word-run p", { hasText: text }).first();

/** The document as the page shows it: the sign of each paragraph, and its words. */
const shown = (reader: Locator) =>
  reader
    .locator(".word-page")
    .evaluate((text) =>
      [...text.querySelectorAll<HTMLElement>("p")]
        .filter((p) => !p.closest(".word-anchor, .word-thing"))
        .map((p) =>
          [p.dataset.marker, p.textContent!.replace("Bring gloves", "")]
            .filter(Boolean)
            .join(" "),
        ),
    );

type Block = {
  type: string;
  marker?: string;
  style?: string;
  heading?: number;
  left?: number;
  runs?: { text?: string }[];
  rows?: { cells: { blocks: Block[] }[] }[];
};
const flat = (blocks: Block[]): Block[] =>
  blocks.flatMap((block) =>
    block.type === "p"
      ? [block]
      : block.rows!.flatMap((row) =>
          row.cells.flatMap((cell) => flat(cell.blocks)),
        ),
  );
/** And as the file says it is, once it's saved. */
async function kept(reader: Locator, request: APIRequestContext, ref: string) {
  await expect(reader.locator(".reader-status")).toHaveText("Saved", {
    timeout: 10_000,
  });
  const model = await request.get("/api/files/model", { params: { ref } });
  return flat((await model.json()).blocks);
}
const told = ({ marker, runs }: Block) =>
  [marker, runs!.map((run) => run.text ?? "").join("")]
    .filter(Boolean)
    .join(" ");

test("a list counts on while it's typed into, and the file has it so @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  await words(reader, "Sow the tomatoes").click();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Label them");
  expect((await shown(reader)).slice(3, 9)).toEqual([
    "1. Fill the trays",
    "2. Sow the tomatoes",
    "3. Label them",
    "a. Two seeds to a cell",
    "b. Water from below",
    "4. Turn the trays daily",
  ]);
  // Further in, it's one of those there, and they go on from it.
  await page.keyboard.press("Home");
  await page.keyboard.press("Tab");
  expect((await shown(reader)).slice(4, 9)).toEqual([
    "2. Sow the tomatoes",
    "a. Label them",
    "b. Two seeds to a cell",
    "c. Water from below",
    "3. Turn the trays daily",
  ]);
  // One without words goes out again with each Enter, until it isn't of the list any more.
  await words(reader, "Turn the trays daily").click();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await expect(reader.locator('p[data-marker="a."]')).toHaveCount(2);
  await page.keyboard.press("Enter");
  expect((await shown(reader))[9]).toBe("4.");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Keep the door shut.");
  expect((await shown(reader)).slice(8, 11)).toEqual([
    "3. Turn the trays daily",
    "Keep the door shut.",
    "Then wait two weeks.",
  ]);
  const blocks = await kept(reader, request, ref);
  expect(blocks.map(told)).toEqual(await shown(reader));
  // It's text like that around it now, and not only without its number.
  expect(blocks[9]).toMatchObject({ left: 0 });
  expect(blocks[9]!.style).toBeUndefined();

  const undo = reader.getByRole("button", { name: "Undo" });
  while (!(await undo.isDisabled())) await undo.click();
  expect((await shown(reader)).slice(3, 9)).toEqual([
    "1. Fill the trays",
    "2. Sow the tomatoes",
    "a. Two seeds to a cell",
    "b. Water from below",
    "3. Turn the trays daily",
    "Then wait two weeks.",
  ]);
});

test("text follows a heading, and a new heading is among the contents", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const heading = words(reader, "After it");
  const size = (p: Locator) =>
    p.evaluate((one) => getComputedStyle(one).fontSize);
  await heading.click();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.type("It's warm enough in May.");
  const text = words(reader, "It's warm enough");
  expect(await size(text)).toBe(await size(words(reader, "Then wait")));
  await expect(text).toHaveCSS("font-weight", "400");
  // Parted in the middle, both are headings.
  await words(reader, "Before the last frost").click();
  await page.keyboard.press("End");
  for (let n = 0; n < "last frost".length; n++)
    await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("Enter");
  const parts = ["Planting plan", "Before the ", "last frost", "After it"];
  await expect(reader.locator(".word-run p[data-heading='1']")).toHaveText(
    parts,
  );
  await reader.getByRole("button", { name: /^Page 1 of 1/ }).click();
  await expect(
    page.getByRole("dialog", { name: "Contents" }).getByRole("button"),
  ).toContainText(parts);
  await page.keyboard.press("Escape");
  const blocks = await kept(reader, request, ref);
  expect(blocks.map(told)).toEqual(await shown(reader));
  expect(
    blocks.filter((block) => block.heading === 1).map((block) => told(block)),
  ).toEqual(parts);
  const written = blocks.find((block) => told(block).startsWith("It's warm"))!;
  expect([written.style, written.heading]).toEqual([undefined, 0]);
});

test("Backspace takes the sign away, then what's before the words, then what parts them", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const item = words(reader, "Plant out in the evening");
  const left = () =>
    item.evaluate((p) => {
      const range = document.createRange();
      range.selectNodeContents(p);
      return Math.round(range.getBoundingClientRect().left);
    });
  await item.click();
  await page.keyboard.press("Home");
  const before = await left();
  await page.keyboard.press("Backspace");
  await expect(item).not.toHaveAttribute("data-marker");
  expect(Math.abs((await left()) - before)).toBeLessThanOrEqual(1);
  await page.keyboard.press("Backspace");
  // How far in it is comes from its style as well: there's nothing more to take.
  await expect(words(reader, "Harden off")).toHaveText(
    "Harden off for ten daysPlant out in the evening",
  );
  await page.keyboard.type(". ");
  await expect(words(reader, "Harden off")).toHaveText(
    "Harden off for ten days. Plant out in the evening",
  );
  const sheet = words(reader, "An old sheet");
  await sheet.click();
  await page.keyboard.press("Home");
  await page.keyboard.press("Backspace");
  await page.keyboard.type("Then: ");
  await expect(sheet).toHaveText("Then: An old sheet keeps off a late frost.");
  const blocks = await kept(reader, request, ref);
  expect(blocks.map(told)).toEqual(await shown(reader));
  expect(blocks.find((one) => told(one).startsWith("Then: "))).toMatchObject({
    left: 0,
  });
});

test("pasted lines are items where they're pasted, and only words", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  await words(reader, "Beans").click();
  await page.keyboard.press("End");
  await reader.locator(".word-page").evaluate((text) => {
    const data = new DataTransfer();
    data.setData("text/plain", " and corn\nChard\nKale");
    data.setData("text/html", "<h1>and corn</h1><ul><li>Chard<li>Kale</ul>");
    text.dispatchEvent(
      new ClipboardEvent("paste", {
        clipboardData: data,
        bubbles: true,
        cancelable: true,
      }),
    );
  });
  const list = [
    "1) Beans and corn",
    "2) Chard",
    "3) Kale",
    "4) Peas",
    "Ask Priya for the key to the shed.",
  ];
  expect((await shown(reader)).slice(-5)).toEqual(list);
  await page.keyboard.type(" too");
  expect((await kept(reader, request, ref)).map(told).slice(-3)).toEqual([
    "3) Kale too",
    ...list.slice(3),
  ]);
  await page.keyboard.press("ControlOrMeta+z");
  await page.keyboard.press("ControlOrMeta+z");
  expect((await shown(reader)).slice(-3)).toEqual([
    "1) Beans",
    "2) Peas",
    list[4],
  ]);
});

test("on a phone the words of a text box stay in it", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, "plan.docx", phone);
  await expect(reader.getByText("Bring gloves")).toBeVisible();
  const line = words(reader, "It's quicker with two.");
  await line.evaluate((p) => {
    p.closest<HTMLElement>("[contenteditable]")!.focus();
    getSelection()!.selectAllChildren(p);
    getSelection()!.collapseToEnd();
  });
  await page.keyboard.type(" Or three.");
  const [said] = (await kept(reader, request, ref))
    .map(told)
    .filter((text) => text.includes("quicker"));
  expect(said).toBe("It's quicker with two. Or three.");
  await expect(reader.getByText("Bring gloves")).toHaveCount(1);
});

test("the steps on a slide count on, too", async ({ page, request }) => {
  const { reader } = await open(page, request, "steps.pptx");
  const signs = () =>
    reader
      .locator(".slide-text p[data-bullet]")
      .evaluateAll((all) =>
        all.map((p) => `${(p as HTMLElement).dataset.bullet} ${p.textContent}`),
      );
  const step = reader.locator(".slide-text p", { hasText: "Sort the seeds" });
  await step.first().click();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Clean the pots");
  expect(await signs()).toEqual([
    "1. Sort the seeds",
    "2. Clean the pots",
    "a. By month",
    "3. Sow in trays",
    "4. Plant out",
  ]);
  await expect(reader.locator(".reader-status")).toHaveText("Saved", {
    timeout: 10_000,
  });
  await reader.getByRole("button", { name: "Undo" }).click();
  await reader.getByRole("button", { name: "Undo" }).click();
  expect(await signs()).toEqual([
    "1. Sort the seeds",
    "a. By month",
    "2. Sow in trays",
    "3. Plant out",
  ]);
});
