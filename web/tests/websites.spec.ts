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

  const sheet = page.getByRole("complementary", { name: "Aether's browser" });
  await expect(sheet).toBeVisible();
  await expect(
    sheet.getByRole("img", { name: /The page, live/ }),
  ).toBeVisible();
  // Beside the chat on a computer: the page fills the panel, its buttons fold below.
  await sheet
    .getByRole("button", { name: /Buttons and links on this page/ })
    .click();
  const buttons = sheet.getByRole("region", { name: "Buttons on this page" });
  await expect(buttons.getByRole("button", { name: "Continue" })).toBeVisible();
  const edge = sheet.getByRole("separator", {
    name: "Resize the browser panel",
  });
  const before = Number(await edge.getAttribute("aria-valuenow"));
  await edge.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(edge).toHaveAttribute("aria-valuenow", String(before + 24));
  await buttons.getByRole("button", { name: "Submit application" }).click();
  const ask = page.getByRole("alertdialog", {
    name: "Press “Submit application”?",
  });
  await expect(ask).toBeVisible();
  await ask.getByRole("button", { name: "Don't press" }).click();
  await expect(ask).toBeHidden();
  await expect(sheet).toContainText(
    "Type these yourself: Social Security number, Password.",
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
    "Type these yourself in Aether's browser: Social Security number, Password.",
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

  // Typing brought the browser up beside the chat; the chat stays usable next to it.
  await expect(sheet).toBeVisible();
  await expect(page.locator(".composer textarea")).toBeVisible();
  await page.getByRole("button", { name: "Aether's browser" }).click();
  await expect(sheet).toBeHidden();
  await typed.getByRole("button", { name: "Show the page" }).click();
  await expect(sheet).toBeVisible();
  await sheet
    .getByRole("button", { name: /Buttons and links on this page/ })
    .click();
  await sheet
    .getByRole("region", { name: "Buttons on this page" })
    .getByRole("button", { name: "Continue" })
    .click();
  await expect(sheet).toContainText("127.0.0.1/pages/step2.html");
  await expect(sheet).toContainText("Type these yourself: Card number.");

  const log = await (await request.get("/api/activity")).json();
  const mine = log.items.filter(
    (i: { client: string | null }) => i.client === "Aether's browser",
  );
  expect(mine.map((i: { tool: string }) => i.tool)).toEqual([
    "press",
    "type_into_page",
  ]);
});

test("Jake signs in and sends from the live view, and his password goes nowhere else", async ({
  page,
  browser,
  request,
}) => {
  const start = "http://127.0.0.1:18080/pages/signin.html";
  const secret = "violet-trellis-8841";
  await request.patch("/api/settings", {
    data: {
      "browser.enabled": true,
      "browser.sites": [{ host: "127.0.0.1", start }],
    },
  });
  await page.setViewportSize({ width: 1280, height: 1200 });
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("button", { name: "Websites", exact: true }).click();
  await settings.getByRole("button", { name: "Open 127.0.0.1" }).click();
  const sheet = page.getByRole("complementary", { name: "Aether's browser" });
  const live = sheet.locator('[data-slot="browser-live"][data-live="yes"]');
  await expect(live).toBeVisible();

  // Where the fields are: the same page laid out in a window of the live view's size.
  const width = Number(await live.getAttribute("data-width"));
  const height = Number(await live.getAttribute("data-height"));
  const twin = await browser.newPage({ viewport: { width, height } });
  await twin.goto(start);
  const middle = async (selector: string) => {
    const box = (await twin.locator(selector).boundingBox())!;
    const rect = (await live.boundingBox())!;
    return {
      x: rect.x + ((box.x + box.width / 2) * rect.width) / width,
      y: rect.y + ((box.y + box.height / 2) * rect.width) / width,
    };
  };
  const tap = async (selector: string) => {
    const at = await middle(selector);
    await page.mouse.click(at.x, at.y);
  };

  await tap("#user");
  await expect(sheet).toContainText("Typing into Username");
  const field = sheet.locator("#browser-type");
  await field.fill("avery");
  await sheet.getByRole("button", { name: "Type", exact: true }).click();
  await expect(field).toHaveValue("");
  await sheet.getByRole("button", { name: "Next field" }).click();
  await expect(sheet).toContainText(
    "Typing into Password · hidden, never saved or shown to a model",
  );
  await expect(field).toHaveAttribute("type", "password");
  await field.fill(secret);
  await field.press("Enter");
  await expect(field).toHaveValue("");

  // The wheel over the page scrolls Aether's page (and the picture moves at once).
  const rect = (await live.boundingBox())!;
  await page.mouse.move(rect.x + 40, rect.y + 40);
  await page.mouse.wheel(0, 300);
  await expect
    .poll(
      async () =>
        (
          await (
            await request.post("/api/browser/scroll", {
              data: { x: 10, y: 10, dy: 0 },
            })
          ).json()
        ).scroll,
    )
    .toBeGreaterThan(0);
  await page.mouse.wheel(0, -2000);
  await expect
    .poll(
      async () =>
        (
          await (
            await request.post("/api/browser/scroll", {
              data: { x: 10, y: 10, dy: 0 },
            })
          ).json()
        ).scroll,
    )
    .toBe(0);
  await expect(live.locator("img")).not.toHaveAttribute("style", /translateY/);

  await tap("#send");
  const ask = page.getByRole("alertdialog", { name: "Press “Send message”?" });
  await expect(ask).toBeVisible();
  await ask.getByRole("button", { name: "Press Send message" }).click();
  await expect(
    sheet.getByRole("img", { name: /The page, live: sent/ }),
  ).toBeVisible();
  await twin.close();

  const log = await (await request.get("/api/activity")).json();
  expect(JSON.stringify(log)).not.toContain(secret);
  expect(log.items[0]).toMatchObject({
    tool: "tap",
    summary: "Send message",
    detail: "You confirmed it first.",
    client: "Aether's browser",
  });
  await expect(page.locator("body")).not.toContainText(secret);
});

test("In the Aether app on the Mac, the panel holds the app's own browser view", async ({
  page,
  request,
}) => {
  const start = "http://127.0.0.1:18080/pages/form.html";
  await request.patch("/api/settings", {
    data: {
      "browser.enabled": true,
      "browser.sites": [{ host: "127.0.0.1", start }],
    },
  });
  // The app's bridge, recording where Aether asks it to draw the browser.
  await page.addInitScript(() => {
    const places: unknown[] = [];
    Object.assign(window, {
      places,
      aetherDesktop: {
        version: 1,
        place: (rect: unknown) => places.push(rect),
        focus: () => {},
      },
    });
  });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/");
  await page.getByRole("button", { name: "Aether's browser" }).first().click();
  const panel = page.getByRole("complementary", { name: "Aether's browser" });
  await panel.getByRole("button", { name: "Open 127.0.0.1" }).click();
  const box = panel.getByRole("region", {
    name: /The page in Aether's browser/,
  });
  await expect(box).toBeVisible();
  // No streamed picture or type bar: the real page goes over this box.
  await expect(panel.locator('[data-slot="browser-live"]')).toHaveCount(0);
  await expect(panel.locator("#browser-type")).toHaveCount(0);
  const last = () =>
    page.evaluate(() => {
      const places = (window as unknown as { places: unknown[] }).places;
      return places[places.length - 1] as {
        x: number;
        y: number;
        width: number;
        height: number;
        radius: number;
      } | null;
    });
  await expect
    .poll(async () => (await last())?.width ?? 0)
    .toBeGreaterThan(200);
  const rect = (await box.boundingBox())!;
  const placed = (await last())!;
  expect(Math.abs(placed.x - rect.x)).toBeLessThan(3);
  expect(Math.abs(placed.y - rect.y)).toBeLessThan(3);
  expect(Math.abs(placed.width - rect.width)).toBeLessThan(3);
  expect(placed.radius).toBeGreaterThanOrEqual(0);

  // Settings opens over the page: the view steps aside and a still stands in.
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect.poll(last).toBeNull();
  // (Settings is modal, so the panel is hidden from the accessibility tree meanwhile.)
  await expect(
    page.locator('[data-slot="browser-native"][data-away="yes"] img'),
  ).toHaveAttribute("src", /\/api\/browser\/picture/);
  await page.keyboard.press("Escape");
  await expect
    .poll(async () => (await last())?.width ?? 0)
    .toBeGreaterThan(200);

  // Closing the panel tucks the view away at once.
  await panel.getByRole("button", { name: "Close the browser panel" }).click();
  await expect.poll(last).toBeNull();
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
