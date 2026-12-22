import { enterImageMode, openTools } from "./helpers";
import { test, expect, type Page } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./helpers";
import { openPictures } from "./workspace-helpers";

async function chatModel(page: Page) {
  await page.getByRole("button", { name: "Choose model", exact: true }).click();
  await page.getByPlaceholder("Search models…").fill("fake-chat");
  await page
    .locator('[data-slot="model-choice"]')
    .filter({ hasText: "fake-chat" })
    .first()
    .click();
  await expect(
    page.getByRole("textbox", { name: "Message fake-chat", exact: true }),
  ).toBeEnabled();
}

test("Composer image acceptance retry preserves seed/key, saving and unsent chat", async ({
  page,
}) => {
  await page.goto("/");
  await chatModel(page);
  const message = page.getByRole("textbox", {
    name: "Message fake-chat",
    exact: true,
  });
  await message.fill("Synthetic unsent chat draft");
  const bodies: Record<string, unknown>[] = [];
  let chatCalls = 0;
  page.on("request", (request) => {
    if (
      request.method() === "POST" &&
      (new URL(request.url()).pathname.endsWith("/api/chats") ||
        /\/api\/chats\/[^/]+\/messages$/.test(new URL(request.url()).pathname))
    )
      chatCalls++;
  });
  await page.route("**/api/chats/*/images", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    bodies.push(route.request().postDataJSON());
    if (bodies.length === 1) {
      await route.fetch();
      await route.abort("failed");
    } else await route.continue();
  });
  await openTools(page);
  const createImage = page.getByRole("menuitem", {
    name: "Create image",
    exact: true,
  });
  const target = await createImage.boundingBox();
  // A menu row for a mouse; phones get a sheet with taller ones.
  expect(target?.width).toBeGreaterThanOrEqual(200);
  expect(target?.height).toBeGreaterThanOrEqual(36);
  await createImage.click();
  await expect(message).not.toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "Seed", exact: true }),
  ).not.toBeVisible();
  await page
    .getByRole("textbox", { name: "Image prompt", exact: true })
    .fill("Synthetic composer circle");
  await page.getByRole("button", { name: "Create image", exact: true }).click();
  await expect(
    page
      .getByRole("alert")
      .filter({ hasText: /Failed to fetch|Load failed|NetworkError/ }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Create image", exact: true }).click();
  await expect.poll(() => bodies.length).toBe(2);
  expect(bodies[1]).toEqual(bodies[0]);
  expect(Number.isInteger((bodies[0].seeds as number[])[0])).toBe(true);
  expect((bodies[0].seeds as number[])[0]).toBeGreaterThanOrEqual(0);
  expect((bodies[0].seeds as number[])[0]).toBeLessThanOrEqual(4294967295);
  const job = page.locator('[data-slot="image-turn"]').last();
  await expect(
    job.getByRole("button", { name: "Save image", exact: true }),
  ).toBeVisible();
  const scan = await new AxeBuilder({ page }).analyze();
  expect(
    scan.violations.filter((v) =>
      ["critical", "serious"].includes(v.impact ?? ""),
    ),
  ).toEqual([]);
  await job.getByRole("button", { name: "Save image", exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: "Save image", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Close image save", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Leave image mode", exact: true })
    .click();
  await expect(message).toHaveValue("Synthetic unsent chat draft");
  await expect(message).toBeFocused();
  expect(chatCalls).toBe(1); // Approved: the image is now a saved chat turn.
  await openPictures(page);
  await page.goBack();
  await expect(message).toHaveValue("Synthetic unsent chat draft");
});

test("Image cancellation stays in composer and Images returns to the same saved chat @smoke", async ({
  page,
  request,
  browserName,
}) => {
  const connection = (await (await request.get("/api/connections")).json())[0];
  const response = await request.post("/api/chats", {
    data: { connection_id: connection.id, model_id: "fake-chat" },
  });
  const chat = await response.json();
  await page.goto(`/c/${chat.id}`);
  const message = page.getByRole("textbox", {
    name: "Message fake-chat",
    exact: true,
  });
  await message.fill("Synthetic saved-chat draft");
  await enterImageMode(page);
  await page
    .getByRole("textbox", { name: "Image prompt", exact: true })
    .fill("Synthetic cancellable composer #slow");
  await page.getByRole("button", { name: "Create image", exact: true }).click();
  const job = page.locator('[data-slot="image-turn"]').last();
  await job.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(
    job.locator("div[role=status]").filter({ hasText: "Cancelled" }),
  ).toBeVisible();
  await settle(page);
  const dir = "../artifacts/composer-workflows/browser/composer";
  await mkdir(dir, { recursive: true });
  await page.screenshot({
    path: `${dir}/cancel-${browserName}-fake.png`,
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Leave image mode", exact: true })
    .click();
  await openPictures(page);
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`/c/${chat.id}$`));
  await expect(message).toHaveValue("Synthetic saved-chat draft");
});
