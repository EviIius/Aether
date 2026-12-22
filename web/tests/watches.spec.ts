import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

import { fakeAppURL } from "../test-runtime";

/** Watches, on an invented shop and invented news (server/tests/invented_shop.py). */

const BIKE = "https://larch.example/bikes/larch-250";
const WISH = "Let me know when the Larch 250 is back in stock";

const shop = (request: APIRequestContext, more: Record<string, string>) =>
  request.post(`${fakeAppURL}/tests/shop?${new URLSearchParams(more)}`);
const reset = async (request: APIRequestContext) => {
  for (const task of await (await request.get("/api/routines")).json())
    await request.delete(`/api/routines/${task.id}`);
  await shop(request, {
    stock: "OutOfStock",
    price: "3690.00",
    problem: "",
    seconds: "0",
  });
};
test.beforeEach(({ request }) => reset(request));
test.afterEach(({ request }) => reset(request));

const watches = async (request: APIRequestContext) =>
  (await (await request.get("/api/routines")).json()).filter(
    (task: { kind: string }) => task.kind === "watch",
  );
/** A watch made without the app, its first look over. */
async function made(request: APIRequestContext, more = {}) {
  const response = await request.post("/api/watches", {
    data: { settings: { what: WISH, url: BIKE, ...more }, every: 60 },
  });
  expect(response.status()).toBe(201);
  const { id } = await response.json();
  await expect
    .poll(async () => (await watches(request))[0].watch.now)
    .toBe("Out of stock, $3,690");
  await expect
    .poll(async () => (await watches(request))[0].last_status)
    .toBe("complete");
  return (await watches(request)).find((w: { id: string }) => w.id === id);
}
async function clean(page: Page, selector: string) {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect?.getTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => {})),
    ),
  );
  const { violations } = await new AxeBuilder({ page })
    .include(selector)
    .analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}
const box = (page: Page) => page.getByRole("textbox", { name: /^Message/ });
const send = (page: Page) =>
  page.getByRole("button", { name: "Send message" }).click();

for (const width of [390, 1440])
  test(`a wish typed as a message becomes a watch, and says when it happens ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 860 });
    await page.goto("/");
    const offer = page.getByRole("button", { name: "Watch for this" });
    await box(page).fill("Tell me when the French Revolution started");
    await expect(offer).toBeHidden();
    await box(page).fill(`${WISH} ${BIKE}`);
    await expect(offer).toBeVisible();
    await clean(page, ".composer");
    await offer.click();
    await expect(offer).toBeHidden();
    const chip = page.locator('[data-slot="message-tool"]');
    await expect(chip).toHaveText("Watch");
    await expect(box(page)).toBeFocused();
    await send(page);

    await expect(page).toHaveURL(/\/c\/\w+$/);
    const thread = page.getByTestId("thread");
    await expect(thread).toContainText(
      "I'm watching larch.example for this. Right now: Out of stock, $3,690.",
    );
    await expect(thread.locator('[data-slot="sent-with"]')).toHaveText("Watch");
    await expect(
      thread.getByRole("button", { name: "Regenerate answer" }),
    ).toHaveCount(0);
    const header = page.getByRole("button", { name: "Watching: Every hour" });
    await expect(header).toBeVisible();
    await header.click();
    await expect(page.getByRole("menu")).toContainText("Out of stock, $3,690");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toBeHidden();

    // It's back, and the open chat says so by itself. Seen here, it doesn't wait on Home.
    await shop(request, { stock: "InStock", price: "3590.00" });
    await header.click();
    await page.getByRole("menuitem", { name: "Look now" }).click();
    const told = thread.getByRole("article", { name: "assistant message" });
    await expect(told).toHaveCount(2, { timeout: 10_000 });
    await expect(told.last()).toContainText("Back in stock. The Larch 250 is");
    await expect(told.last().locator('[data-slot="watch-told"]')).toHaveText(
      /^\d+:\d\d [AP]M$/,
    );
    await clean(page, '[data-testid="thread"]');
    await expect
      .poll(async () => (await (await request.get("/api/inbox")).json()).count)
      .toBe(0);
  });

for (const width of [390, 1440])
  test(`what a watch told waits on Home and stands first on its page ${width}`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 860 });
    const watch = await made(request);
    await shop(request, { stock: "InStock" });
    await request.post(`/api/watches/${watch.id}/look`);
    const count = async () =>
      (await (await request.get("/api/inbox")).json()).count;
    await expect.poll(count).toBe(1);

    await page.goto("/scheduled");
    const row = page
      .getByRole("region", { name: "Watching" })
      .locator('[data-slot="scheduled-watch"]');
    await expect(row).toContainText("Back in stock · just now");
    await row.locator(".task-open").click();
    await expect(row.getByRole("link", { name: /First look$/ })).toBeVisible();
    await clean(page, ".scheduled");

    await page.goto("/");
    const waiting = page.getByRole("region", { name: /^Waiting for you/ });
    await expect(waiting).toContainText("Back in stock");
    await expect(waiting).toContainText("Told you just now");
    await clean(page, '[data-slot="waiting"]');
    await waiting.getByRole("link", { name: /^Open/ }).click();
    await expect(page).toHaveURL(/\/c\/\w+#m-\w+$/);
    await expect(page.locator('[data-slot="watch-told"]')).toBeInViewport();
    await expect.poll(count).toBe(0);

    // Elsewhere in the app it's said there, at once: someone there gets no notification.
    const look = async (stock: string, now: string) => {
      await shop(request, { stock });
      await request.post(`/api/watches/${watch.id}/look`);
      await expect
        .poll(async () => (await watches(request))[0].watch.now)
        .toContain(now);
    };
    await look("OutOfStock", "Out of stock");
    await page.goto("/scheduled");
    await expect(row).toContainText("Out of stock");
    await row.locator(".task-open").click();
    await shop(request, { stock: "InStock" });
    await row.getByRole("button", { name: "Look now" }).click();
    const note = page.locator("[data-sonner-toast]", {
      hasText: "Back in stock",
    });
    await expect(note).toBeVisible({ timeout: 10_000 });
    await expect(note.getByRole("button", { name: "Open" })).toBeVisible();

    // Over again before it was seen, the item says so; put away without opening it.
    await look("OutOfStock", "Out of stock");
    await page.goto("/");
    await expect(waiting).toContainText("Now: Out of stock, $3,690");
    await waiting.getByRole("button", { name: /^Dismiss/ }).click();
    await expect(waiting).toBeHidden();
    expect(await count()).toBe(0);
  });

for (const width of [390, 1440])
  test(`a watch is made, changed, paused and removed on the Scheduled page ${width}`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 860 });
    await page.goto("/scheduled");
    const main = page.getByRole("region", { name: "Scheduled", exact: true });
    await main
      .getByRole("button", { name: /^Tell me when it happens/ })
      .click();
    const sheet = page.getByRole("dialog", { name: "New watch" });
    const start = sheet.getByRole("button", { name: "Start watching" });
    const words = sheet.getByRole("textbox", {
      name: "What should Aether tell you about?",
    });
    const address = sheet.getByRole("textbox", { name: "Address of the page" });
    await expect(start).toBeDisabled();
    await expect(sheet).toContainText("Without an address it follows the news");
    // An address among the words moves to its field once it's all there.
    await words.pressSequentially(`${WISH}: ${BIKE}`);
    await expect(address).toHaveValue("");
    await words.press("Tab");
    await expect(address).toHaveValue(BIKE);
    await expect(words).toHaveValue(WISH);
    await expect(sheet).toContainText("Looks at larch.example");
    await clean(page, '[role="dialog"]');
    // One that isn't on the public web is refused, and nothing typed is lost.
    await address.fill("https://localhost/admin");
    await start.click();
    await expect(page.getByText(/doesn't look like a public/)).toBeVisible();
    await address.fill("larch.example/bikes/larch-250");
    await sheet.getByRole("button", { name: "Every 15 minutes" }).click();
    await start.click();
    await expect(page).toHaveURL(/\/c\/\w+$/);
    await expect(page.getByTestId("thread")).toContainText(
      "I'll look every 15 minutes",
    );

    await page.goto("/scheduled");
    const row = main.locator('[data-slot="scheduled-watch"]');
    await expect(row).toContainText("Out of stock, $3,690 · just now");
    await row.locator(".task-open").click();
    await shop(request, { seconds: "1.5" });
    await row.getByRole("button", { name: "Look now" }).click();
    await expect(row).toContainText("Looking now");
    await expect(row).toContainText("Out of stock, $3,690", {
      timeout: 10_000,
    });
    await shop(request, { seconds: "0" });

    await row.getByRole("button", { name: "Edit" }).click();
    const edit = page.getByRole("dialog", { name: "Edit watch" });
    await edit.getByRole("button", { name: "Once a day" }).click();
    await edit.getByRole("switch", { name: "Only tell me once" }).click();
    await edit.getByRole("button", { name: "Save", exact: true }).click();
    await expect(edit).toBeHidden();
    await expect(row).toContainText("Once a day");
    await expect(row).toContainText("Tells you once");

    await row.getByRole("switch").click();
    await expect(row).toContainText("Paused");
    await expect
      .poll(async () => (await watches(request))[0].enabled)
      .toBe(false);
    await clean(page, ".scheduled");
    await row.getByRole("button", { name: /^Stop watching for/ }).click();
    await page
      .getByRole("alertdialog")
      .getByRole("button", { name: "Stop watching" })
      .click();
    await expect(row).toHaveCount(0);
    expect(await watches(request)).toEqual([]);
  });

test("a wish sent as a question is offered to be watched, in the same chat", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await box(page).fill(WISH);
  await send(page);
  const offer = page.getByRole("region", { name: "Watch for this" });
  await expect(offer).toBeVisible();
  const chat = page.url();
  await offer.getByRole("button", { name: "Watch", exact: true }).click();
  await expect(page.getByTestId("thread")).toContainText(
    "I'm watching the news on",
  );
  await expect(offer).toBeHidden();
  expect(page.url()).toBe(chat);
  expect(await watches(request)).toHaveLength(1);

  // Its name typed out counts as picked, and in the same chat it's a change.
  await box(page).fill(`@Watch tell me when it's under $3,000 ${BIKE}`);
  await send(page);
  await expect(page.getByTestId("thread")).toContainText(
    "I'm watching larch.example for this.",
  );
  const [watch, ...others] = await watches(request);
  expect(others).toEqual([]);
  expect(watch.watch.what).toBe("Tell me when it's under $3,000");
  expect(watch.watch.url).toBe(BIKE);
});

test("a chat with a scheduled task can't watch too, and says why", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await box(page).fill("Hello");
  await send(page);
  await expect(page).toHaveURL(/\/c\/\w+$/);
  const chat = page.url().split("/").pop();
  await request.put(`/api/chats/${chat}/routine`, {
    data: {
      prompt: "Hello again",
      schedule: { days: [0], time: "07:00", tz: "UTC" },
    },
  });
  await page.reload();
  await box(page).fill("@watch");
  const entry = page.getByRole("option", { name: /^Watch/ });
  await expect(entry).toContainText("This chat has a scheduled task");
  await expect(entry).toHaveAttribute("aria-disabled", "true");
  await box(page).fill(WISH);
  await expect(
    page.getByRole("button", { name: "Watch for this" }),
  ).toBeHidden();
});
