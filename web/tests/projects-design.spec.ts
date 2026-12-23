import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdir, writeFile } from "node:fs/promises";
import { settle } from "./helpers";

/* Every state of projects and of the backups (design/ProjectsPreview.tsx), without serious
   accessibility problems, on a phone and a computer, light and dark. */
const SHEETS = [
  "New project",
  "New project for a chat",
  "Name and icon",
  "Instructions",
  "Files sheet",
  "Paste text",
  "From the Library",
];
const states = [
  "Projects",
  "Chats of a project",
  "Empty project",
  "Loading chats",
  "Chat error",
  "No projects",
  "Loading projects",
  "Projects error",
  "Project menu",
  "Search result",
  "Move menu",
  "Project page",
  "New project page",
  "Files coming in",
  "Page loading",
  "Project gone",
  ...SHEETS,
  "Backup ready",
  "No backup",
  "Backup warning",
  "Backup loading",
  "Backup error",
  "Backing up",
];
for (const width of [390, 1440])
  for (const theme of ["light", "dark"])
    test(`projects design ${width} ${theme}`, async ({ page, browserName }) => {
      test.setTimeout(90_000);
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/design?organize");
      await page.getByRole("button", { name: theme, exact: true }).click();
      const dir = "../artifacts/projects";
      await mkdir(dir, { recursive: true });
      const results = [];
      for (const state of states) {
        await page.getByRole("button", { name: state, exact: true }).click();
        // Unfolded once, the project stays that way in the states after it.
        if (state === "Chats of a project")
          await page
            .getByRole("button", { name: "Show the chats of Garden co-op" })
            .click();
        if (state === "Project menu")
          await page
            .getByRole("button", { name: "Actions for project Garden co-op" })
            .click();
        if (state === "Move menu") {
          await page
            .getByRole("button", { name: "Actions for Invented lantern chat" })
            .click();
          await page.getByRole("menuitem", { name: "Move to project" }).click();
        }
        const sheet = SHEETS.includes(state);
        if (sheet) await expect(page.getByRole("dialog")).toBeVisible();
        else if (!state.endsWith("menu"))
          await page
            .locator('[data-slot="organization-fixture"]')
            .scrollIntoViewIfNeeded();
        await settle(page);
        const scan = await new AxeBuilder({ page }).analyze();
        const bad = scan.violations.filter((v) =>
          ["serious", "critical"].includes(v.impact!),
        );
        expect(bad, state).toEqual([]);
        await page.screenshot({
          path: `${dir}/${state.toLowerCase().replaceAll(/[^a-z0-9]+/g, "-")}-${width}-${theme}-${browserName}-fake.png`,
          fullPage: true,
        });
        results.push({ state, seriousCritical: bad.length });
        if (sheet || state.endsWith("menu")) {
          await page.keyboard.press("Escape");
          await page.keyboard.press("Escape");
          if (sheet) await expect(page.getByRole("dialog")).toBeHidden();
        }
      }
      await writeFile(
        `${dir}/axe-${width}-${theme}-${browserName}-fake.json`,
        JSON.stringify(results, null, 2),
      );
    });
