import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdir } from "node:fs/promises";
import { addMenu, closeTools, openTools, settle } from "./helpers";

const directory = "../artifacts/add-menu";
const sizes = [
  { name: "phone", width: 390, height: 844 },
  { name: "small-phone", width: 320, height: 568 },
  { name: "landscape", width: 844, height: 390 },
  { name: "keyboard", width: 390, height: 360 },
  { name: "desktop", width: 1440, height: 900 },
];

for (const size of sizes)
  for (const theme of ["light", "dark"] as const)
    test(`the + menu fits ${size.name} ${theme} and everything in it can be reached`, async ({
      page,
    }, info) => {
      const phone = size.width < 640;
      await page.setViewportSize(size);
      await page.emulateMedia({ colorScheme: theme });
      await page.goto("/design?attachments");
      await page
        .getByRole("button", { name: "Preview empty", exact: true })
        .click();
      if (size.name === "keyboard")
        await page.evaluate(() => {
          // Exercise the existing visual-viewport/safe-area constraint, not a
          // claim that desktop automation opens a physical iPhone keyboard.
          const css = document.documentElement.style;
          css.setProperty("--viewport-h", "280px");
          css.setProperty("--safe-area-top", "32px");
          css.setProperty("--safe-area-bottom", "16px");
        });
      const button = page.getByRole("button", {
        name: "Add files and tools",
        exact: true,
      });
      // The design catalogue is a long document. Place its composer at the
      // visible bottom like the app, rather than centring it during scrolling.
      await button.evaluate((el) => el.scrollIntoView({ block: "end" }));
      await openTools(page);
      const menu = addMenu(page);
      const box = (await menu.boundingBox())!;
      if (phone) {
        // A sheet from the bottom edge, never taller than the screen.
        expect(box.x).toBe(0);
        expect(box.width).toBe(size.width);
        expect(box.y).toBeGreaterThanOrEqual(0);
        expect(box.y + box.height).toBeGreaterThanOrEqual(size.height - 1);
        await expect(
          menu.getByRole("button", { name: "Close", exact: true }),
        ).toBeInViewport({ ratio: 1 });
      } else {
        const anchor = (await button.boundingBox())!;
        expect(box.x).toBeGreaterThanOrEqual(7);
        expect(box.x + box.width).toBeLessThanOrEqual(size.width - 7);
        expect(box.y).toBeGreaterThanOrEqual(7);
        expect(box.y + box.height).toBeLessThanOrEqual(anchor.y - 4);
        expect(box.height).toBeLessThanOrEqual(380);
      }
      const rows = phone
        ? menu.locator(".drawer-row")
        : menu.locator('[role="menuitem"], [role="menuitemcheckbox"]');
      expect(await rows.count()).toBeGreaterThanOrEqual(5);
      for (const row of await rows.all()) {
        await row.scrollIntoViewIfNeeded();
        await expect(row).toBeInViewport({ ratio: 0.99 });
        const bounds = (await row.boundingBox())!;
        expect(bounds.height).toBeGreaterThanOrEqual(phone ? 44 : 36);
        expect(
          await row.evaluate((el) => el.scrollWidth <= el.clientWidth),
        ).toBe(true);
      }
      await mkdir(directory, { recursive: true });
      await page.screenshot({
        path: `${directory}/add-${size.name}-${theme}-${info.project.name}-synthetic.png`,
      });
      if (size.name === "phone" || size.name === "desktop") {
        await settle(page);
        const result = await new AxeBuilder({ page }).analyze();
        expect(
          result.violations.filter((v) =>
            ["serious", "critical"].includes(v.impact ?? ""),
          ),
        ).toEqual([]);
      }
      await closeTools(page);
      await expect(button).toBeFocused();
    });
