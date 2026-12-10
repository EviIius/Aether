import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Invented pages from the fake runtime (server/tests/pages); Aether's own browser runs
// headless on the test server.
const START = "http://127.0.0.1:18080/pages/form.html";

test.afterEach(async ({ request }) => {
  await request.post("/api/browser/close", { data: {} });
  await request.patch("/api/settings", {
    data: { "browser.enabled": false, "browser.sites": [] },
  });
});

test("Jake lists a site, the model drafts the page, and only his taps type and press @smoke", async ({
  page,
  request,
}) => {
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-tools",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": false,
    },
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("button", { name: "Websites", exact: true }).click();
  await settings
    .getByRole("switch", { name: /Let Aether fill forms on these sites/ })
    .click();
  await settings
    .getByLabel("Add a site by the address where you start")
    .fill(START);
  await expect(settings).toContainText("Aether may use 127.0.0.1.");
  await settings.getByRole("button", { name: "Add", exact: true }).click();
  await expect(
    settings.getByRole("button", { name: "Open 127.0.0.1" }),
  ).toBeEnabled();
  await settings.getByRole("button", { name: "Open 127.0.0.1" }).click();

  const sheet = page.getByRole("dialog", { name: "Aether's browser" });
  await expect(sheet).toBeVisible();
  await expect(
    sheet.getByRole("img", { name: /The page as it looks now/ }),
  ).toBeVisible();
  const buttons = sheet.getByRole("region", { name: "Buttons on this page" });
  await expect(buttons.getByRole("button", { name: "Continue" })).toBeVisible();
  await expect(buttons).toContainText(
    '"Submit" finishes something: press it yourself at the Mac',
  );
  await expect(
    buttons.getByRole("button", { name: "Submit application" }),
  ).toHaveCount(0);
  await expect(sheet).toContainText(
    "Type these yourself at the Mac: Social Security number, Password.",
  );
  await page.keyboard.press("Escape");

  // A chat of its own, so nothing left in the home composer by other tests rides along.
  const chat = await (
    await request.post("/api/chats", {
      data: {
        connection_id: connection.id,
        model_id: "fake-tools",
        web_enabled: false,
      },
    })
  ).json();
  // Files other tests uploaded but never sent would ride along in the composer.
  for (const item of (await (
    await request.get("/api/attachments/pending")
  ).json()) as { id: string }[])
    await request.delete(`/api/attachments/${item.id}`);
  await page.goto("/c/" + chat.id);
  await page.locator(".composer textarea").fill("#agent:page Fill this page.");
  await page.getByRole("button", { name: "Send message" }).click();
  const card = page.getByRole("region", {
    name: "Review values for Garden plot application",
  });
  await expect(card).toBeVisible();
  await expect(card).toContainText("you press the page's buttons yourself");
  await expect(card).toContainText(
    "Type these yourself at the Mac: Social Security number, Password.",
  );
  await expect(card.getByLabel("Full name", { exact: true })).toHaveValue(
    "Avery Stone",
  );
  await card.getByLabel("Full name", { exact: true }).fill("Avery Q. Stone");
  await card
    .getByRole("checkbox", { name: "Type Email", exact: true })
    .uncheck();
  await card.getByRole("button", { name: "Type into page" }).click();
  const typed = page.getByRole("region", {
    name: "Typed into Garden plot application",
  });
  await expect(typed).toContainText(
    "Typed 4 values into Garden plot application",
  );
  await expect(page.getByTestId("agent-activity").first()).toContainText(
    "Drafted values for the page",
  );

  await typed.getByRole("button", { name: "Show the page" }).click();
  await expect(sheet).toBeVisible();
  await sheet
    .getByRole("region", { name: "Buttons on this page" })
    .getByRole("button", { name: "Continue" })
    .click();
  await expect(sheet).toContainText("127.0.0.1/pages/step2.html");
  await expect(sheet).toContainText(
    "Type these yourself at the Mac: Card number.",
  );

  const log = await (await request.get("/api/activity")).json();
  const mine = log.items.filter(
    (i: { client: string | null }) => i.client === "Aether's browser",
  );
  expect(mine.map((i: { tool: string }) => i.tool)).toEqual([
    "press",
    "type_into_page",
  ]);
});

for (const width of [390, 1280])
  for (const theme of ["light", "dark"])
    test(`website form states on /design are accessible at ${width} ${theme}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (value) => localStorage.setItem("workbench-theme", value),
        theme,
      );
      await page.goto("/design?websites");
      const section = page.getByRole("region", { name: "Website forms" });
      await expect(section).toBeVisible();
      await expect(
        section.getByRole("region", {
          name: "Review values for Garden plot application",
        }),
      ).toContainText("1 value is marked to check");
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(overflow).toBeLessThanOrEqual(0);
      const audit = await new AxeBuilder({ page })
        .include(".design-page")
        .analyze();
      expect(
        audit.violations.map(
          (v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 80)}`,
        ),
      ).toEqual([]);
    });
