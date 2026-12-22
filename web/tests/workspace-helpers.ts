import { expect, type Page } from "@playwright/test";
import { openSettingsPane } from "./helpers";

export async function openSidebar(page: Page) {
  if (
    !(await page
      .getByRole("navigation", { name: "Workspace", exact: true })
      .isVisible())
  )
    await page
      .getByRole("button", { name: "Open sidebar", exact: true })
      .click();
}
/** The pictures page: out of the sidebar, opened from Settings › Data. */
export async function openPictures(page: Page) {
  await openSidebar(page);
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const settings = page.getByRole("dialog", { name: "Settings", exact: true });
  await openSettingsPane(settings, "Data");
  await settings.getByRole("button", { name: "Open pictures" }).click();
  await expect(page).toHaveURL(/\/images$/);
}
