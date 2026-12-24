import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { test, expect, type Locator, type Page } from "@playwright/test";
import { settle } from "./helpers";

// An invented handbook of six pages (server/tests/papers.py): a title, chapters that each begin a
// page, headers and footers, a note, comments, changes, a table, and seeds in two columns.
const HANDBOOK = readFileSync(
  "../server/tests/fixtures/documents/handbook.docx",
);
const desk = { width: 1440, height: 900 };
const phone = { width: 393, height: 852 };

let ref = "";

test.beforeEach(async ({ request }) => {
  for (const item of await (await request.get("/api/docs")).json())
    await request.delete(`/api/docs/${item.id}`);
  const made = await request.post("/api/docs/upload", {
    multipart: {
      file: {
        name: "Handbook.docx",
        mimeType:
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        buffer: HANDBOOK,
      },
    },
  });
  ref = `doc:${(await made.json()).id}`;
});

async function open(page: Page, size = desk) {
  await page.setViewportSize(size);
  await page.goto("/files");
  await page.getByRole("button", { name: "Open Handbook.docx" }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.locator(".word-page").first()).toContainText("Welcome");
  return reader;
}

/** A paragraph of the document itself, not of what floats over it. */
const words = (reader: Locator, text: string | RegExp) =>
  reader.locator(".word-run p", { hasText: text }).first();

/** The number of the sheet something stands on. */
const sheetOf = (thing: Locator) =>
  thing.evaluate((element) => {
    const { top } = element.getBoundingClientRect();
    const sheets = [
      ...element.closest(".word-frame")!.querySelectorAll(".word-sheet"),
    ];
    return (
      sheets.findIndex((sheet) => {
        const rect = sheet.getBoundingClientRect();
        return top >= rect.top && top < rect.bottom;
      }) + 1
    );
  });

/** It saves itself; the keys only have it do that now. */
const save = async (page: Page, reader: Locator) => {
  await page.keyboard.press("ControlOrMeta+s");
  await expect(reader.locator(".reader-status")).toHaveText("Saved");
};

test("a document stands on its pages, with what's at their top and foot @smoke", async ({
  page,
}) => {
  const reader = await open(page);
  const sheets = reader.locator(".word-sheet");
  await expect(sheets).toHaveCount(6);
  // The first page has no header, as the document asks.
  await expect(sheets.nth(0)).not.toContainText("Garden co-op handbook");
  await expect(sheets.nth(1).locator(".word-head")).toHaveText(
    "Garden co-op handbook",
  );
  for (const [at, foot] of [
    [0, "Page 1 of 6"],
    [4, "Page 5 of 6"],
  ] as const)
    await expect(sheets.nth(at).locator(".word-foot")).toHaveText(foot);
  // A note is at the foot of the page its sign is on.
  await expect(sheets.nth(2).locator(".word-notes")).toContainText(
    "Usually around April 20.",
  );
  expect(await sheetOf(words(reader, "Beds and plots"))).toBe(3);
  expect(await sheetOf(words(reader, "Water rota"))).toBe(4);
  expect(await sheetOf(words(reader, "Beans"))).toBe(6);
  // What floats beside words leaves them room.
  const box = (await reader.getByText("Bring gloves").boundingBox())!;
  const line = (await words(reader, "Each bed is").boundingBox())!;
  expect(box.y).toBeGreaterThan(line.y - 8);
  const end = await words(reader, "Each bed is").evaluate((p) => {
    const range = document.createRange();
    range.selectNodeContents(p);
    return Math.max(
      ...[...range.getClientRects()]
        .filter((rect) => rect.width > 1)
        .map((rect) => rect.right),
    );
  });
  expect(end).toBeLessThan(box.x);
});

test("going to a heading, a page, and another size", async ({ page }) => {
  const reader = await open(page);
  const pill = reader.getByRole("group", { name: "View" });
  await pill.getByRole("button", { name: /^Page 1 of 6/ }).click();
  const list = page.getByRole("dialog", { name: "Contents" });
  await expect(list.getByRole("button")).toContainText([
    /Welcome.*2/,
    /Beds and plots.*3/,
    /Paths.*3/,
    /Water rota.*4/,
    /Tools.*5/,
  ]);
  await settle(page);
  const scan = await new AxeBuilder({ page }).include(".word").analyze();
  expect(scan.violations).toEqual([]);
  await list.getByRole("button", { name: /Water rota/ }).click();
  await expect(list).toHaveCount(0);
  await expect(
    pill.getByRole("button", { name: /^Page 4 of 6/ }),
  ).toBeVisible();
  // To a page by its number.
  await pill.getByRole("button", { name: /^Page 4 of 6/ }).click();
  const field = list.getByRole("textbox", { name: /page/i });
  await field.fill("6");
  await field.press("Enter");
  await expect(
    pill.getByRole("button", { name: /^Page 6 of 6/ }),
  ).toBeVisible();
  await expect(words(reader, "Beans")).toBeInViewport();
  // Smaller and larger: the lines stay as they are.
  const wide = () =>
    reader
      .locator(".word-sheet")
      .first()
      .evaluate((sheet) => sheet.getBoundingClientRect().width);
  const before = await wide();
  await pill.getByRole("button", { name: "Smaller" }).click();
  await expect.poll(wide).toBeLessThan(before);
  await pill.getByRole("button", { name: "Larger" }).click();
  await pill.getByRole("button", { name: "Larger" }).click();
  await expect.poll(wide).toBeGreaterThan(before);
  await expect(reader.locator(".word-sheet")).toHaveCount(6);
});

test("what's typed goes on on the next page, and is saved", async ({
  page,
  request,
}) => {
  const reader = await open(page);
  await words(reader, "The shed is locked").click();
  await page.keyboard.press("End");
  // More than a page of it.
  for (let n = 1; n <= 36; n++) {
    await page.keyboard.press("Enter");
    await page.keyboard.insertText(`Tool ${n}`);
  }
  await expect(reader.locator(".word-sheet")).toHaveCount(7);
  expect(await sheetOf(words(reader, /^Tool 1$/))).toBe(5);
  expect(await sheetOf(words(reader, /^Tool 36$/))).toBe(6);
  expect(await sheetOf(words(reader, "Beans"))).toBe(7);
  await expect(reader.locator(".word-sheet .word-foot").last()).toHaveText(
    "Page 7 of 7",
  );
  // Whoever types sees it.
  await expect(words(reader, /^Tool 36$/)).toBeInViewport();
  // An undo takes back the last of it, not everything since the click.
  await page.keyboard.press("ControlOrMeta+z");
  await expect(words(reader, /^Tool 36$/)).toHaveCount(0);
  await expect(words(reader, /^Tool 35$/)).toHaveCount(1);
  await save(page, reader);
  await expect(reader.locator(".word-sheet")).toHaveCount(7);
  // It's looked at as before, and whoever was typing goes on.
  await page.keyboard.type("One more");
  await expect(words(reader, /^One more$/)).toBeInViewport();
  expect(await sheetOf(words(reader, /^One more$/))).toBe(6);
  await expect(
    words(reader, /^Tool 35$/).locator("xpath=following-sibling::p[1]"),
  ).toHaveText("One more");
  const model = await (
    await request.get("/api/files/model", { params: { ref } })
  ).json();
  const text = JSON.stringify(model.blocks);
  expect(text).toContain("Tool 35");
  expect(text).not.toContain("Tool 36");
});

test("typing in a table keeps to its cells", async ({ page, request }) => {
  const reader = await open(page);
  const cells = reader.locator(".word-run .word-cell");
  await expect(cells).toHaveCount(15);
  await cells.filter({ hasText: "May 10" }).locator("p").click();
  // On to the next cell, with its words selected.
  await page.keyboard.press("Tab");
  await page.keyboard.type("Priya");
  await expect(cells.nth(7)).toHaveText("Priya");
  await page.keyboard.press("Tab");
  // Emptied, a cell stays.
  await page.keyboard.press("Delete");
  await expect(cells).toHaveCount(15);
  await expect(cells.nth(8)).toHaveText("");
  // And its words don't run into those of the one before.
  await page.keyboard.press("Backspace");
  await expect(cells.nth(7)).toHaveText("Priya");
  await page.keyboard.press("ControlOrMeta+z");
  await expect(cells.nth(8)).toHaveText("Drew");
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Shift+Tab");
  // Over several cells, each is emptied by itself.
  await cells.nth(9).evaluate((from) => {
    const to = from.parentElement!.lastElementChild!;
    getSelection()!.setBaseAndExtent(
      from.querySelector("p")!,
      0,
      to,
      to.childNodes.length,
    );
  });
  await page.keyboard.type("x");
  await expect(cells).toHaveCount(15);
  await expect(cells).toContainText(["Week", "Water", "Compost"]);
  expect(
    await cells.evaluateAll((all) =>
      all.slice(9, 12).map((one) => one.textContent!.trim()),
    ),
  ).toEqual(["x", "", ""]);
  await save(page, reader);
  const model = await (
    await request.get("/api/files/model", { params: { ref } })
  ).json();
  const table = model.blocks.find(
    (one: { type: string }) => one.type === "table",
  );
  const said = table.rows.map(
    (row: { cells: { blocks: { runs: { text?: string }[] }[] }[] }) =>
      row.cells.map((cell) =>
        cell.blocks
          .flatMap((block) => block.runs.map((run) => run.text ?? ""))
          .join(""),
      ),
  );
  expect(said.slice(2, 4)).toEqual([
    ["May 10", "Priya", "Drew"],
    ["x", "", ""],
  ]);
});

test("everything taken out leaves a page to type on", async ({ page }) => {
  const reader = await open(page);
  await words(reader, "Garden co-op handbook").click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.press("Backspace");
  await expect(reader.locator(".word-run p")).toHaveCount(1);
  await expect(reader.locator(".word-sheet")).toHaveCount(1);
  await page.keyboard.type("Started again");
  await expect(reader.locator(".word-run p")).toHaveText("Started again");
  await save(page, reader);
  await expect(reader.locator(".word-run p").first()).toHaveText(
    "Started again",
  );
});

test("words typed over a table that a document begins with are saved there", async ({
  page,
  request,
}) => {
  const reader = await open(page);
  // Everything over the table goes, and the document begins with it.
  await reader
    .locator(".word-run")
    .first()
    .evaluate((run) => {
      const words = [...run.parentElement!.querySelectorAll("p")];
      const table = run.parentElement!.querySelector(".word-table")!;
      const before = words.filter(
        (p) =>
          !p.closest(".word-thing, .word-anchor") &&
          p.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING,
      );
      for (const p of before) p.remove();
      (run.parentElement as HTMLElement).focus();
      getSelection()!.collapse(run.parentElement!, 0);
    });
  await page.keyboard.type("Over the table");
  await expect(words(reader, "Over the table")).toBeVisible();
  await save(page, reader);
  const model = await (
    await request.get("/api/files/model", { params: { ref } })
  ).json();
  const [first, second] = model.blocks;
  expect(first.runs[0].text).toBe("Over the table");
  expect(second.type).toBe("table");
});

test("comments are read beside the words they're about", async ({ page }) => {
  const reader = await open(page);
  await reader.getByRole("button", { name: "2 comments" }).click();
  const card = page.getByRole("dialog", { name: "Comment" });
  await expect(card).toContainText("Is that deep enough for carrots?");
  await expect(card).toContainText("Avery");
  // With its answer.
  await expect(card).toContainText("Blake");
  await expect(card).toContainText("Yes, if we loosen the ground.");
  await expect(card).toContainText("1 of 2");
  await expect(reader.getByText("two feet deep")).toBeInViewport();
  await settle(page);
  const scan = await new AxeBuilder({ page }).include(".remark-card").analyze();
  expect(scan.violations).toEqual([]);
  await card.getByRole("button", { name: "Next comment" }).click();
  await expect(card).toContainText("Hoses hang on the wall now.");
  await expect(card).toContainText("Resolved");
  await page.keyboard.press("Escape");
  await expect(card).toHaveCount(0);
  await expect(
    reader.getByRole("button", { name: "2 comments" }),
  ).toBeFocused();
  // Its words open it as well.
  await reader.getByText("clear of hoses").click();
  await expect(card).toContainText("Hoses hang on the wall now.");
});

test("tracked changes are seen, or hidden", async ({ page }) => {
  const reader = await open(page);
  const line = words(reader, "Hang up spades");
  await expect(line.getByText("and boots")).toBeVisible();
  const hide = reader.getByRole("button", { name: "Hide tracked changes" });
  await expect(hide).toHaveAttribute("aria-pressed", "false");
  await hide.click();
  await expect(line.getByText("and boots")).toBeHidden();
  await expect(line.getByText("and hoses")).toBeVisible();
  await expect(hide).toHaveAttribute("aria-pressed", "true");
  await hide.click();
  await expect(line.getByText("and boots")).toBeVisible();
});

test.describe("on a phone", () => {
  test.use({ hasTouch: true, isMobile: true });

  test("the text fits the screen, and its pages are a tap away @smoke", async ({
    page,
  }) => {
    const reader = await open(page, phone);
    // As text, without pages.
    await expect(reader.locator(".word-sheet")).toHaveCount(0);
    const frame = reader.locator(".word-frame");
    expect(
      await frame.evaluate((one) => one.scrollWidth - one.clientWidth),
    ).toBeLessThanOrEqual(0);
    const size = (text: string) =>
      words(reader, text).evaluate((p) =>
        parseFloat(getComputedStyle(p).fontSize),
      );
    const large = await size("Water early");
    expect(large).toBeGreaterThanOrEqual(15);
    const pill = reader.getByRole("group", { name: "View" });
    const contents = pill.getByRole("button", { name: "Contents" });
    expect((await contents.boundingBox())!.height).toBeGreaterThanOrEqual(43.5);
    await pill.getByText("Pages", { exact: true }).click();
    await expect(reader.locator(".word-sheet")).toHaveCount(6);
    // A whole page fits beside the edges.
    const sheet = (await reader.locator(".word-sheet").first().boundingBox())!;
    expect(sheet.x).toBeGreaterThanOrEqual(0);
    expect(sheet.x + sheet.width).toBeLessThanOrEqual(phone.width + 0.5);
    // It's remembered for the next document.
    await reader.getByRole("button", { name: "Close the file" }).click();
    await page.getByRole("button", { name: "Open Handbook.docx" }).click();
    await expect(reader.locator(".word-sheet")).toHaveCount(6);
    await pill.getByText("Text", { exact: true }).click();
    await expect(reader.locator(".word-sheet")).toHaveCount(0);
  });

  test("contents and comments come up from below", async ({ page }) => {
    const reader = await open(page, phone);
    await reader.getByRole("button", { name: "Contents" }).click();
    const list = page.getByRole("dialog", { name: "Contents" });
    await expect(list).toBeVisible();
    await settle(page);
    const scan = await new AxeBuilder({ page })
      .include("[role=dialog]")
      .analyze();
    expect(scan.violations).toEqual([]);
    await list.getByRole("button", { name: "Tools" }).click();
    await expect(list).toHaveCount(0);
    await expect(words(reader, /^Tools$/)).toBeInViewport();
    await reader.getByRole("button", { name: "2 comments" }).click();
    const card = page.getByRole("dialog", { name: "Comment" });
    await expect(card).toContainText("Is that deep enough for carrots?");
    await card.getByRole("button", { name: "Next comment" }).click();
    await expect(card).toContainText("Hoses hang on the wall now.");
    await card.getByRole("button", { name: "Close the comment" }).click();
    await expect(card).toHaveCount(0);
  });

  test("typing in the text works as on its pages", async ({ page }) => {
    const reader = await open(page, phone);
    await words(reader, "Water early").tap();
    await page.keyboard.press("End");
    await page.keyboard.type(" Every day.");
    await page.keyboard.press("Enter");
    await page.keyboard.type("Bring a can.");
    await expect(reader.locator(".reader-status")).toHaveText("Saved");
    // Opened the next time, it's there.
    await reader.getByRole("button", { name: "Close the file" }).click();
    await expect(reader).toHaveCount(0);
    await page.getByRole("button", { name: "Open Handbook.docx" }).click();
    await expect(words(reader, "Every day.")).toBeVisible();
    await expect(words(reader, "Bring a can.")).toBeVisible();
  });
});
