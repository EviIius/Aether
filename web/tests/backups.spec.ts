import { test, expect } from "@playwright/test";
for (const width of [390, 1440]) {
  test(`5C backup status manual backup and failure remains usable ${width}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    if (width < 640)
      await page
        .getByRole("button", { name: "Open sidebar", exact: true })
        .click();
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    await page.getByRole("button", { name: "Data", exact: true }).click();
    const section = page.getByRole("region", { name: "Database backups" });
    await expect(section).toContainText(/Last backup:/);
    await expect(section).toContainText("Attachment files are not included");
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route("**/api/backup", async (route) => {
      if (route.request().method() === "POST") {
        await gate;
        await route.continue();
      } else await route.continue();
    });
    await section
      .getByRole("button", { name: "Back up now", exact: true })
      .click();
    await expect(
      section.getByRole("button", { name: "Backing up…", exact: true }),
    ).toBeDisabled();
    release();
    await expect(
      section.getByRole("button", { name: "Back up now", exact: true }),
    ).toBeEnabled();
    await page.unroute("**/api/backup");
    await page.route("**/api/backup", async (route) => {
      if (route.request().method() === "POST")
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            last_at: null,
            count: 0,
            bytes: 0,
            warning:
              "Backup skipped: not enough free disk space. Free space and try again.",
          }),
        });
      else await route.continue();
    });
    await section
      .getByRole("button", { name: "Back up now", exact: true })
      .click();
    await expect(section.getByRole("alert")).toContainText(
      "not enough free disk space",
    );
    await expect(
      section.getByRole("button", { name: "Back up now", exact: true }),
    ).toBeEnabled();
  });
}
