import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The test server reads an invented site (server/tests/test_library_sites.py), never the web.
test("a site is read into the Library and can be removed", async ({
  page,
  request,
}) => {
  for (const site of await (await request.get("/api/library/sites")).json())
    await request.delete(`/api/library/sites/${site.id}`);
  await page.goto("/");
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings", exact: true });
  await settings.getByRole("button", { name: "Library", exact: true }).click();
  const section = settings.getByRole("region", { name: "Sites and feeds" });
  await section.getByRole("button", { name: "Add a site or feed" }).click();

  const dialog = page.getByRole("dialog", { name: "Add a site or feed" });
  await expect(dialog.getByRole("button", { name: "A site" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  const read = dialog.getByRole("button", { name: "Read this site" });
  await expect(read).toBeDisabled();
  await dialog
    .getByRole("textbox", { name: "Page to start from" })
    .fill("https://lanterns.example/");
  expect(
    (await new AxeBuilder({ page }).include('[role="dialog"]').analyze())
      .violations,
  ).toEqual([]);
  await read.click();
  await expect(dialog).toBeHidden();

  // Read in the background; the row follows along until it's done.
  await expect(section.getByText("Invented lanterns")).toBeVisible({
    timeout: 15_000,
  });
  await expect(section.getByText(/Site · 3 pages · read /)).toBeVisible({
    timeout: 15_000,
  });
  const files = settings.getByRole("region", { name: "Library files" });
  await expect(files.getByText("History.md")).toBeVisible();

  await section
    .getByRole("button", { name: "Actions for Invented lanterns" })
    .click();
  await page.getByRole("menuitem", { name: "Remove" }).click();
  const confirm = page.getByRole("dialog", {
    name: "Remove Invented lanterns?",
  });
  await expect(confirm).toContainText("its 3 pages leave your Library");
  await confirm.getByRole("button", { name: "Remove" }).click();
  await expect(section.getByText("Invented lanterns")).toBeHidden();
  await expect(files.getByText("History.md")).toBeHidden();
});
