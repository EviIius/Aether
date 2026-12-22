import { goAhead, openAttachmentPicker } from "./helpers";
import {
  test,
  expect,
  type Page,
  type APIRequestContext,
} from "@playwright/test";

// Invented garden files only (server/tests/fixtures/documents/generate.py).
const fixtures = "../server/tests/fixtures/documents/";

async function setup(request: APIRequestContext) {
  const pending = await (await request.get("/api/attachments/pending")).json();
  for (const item of pending)
    await request.delete(`/api/attachments/${item.id}`);
  const conn = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: conn.id,
      default_model_id: "fake-chat",
      default_preset_id: null,
      auto_title: false,
    },
  });
}

async function attach(page: Page, name: string) {
  const chooser = await openAttachmentPicker(page);
  await chooser.setFiles(fixtures + name);
  const open = page.getByRole("button", { name: `Open ${name}` });
  await expect(open).toBeVisible();
  await open.click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader).toBeVisible();
  await expect(reader.locator(".reader-name")).toContainText(name);
  return reader;
}

test.beforeEach(async ({ page, request }) => {
  await setup(request);
  await page.goto("/");
});

test("Word opens as a page beside the chat, edits save to a copy @smoke", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "garden.docx");
  await expect(page.locator("[data-slot=reader-panel]")).toBeVisible();
  await expect(reader.locator(".reader-status")).toHaveText("Original");
  const intro = reader.locator(".word-page p", { hasText: "Intro with" });
  await expect(intro).toBeVisible();
  await expect(intro.locator("b")).toHaveText("bold words");
  await expect(
    reader.locator(".word-page p", { hasText: "First bullet" }),
  ).toHaveAttribute("data-marker", /./);
  await intro.click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Added by Avery.");
  await expect(reader.locator(".reader-status")).toHaveText("Unsaved changes");
  // Closing asks first, and Cancel keeps the file open with its changes.
  await reader.getByRole("button", { name: "Close the file" }).click();
  await page
    .getByRole("alertdialog", { name: "Close without saving?" })
    .getByRole("button", { name: "Cancel" })
    .click();
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  await expect(reader.locator(".reader-status")).toHaveText("Unsaved changes");
  await page.keyboard.press("ControlOrMeta+s");
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await expect(
    reader.locator(".word-page p", { hasText: "Added by Avery." }),
  ).toBeVisible();
  await expect(
    reader.getByRole("link", { name: "Download garden (edited).docx" }),
  ).toBeVisible();
  // Back to the original removes the copy.
  await reader.getByRole("button", { name: "More for this file" }).click();
  await page.getByRole("menuitem", { name: "Back to the original" }).click();
  await goAhead(page, "Go back");
  await expect(reader.locator(".reader-status")).toHaveText("Original");
  await expect(
    reader.locator(".word-page p", { hasText: "Added by Avery." }),
  ).toHaveCount(0);
});

test("Excel opens as a grid; typing in a cell saves", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "garden.xlsx");
  const grid = reader.getByRole("group", { name: /: cells$/ });
  await expect(grid).toBeVisible();
  await expect(reader.getByRole("tab", { name: "Steps" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(
    reader.locator(".sheet-cell", { hasText: "$25.00" }),
  ).toBeVisible();
  await reader.locator(".sheet-cell", { hasText: "$25.00" }).click();
  await expect(reader.getByLabel("Selected cell")).toHaveText("C2");
  await page.keyboard.type("30");
  const bar = reader.getByRole("textbox", { name: "Contents of C2" });
  await expect(bar).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(reader.getByLabel("Selected cell")).toHaveText("C3");
  await expect(reader.locator(".reader-status")).toHaveText("Unsaved changes");
  await reader.getByRole("button", { name: "Save" }).click();
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await expect(
    reader.locator(".sheet-cell", { hasText: "$30.00" }),
  ).toBeVisible();
});

test("PowerPoint opens as slides; a title edits in place", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "garden.pptx");
  await expect(reader.getByLabel("Slide 1", { exact: true })).toBeVisible();
  const title = reader.locator(".slide-text p", { hasText: "Garden co-op" });
  await expect(title).toBeVisible();
  await title.click();
  await page.keyboard.press("End");
  await page.keyboard.type(" 2027");
  await reader.getByRole("button", { name: "Save" }).click();
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await expect(
    reader.locator(".slide-text p", { hasText: "Garden co-op 2027" }),
  ).toBeVisible();
});

test("PDF pages draw with pdf.js, with text to select", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  const reader = await attach(page, "two-pages.pdf");
  await expect(reader.locator(".pdfViewer .page")).toHaveCount(2);
  await expect(reader.locator(".pdfViewer .page canvas").first()).toBeVisible();
  await expect(reader.locator(".textLayer").first()).toContainText(
    "silver orchard",
  );
  await expect(reader.getByText("1 / 2")).toBeVisible();
  await expect(
    reader.getByRole("button", { name: "Highlight" }),
  ).toHaveAttribute("aria-pressed", "false");
  expect(
    errors.filter((text) => /Content Security Policy/i.test(text)),
  ).toEqual([]);
});

test("on a phone the reader fills the screen and the page reflows", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const reader = await attach(page, "garden.docx");
  await expect(page.locator("[data-slot=reader-panel]")).toHaveCount(0);
  await expect(reader.locator(".word-frame")).toHaveAttribute(
    "data-reflow",
    "true",
  );
  const box = await reader.boundingBox();
  expect(box!.width).toBeGreaterThanOrEqual(388);
  await reader.getByRole("button", { name: "Close the file" }).click();
  await expect(reader).toHaveCount(0);
});
