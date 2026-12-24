import { goAhead, openAttachmentPicker, settle } from "./helpers";
import { test, expect, type APIRequestContext } from "@playwright/test";

// Invented garden files only (server/tests/fixtures/documents/generate.py).
const fixtures = "../server/tests/fixtures/documents/";

async function clear(request: APIRequestContext) {
  for (const item of await (await request.get("/api/docs")).json())
    await request.delete(`/api/docs/${item.id}`);
  const pending = await (await request.get("/api/attachments/pending")).json();
  for (const item of pending)
    await request.delete(`/api/attachments/${item.id}`);
}

test.beforeEach(async ({ request }) => clear(request));

test("a blank document is made in Files, typed into and saves itself @smoke", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByRole("link", { name: "Files", exact: true }).click();
  await expect(page).toHaveURL(/\/files$/);
  const files = page.getByRole("region", { name: "Files" });
  await expect(files).toContainText("Nothing here yet");
  await files.getByRole("button", { name: "Blank document" }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.locator(".reader-name")).toContainText(
    "Untitled document.docx",
  );
  await expect(reader.locator(".reader-status")).toHaveText("In Files");
  await reader.locator(".word-page p").first().click();
  await page.keyboard.type("Garden plan for May");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Plots open on the first Saturday.");
  await expect(reader.locator(".reader-status")).toHaveText("Saving…");
  await expect(reader.locator(".reader-status")).toHaveText("Saved");
  // It's there when it's opened the next time.
  await page.reload();
  await files
    .getByRole("button", { name: "Open Untitled document.docx" })
    .click();
  await expect(reader.locator(".word-page p")).toHaveText([
    "Garden plan for May",
    "Plots open on the first Saturday.",
  ]);
  // Back to the original is for copies of other files, not your own.
  await reader.getByRole("button", { name: "More for this file" }).click();
  await expect(
    page.getByRole("menuitem", { name: "Back to the original" }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");
  const row = files
    .getByRole("listitem")
    .filter({ hasText: "Untitled document" });
  await expect(row).toContainText(/Document · Today/);
  await row.getByRole("button", { name: /More for/ }).click();
  await page.getByRole("menuitem", { name: "Rename" }).click();
  const name = files.getByRole("textbox", { name: /New name for/ });
  await name.fill("Garden plan");
  await name.press("Enter");
  await expect(
    files.getByRole("button", { name: "Open Garden plan.docx" }),
  ).toBeVisible();
});

test("a blank presentation gets slides added, moved and removed", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/files");
  await page.getByRole("button", { name: "Blank presentation" }).click();
  const reader = page.locator("[data-slot=reader]");
  const title = reader.locator(".slide-text[data-prompt='Click to add title']");
  await expect(title).toHaveAttribute("data-empty", "");
  await title.click();
  await page.keyboard.type("Garden co-op");
  await expect(title).not.toHaveAttribute("data-empty", "");
  /** What's done with a slide is in its menu. */
  const slide = async (number: number, what: string | RegExp) => {
    await reader
      .getByRole("button", { name: `Slide ${number}`, exact: true })
      .click();
    return page.getByRole("menuitem", { name: what });
  };
  await (await slide(1, "New slide after it")).click();
  await expect(reader.locator(".slide")).toHaveCount(2);
  await expect(
    reader.getByRole("button", { name: /^Slide 2 of 2/ }),
  ).toBeVisible();
  // What was typed was saved first.
  await expect(reader.locator(".slide").first()).toContainText("Garden co-op");
  const second = reader.locator(".slide").nth(1);
  await expect(second.locator(".slide-text")).toHaveCount(2);
  await second.locator(".slide-text").first().click();
  await page.keyboard.type("Plots");
  await (await slide(2, "Move up")).click();
  await expect(reader.locator(".slide").first()).toContainText("Plots");
  await expect(reader.locator(".reader-status")).toHaveText("Saved");
  await (await slide(1, "Delete slide 1")).click();
  await goAhead(page, "Delete");
  await expect(reader.locator(".slide")).toHaveCount(1);
  await expect(reader.locator(".slide").first()).toContainText("Garden co-op");
  await expect(await slide(1, "Delete slide 1")).toBeDisabled();
});

test("a blank spreadsheet takes values like Excel", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/files");
  await page.getByRole("button", { name: "Blank spreadsheet" }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.getByRole("tab", { name: "Sheet1" })).toBeVisible();
  await reader.getByRole("group", { name: /: cells$/ }).focus();
  await page.keyboard.type("Plot");
  await page.keyboard.press("Tab");
  await page.keyboard.type("25%");
  await page.keyboard.press("Enter");
  await expect(reader.locator(".reader-status")).toHaveText("Saved");
  await expect(
    reader.locator(".sheet-cell", { hasText: "Plot" }),
  ).toBeVisible();
  await expect(reader.locator(".sheet-cell", { hasText: "25%" })).toBeVisible();
});

test("files come in by upload, and from any file the reader opens", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  const chooser = await openAttachmentPicker(page);
  await chooser.setFiles(fixtures + "garden.xlsx");
  await page.getByRole("button", { name: "Open garden.xlsx" }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.locator(".reader-status")).toHaveText("Original");
  await reader.getByRole("button", { name: "More for this file" }).click();
  await page.getByRole("menuitem", { name: "Keep a copy in Files" }).click();
  await expect(reader.locator(".reader-status")).toHaveText("In Files");
  await page.getByRole("link", { name: "Files", exact: true }).click();
  const files = page.getByRole("region", { name: "Files" });
  await expect(
    files.getByRole("button", { name: "Open garden.xlsx" }),
  ).toHaveAttribute("aria-current", "true");
  await files
    .getByLabel("Upload files")
    .setInputFiles(fixtures + "two-pages.pdf");
  await expect(reader.locator(".reader-name")).toContainText("two-pages.pdf");
  await expect(reader.locator(".pdfViewer .page")).toHaveCount(2);
  await expect(files.getByRole("listitem")).toHaveCount(2);
  const row = files.getByRole("listitem").filter({ hasText: "two-pages.pdf" });
  await row.getByRole("button", { name: /More for/ }).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await expect(
    page.getByRole("alertdialog", { name: "Delete “two-pages.pdf”?" }),
  ).toBeVisible();
  await goAhead(page, "Delete");
  await expect(files.getByRole("listitem")).toHaveCount(1);
  await expect(reader).toHaveCount(0);
});

test("on a phone, Files is two across and a file opens full screen", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/files");
  const cards = page.locator(".files-new-card");
  await expect(cards).toHaveCount(4);
  await settle(page); // The page is still moving into place.
  const [first, second, third] = await Promise.all(
    [0, 1, 2].map(async (i) => (await cards.nth(i).boundingBox())!),
  );
  expect(Math.round(first.y)).toBe(Math.round(second.y));
  expect(third.y).toBeGreaterThan(first.y);
  await page.getByRole("button", { name: "Blank document" }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader).toBeVisible();
  expect((await reader.boundingBox())!.width).toBeGreaterThanOrEqual(388);
  await reader.getByRole("button", { name: "Close the file" }).click();
  await expect(
    page.getByRole("button", { name: "Open Untitled document.docx" }),
  ).toBeVisible();
});
