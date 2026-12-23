import AxeBuilder from "@axe-core/playwright";
import { devices, expect, test, type Page } from "@playwright/test";
import { fakeAppURL } from "../test-runtime";
import { openSettingsPane, settle } from "./helpers";

const HOME = "https://mini.example";
const state = (more: object = {}) => ({
  ready: true,
  address: `${HOME}/api/share`,
  notifies: true,
  shortcuts: [
    { id: "files", name: "Ask Aether", question: "What would you like?" },
    {
      id: "links",
      name: "Ask Aether about a page",
      question: "What would you like?",
    },
  ],
  ...more,
});
async function open(page: Page, more?: object) {
  await page.route("**/api/share", (route) =>
    route.fulfill({ json: state(more) }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  const settings = page.getByRole("dialog", { name: "Settings" });
  await openSettingsPane(settings, "iPhone");
  return settings;
}
const accessible = async (page: Page) =>
  expect(
    (await new AxeBuilder({ page }).include(".settings-dialog").analyze())
      .violations,
  ).toEqual([]);

test("what's shared from a phone is asked in a chat of its own", async ({
  page,
}) => {
  const { request } = page.context();
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-tools",
      new_chat_model: "fixed",
    },
  });
  // As a Shortcut sends it: no page, no origin.
  const shared = await request.post(`${fakeAppURL}/api/share`, {
    multipart: {
      text: "Set the posts first, then the rails.",
      ask: "What comes last?",
    },
  });
  expect(await shared.json()).toEqual({
    ok: true,
    said: "On it. The answer will be in Aether.",
  });
  await page.goto("/");
  await page
    .getByRole("link", { name: /What comes last\?/ })
    .first()
    .click();
  await expect(page.locator(".prose-answer")).toBeVisible();
  await expect(
    page.getByText("“Set the posts first, then the rails.”").first(),
  ).toBeVisible();
});

test("on a computer the two Shortcuts are files to open", async ({ page }) => {
  const settings = await open(page, { notifies: false });
  await expect(
    settings.getByRole("link", { name: "Add Ask Aether", exact: true }),
  ).toHaveAttribute("href", "/api/share/files.shortcut");
  await expect(
    settings.getByRole("link", { name: "Add Ask Aether about a page" }),
  ).toHaveAttribute("href", "/api/share/links.shortcut");
  await settings.getByText("Something didn't work?").click();
  await expect(settings.getByText(`${HOME}/api/share`)).toBeVisible();
  await accessible(page);
  await settings.getByRole("button", { name: "Turn on" }).click();
  await expect(
    settings.getByRole("region", { name: "Notifications" }),
  ).toBeVisible();
});

test("a computer that can't make them says how to", async ({ page }) => {
  const settings = await open(page, {
    ready: false,
    address: "http://127.0.0.1:8787/api/share",
  });
  await expect(settings.getByRole("link", { name: /^Add/ })).toHaveCount(0);
  await expect(settings.getByText("Only a Mac can make these")).toBeVisible();
  await expect(settings.getByText("Your iPhone can't reach")).toBeVisible();
  await accessible(page);
});

test.describe("on an iPhone", () => {
  const { userAgent } = devices["iPhone 15"];
  test.use({ userAgent, viewport: { width: 390, height: 844 } });
  test("Shortcuts opens and adds them", async ({ page }) => {
    await page.route("**/api/share", (route) =>
      route.fulfill({ json: state() }),
    );
    await page.goto("/");
    await page.getByRole("button", { name: "Open sidebar" }).click();
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    const settings = page.getByRole("dialog", { name: "Settings" });
    await openSettingsPane(settings, "iPhone");
    const add = settings.getByRole("link", { name: "Add Ask Aether about" });
    const url = new URL((await add.getAttribute("href"))!);
    expect(url.protocol).toBe("shortcuts:");
    expect(url.searchParams.get("url")).toBe(
      `${HOME}/api/share/links.shortcut`,
    );
    expect(url.searchParams.get("name")).toBe("Ask Aether about a page");
    // The whole row is the button.
    await settle(page);
    const box = (await settings
      .locator(".inset-row", { hasText: "Ask Aether about a page" })
      .boundingBox())!;
    expect(box.height).toBeGreaterThanOrEqual(44);
    const hit = await page.evaluate(
      ([x, y]) =>
        document.elementFromPoint(x!, y!)?.closest("a")?.getAttribute("href"),
      [box.x + 20, box.y + 12],
    );
    expect(hit).toBe(await add.getAttribute("href"));
    await accessible(page);
  });
});
