import { openSettingsPane, settle } from "./helpers";
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdir } from "node:fs/promises";

for (const width of [320, 390, 768, 1440]) {
  for (const theme of ["light", "dark"]) {
    test(`settings, picker focus and context constraints ${width} ${theme}`, async ({
      page,
      request,
    }) => {
      const connection = (
        await (await request.get("/api/connections")).json()
      )[0];
      await request.patch("/api/settings", {
        data: {
          default_connection_id: connection.id,
          default_model_id: "fake-chat",
          "appearance.theme": theme,
        },
      });
      await request.put("/api/models/prefs", {
        data: {
          connection_id: connection.id,
          model_id: "fake-chat",
          context_length: 16384,
        },
      });
      await page.setViewportSize({ width, height: 844 });
      await page.goto("/");
      if (width < 640)
        await page.evaluate(() => {
          document.documentElement.style.setProperty("--safe-area-top", "47px");
          document.documentElement.style.setProperty(
            "--safe-area-bottom",
            "34px",
          );
        });
      await page.getByRole("button", { name: "Choose model" }).click();
      await expect(
        page.getByRole("gridcell", { name: /fake-chat/ }),
      ).toBeVisible();
      await page
        .locator('[data-slot="drawer-content"]')
        .evaluateAll(async (elements) => {
          await Promise.all(
            elements.flatMap((element) =>
              element
                .getAnimations()
                .map((animation) => animation.finished.catch(() => {})),
            ),
          );
        });
      const picker = page.locator(
        width < 640
          ? '[data-slot="drawer-content"]'
          : '[data-slot="popover-content"]',
      );
      await expect(picker).toBeInViewport({ ratio: 1 });
      if (width < 640)
        await expect(
          page.getByRole("button", { name: "Close model picker" }),
        ).toBeInViewport({ ratio: 1 });
      await expect(
        page.getByRole("button", { name: "Manage models…", exact: true }),
      ).toBeInViewport({ ratio: 1 });
      // The search box appears only once there are enough models to need it, but the
      // keyboard finds one from the start on a computer.
      const search = page.getByRole("combobox", { name: "Search models" });
      if (width < 640) await expect(search).toHaveCount(0);
      else await expect(search).toBeFocused();
      await mkdir("../artifacts/phase-2", { recursive: true });
      await settle(page);
      await page.screenshot({
        path: `../artifacts/phase-2/review-picker-${width}-${theme}.png`,
      });
      if (width < 640)
        await page.getByRole("button", { name: "Close model picker" }).click();
      else await page.keyboard.press("Escape");
      await page
        .getByRole("button", { name: "Chat controls", exact: true })
        .click();
      const controls = page.getByRole("region", {
        name: "Chat controls",
      });
      await expect(
        controls.getByRole("button", { name: "64K", exact: true }),
      ).toHaveCount(0);
      await expect(
        controls.getByRole("button", { name: "32K", exact: true }),
      ).toHaveCount(0);
      const context = controls.getByRole("spinbutton", {
        name: "Context length",
      });
      await expect(context).toHaveAttribute("max", "16384");
      const status = controls.locator(".ctl-status");
      await context.fill("65536");
      await expect(status).toHaveText("Fix the marked value to save it");
      await expect(context).toHaveAttribute("aria-invalid", "true");
      await controls.getByRole("button", { name: "Undo", exact: true }).click();
      await expect(context).toHaveValue("16384");
      await expect(context).toHaveAttribute("aria-invalid", "false");
      await expect(status).toHaveText("Changes save themselves");
      await page.getByRole("button", { name: "Close chat controls" }).click();
      await page.keyboard.press("Control+,");
      const settings = page.getByRole("dialog", {
        name: "Settings",
        exact: true,
      });
      const close = settings.getByRole("button", { name: "Close settings" });
      const phone = width < 640;
      // A phone opens on the list of sections; a computer on the last section.
      if (phone)
        await expect(
          settings.getByRole("region", { name: "Engine" }),
        ).toBeVisible();
      else
        await expect(
          settings.locator('nav [aria-current="page"]'),
        ).toBeInViewport({ ratio: 1 });
      for (const pane of [
        "Connections",
        "Models",
        "Web search",
        "Transcription",
        "Meeting notes",
        "Memory",
        "Websites",
        "Appearance",
        "Data",
        "Notifications",
        "Connected apps",
        "iPhone",
        "Keyboard shortcuts",
        "About",
      ]) {
        await openSettingsPane(settings, pane);
        if (phone)
          await expect(
            settings.getByRole("button", { name: "Back to Settings" }),
          ).toBeVisible();
        else
          await expect(
            settings.getByRole("button", { name: pane, exact: true }),
          ).toHaveAttribute("aria-current", "page");
        await settings
          .locator(phone ? ".settings-body" : "nav")
          .evaluate(async (element) => {
            await Promise.all(
              element
                .getAnimations({ subtree: true })
                .map((animation) => animation.finished.catch(() => {})),
            );
          });
        await expect(close).toBeInViewport({ ratio: 1 });
        const bounds = await close.boundingBox();
        expect(bounds!.y).toBeGreaterThanOrEqual(width < 640 ? 47 : 0);
        expect(bounds!.y + bounds!.height).toBeLessThan(844);
        const section = settings.locator(`section[aria-label="${pane}"]`);
        if (!phone)
          await expect(
            settings.getByRole("button", { name: pane, exact: true }),
          ).toBeInViewport({ ratio: 1 });
        expect(await section.evaluate((element) => element.scrollTop)).toBe(0);
        await section.evaluate(async (element) => {
          await Promise.all(
            element
              .getAnimations()
              .map((animation) => animation.finished.catch(() => {})),
          );
        });
        expect(
          await section.evaluate((el) => el.scrollWidth <= el.clientWidth),
        ).toBeTruthy();
        if ([390, 1440].includes(width)) await settle(page);
        await page.screenshot({
          path: `../artifacts/phase-2/review-settings-${pane.toLowerCase()}-${width}-${theme}.png`,
        });
        await section.evaluate((element) => {
          element.scrollTop = element.scrollHeight;
        });
      }
      await settle(page);
      const audit = await new AxeBuilder({ page }).analyze();
      expect(
        audit.violations.filter((item) =>
          ["serious", "critical"].includes(item.impact ?? ""),
        ),
      ).toEqual([]);
      await close.click();
      await expect(settings).toHaveCount(0);
    });
  }
}

for (const width of [390, 1440]) {
  test(`switching an existing chat loads and reports the selected model ${width}`, async ({
    page,
    request,
  }) => {
    const connection = (
      await (await request.get("/api/connections")).json()
    )[0];
    await request.post("/api/models/unload", {
      data: { connection_id: connection.id, model_id: "fake-reasoning" },
    });
    const chat = await (
      await request.post("/api/chats", {
        data: { connection_id: connection.id, model_id: "fake-chat" },
      })
    ).json();
    await page.setViewportSize({ width, height: 844 });
    await page.route("**/api/models/load", async (route) => {
      const response = await route.fetch();
      // Hold the control response to make the real loading state observable.
      await new Promise((resolve) => setTimeout(resolve, 1000));
      await route.fulfill({ response });
    });
    await page.goto("/c/" + chat.id);
    await page.getByRole("button", { name: "Choose model" }).click();
    await page.getByRole("gridcell", { name: /fake-reasoning/ }).click();
    await expect(
      page.getByRole("button", { name: "Choose model" }),
    ).toContainText("fake-reasoning");
    await expect(
      page.getByRole("status").filter({ hasText: "Loading…" }),
    ).toBeVisible();
    await expect(
      page.getByText("fake-reasoning loaded", { exact: true }),
    ).toBeVisible();
    await page.reload();
    await expect(
      page.getByRole("button", { name: "Choose model" }),
    ).toContainText("fake-reasoning");
    await page.getByRole("button", { name: "Choose model" }).click();
    const selected = page.getByRole("gridcell", { name: /fake-reasoning/ });
    await expect(selected).toContainText("Loaded");
    const thinks = page.getByRole("switch", { name: "Thinking", exact: true });
    await expect(thinks).toBeChecked();
    await thinks.click();
    await expect(thinks).not.toBeChecked();
  });
}
