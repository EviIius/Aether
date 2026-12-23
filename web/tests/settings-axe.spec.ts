import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./helpers";

/** Every Settings pane passes axe, with no finding of any impact, in four looks. */

const PANES = [
  "Connections",
  "Models",
  "Presets",
  "Web search",
  "Library",
  "Transcription",
  "Dictation",
  "Voice",
  "Meeting notes",
  "Memory",
  "Websites",
  "Appearance",
  "Notifications",
  "iPhone",
  "Keyboard shortcuts",
  "Data",
  "Activity",
  "Connected apps",
  "About",
];

test.afterEach(async ({ request }) => {
  await request.patch("/api/settings", {
    data: { "appearance.theme": "system" },
  });
});

for (const [palette, theme] of [
  ["midnight", "dark"],
  ["cobalt", "light"],
  ["cobalt", "dark"],
  ["industrial", "dark"],
]) {
  test(`settings panes pass axe in ${palette} ${theme}`, async ({
    page,
    request,
  }) => {
    await request.patch("/api/settings", {
      data: { "appearance.theme": theme },
    });
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");
    await page.evaluate(async (palette) => {
      const path = "/src/stores/ui.ts";
      const { useUI } = await import(path);
      useUI.getState().set({ palette });
    }, palette);
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    const settings = page.getByRole("dialog", { name: "Settings" });
    const found: string[] = [];
    for (const pane of PANES) {
      await settings.getByRole("button", { name: pane, exact: true }).click();
      await expect(
        settings.locator(`section[aria-label="${pane}"]`),
      ).toBeVisible();
      await settle(page);
      const audit = await new AxeBuilder({ page })
        .include('[role="dialog"]')
        .analyze();
      for (const v of audit.violations)
        found.push(
          `${pane}: ${v.id} (${v.impact}) ${v.nodes
            .slice(0, 2)
            .map((n) => n.html.slice(0, 90))
            .join(" | ")}`,
        );
    }
    expect(found).toEqual([]);
  });
}
