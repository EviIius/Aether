import { goAhead, openAttachmentPicker, settle } from "./helpers";
import { test, expect, type APIRequestContext } from "@playwright/test";

// Invented garden files only (server/tests/fixtures/documents/generate.py).
const fixtures = "../server/tests/fixtures/documents/";

async function clear(request: APIRequestContext) {
  await request.delete("/api/files/design");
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

test("one of your presentations is the design of new ones, until you stop using it", async ({
  page,
  request,
}) => {
  await request.post("/api/docs", {
    data: { kind: "slides", name: "Larch fences" },
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/files");
  const files = page.getByRole("region", { name: "Files" });
  const tile = files.locator(".files-new-card[data-kind=slides]");
  await expect(tile.locator("svg")).toBeVisible();
  await files.getByRole("button", { name: /^More for Larch/ }).click();
  await page
    .getByRole("menuitem", { name: "Use its design for new ones" })
    .click();
  const line = files.locator(".files-design");
  await expect(line).toContainText(
    "New presentations have the design of Larch fences",
  );
  // The tile shows how one begins.
  await expect(tile.locator(".slide-surface")).toContainText("Your title here");
  await expect(tile).toHaveAccessibleName("Blank presentation");

  // Its slides can be looked at, and copied; there's nothing to type into.
  await line.getByRole("button", { name: "See it" }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.locator(".reader-status")).toHaveText(
    "What new presentations look like",
  );
  const slides = reader.locator(".slides-deck .slide-surface");
  await expect(slides.nth(1)).toContainText("Named things stand on cards");
  await expect(reader.locator("[contenteditable=true]")).toHaveCount(0);
  await expect(reader.getByRole("button", { name: /^Ask about/ })).toHaveCount(
    0,
  );
  // The small one on the tile is as wide as that is now, with the file open beside it.
  const [small, own] = await Promise.all(
    [".reader-thumb", ".slide-surface"].map((one) =>
      tile.locator(one).boundingBox(),
    ),
  );
  expect(Math.abs(small!.width - own!.width)).toBeLessThan(1);
  await reader.getByRole("button", { name: "More for this file" }).click();
  await expect(page.getByRole("menuitem")).toHaveText(["Keep a copy in Files"]);
  await page.keyboard.press("Escape");
  await reader.getByRole("button", { name: "Close the file" }).click();

  // From an open one it's the same.
  await files.getByRole("button", { name: "Open Larch fences.pptx" }).click();
  await reader.getByRole("button", { name: "More for this file" }).click();
  await expect(
    page.getByRole("menuitem", { name: "Use its design for new ones" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await line.getByRole("button", { name: "Stop using it" }).click();
  await expect(line).toHaveCount(0);
  await expect(tile.locator("svg")).toBeVisible();
  expect(await (await request.get("/api/files/design")).json()).toEqual({
    design: null,
  });
});
