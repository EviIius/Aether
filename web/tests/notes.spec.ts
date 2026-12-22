import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("meeting notes turn on from Settings › Meeting notes @smoke", async ({
  page,
  request,
}) => {
  await request.patch("/api/settings", { data: { "notes.auto": false } });
  await page.goto("/");
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings
    .getByRole("button", { name: "Meeting notes", exact: true })
    .click();
  const group = settings.getByRole("region", { name: "Meeting notes" });
  const toggle = group.getByRole("switch");
  await expect(toggle).not.toBeChecked();
  await toggle.click();
  await expect(toggle).toBeChecked();
  await expect
    .poll(
      async () =>
        (await (await request.get("/api/settings")).json())["notes.auto"],
    )
    .toBe(true);
  await settings
    .getByRole("button", { name: "Notifications", exact: true })
    .click();
  await expect(
    settings.getByRole("switch", { name: /^Meeting notes are ready/ }),
  ).toBeChecked();
  await request.patch("/api/settings", { data: { "notes.auto": false } });
});

test("the Meeting notes chip asks for notes and opens the file picker", async ({
  page,
}) => {
  await page.goto("/");
  const chooser = page.waitForEvent("filechooser");
  await page
    .getByRole("button", { name: "Meeting notes", exact: true })
    .click();
  await (
    await chooser
  ).setFiles({
    name: "garden-co-op-standup.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(
      "Avery: the seed order goes out Friday. Blake: I'll book the van.",
    ),
  });
  await expect(page.locator(".composer textarea")).toHaveValue(
    "Make detailed notes from the attached transcript, with flows, as a Word document.",
  );
  await expect(
    page.getByText("garden-co-op-standup.txt").first(),
  ).toBeVisible();
});

test("names and terms for notes are saved from Settings › Meeting notes", async ({
  page,
  request,
}) => {
  await request.patch("/api/settings", { data: { "notes.terms": "" } });
  await page.goto("/");
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings
    .getByRole("button", { name: "Meeting notes", exact: true })
    .click();
  const group = settings.getByRole("region", { name: "Meeting notes" });
  const terms = group.getByRole("textbox", { name: "Names and terms" });
  await expect(group.getByText("0 entries")).toBeVisible();
  await terms.fill(
    '# Garden co-op\nAvery: runs the budget (heard as "Avary")\nSEEDBNK: the seed bank',
  );
  await expect(group.getByText("2 entries")).toBeVisible();
  await terms.blur();
  await expect
    .poll(
      async () =>
        (await (await request.get("/api/settings")).json())["notes.terms"],
    )
    .toContain('Avery: runs the budget (heard as "Avary")');
  await request.patch("/api/settings", { data: { "notes.terms": "" } });
});

for (const width of [390, 1280])
  for (const theme of ["light", "dark"])
    test(`meeting notes on /design are accessible at ${width} ${theme}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (value) => localStorage.setItem("workbench-theme", value),
        theme,
      );
      await page.goto("/design");
      const section = page.getByRole("region", {
        name: "Meeting notes states",
      });
      await section.scrollIntoViewIfNeeded();
      await expect(
        section
          .getByRole("link", { name: "2026-12-06 15.04 Weekly sync" })
          .first(),
      ).toBeVisible();
      await expect(section).toContainText("42 min");
      await expect(section).toContainText(
        "A recording that's no longer in Aether",
      );
      await expect(section).toContainText("Writing now…");
      await expect(section).toContainText(
        "Couldn't write · Notes need a model that runs on this Mac.",
      );
      await section.screenshot({
        animations: "disabled",
        path: `../artifacts/notes/notes-${width}-${theme}.png`,
      });
      const violations = (
        await new AxeBuilder({ page })
          .include('[aria-label="Meeting notes states"]')
          .analyze()
      ).violations.filter((v) =>
        ["serious", "critical"].includes(v.impact ?? ""),
      );
      expect(violations).toEqual([]);
    });
