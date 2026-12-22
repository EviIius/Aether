import { test, expect, type APIRequestContext } from "@playwright/test";
import { settle } from "./helpers";

/** Two finished chats with invented titles, in words no other test uses. */
async function chats(request: APIRequestContext) {
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-chat",
      auto_title: false,
      "web.default_on": false,
    },
  });
  const made: string[] = [];
  for (const title of ["Zucchini plan for the beds", "Xylophone repair list"]) {
    const chat = await (
      await request.post("/api/chats", {
        data: { connection_id: connection.id, model_id: "fake-chat" },
      })
    ).json();
    await request.patch(`/api/chats/${chat.id}`, { data: { title } });
    const sent = await request.post(`/api/chats/${chat.id}/messages`, {
      data: { content: "Synthetic question" },
    });
    expect(sent.status()).toBe(202);
    await expect
      .poll(
        async () =>
          (
            await (await request.get(`/api/chats/${chat.id}`)).json()
          ).messages.at(-1)?.status,
      )
      .toBe("complete");
    made.push(chat.id);
  }
  return made;
}

test("search finds a chat from its first letters, and Enter opens it @smoke", async ({
  page,
  request,
}) => {
  const [zucchini, xylophone] = await chats(request);
  try {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");
    const nav = page.getByRole("navigation", { name: "Chat history" });
    const search = nav.getByRole("textbox", { name: "Search history" });
    for (const typed of ["zuc", "zucch", "zucchin"]) {
      await search.fill(typed);
      await expect(nav.locator(".chat-row")).toHaveCount(1);
      await expect(nav.locator(".chat-row")).toContainText("Zucchini plan");
    }
    await search.press("Enter");
    await expect(page).toHaveURL(`/c/${zucchini}`);
    await expect(page.locator(".topbar-title")).toHaveText(
      "Zucchini plan for the beds",
    );
    await search.press("Escape");
    await expect(search).toHaveValue("");
    await expect(
      nav.getByRole("link", { name: "Xylophone repair list" }),
    ).toBeVisible();
  } finally {
    for (const id of [zucchini, xylophone])
      await request.delete(`/api/chats/${id}`);
  }
});

test("on a phone the menu slides the page aside, with New chat and Settings by the thumb", async ({
  page,
  request,
}) => {
  const [zucchini, xylophone] = await chats(request);
  try {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/c/${zucchini}`);
    await page.getByRole("button", { name: "Open sidebar" }).click();
    const menu = page.getByRole("dialog", { name: "Chat history" });
    await expect(menu).toBeVisible();
    await expect(page.locator(".app-shell")).toHaveAttribute(
      "data-side-open",
      "true",
    );
    await settle(page);
    // The page has moved to the right, and part of it still shows.
    const main = (await page.locator(".app-main").boundingBox())!;
    const over = (await menu.boundingBox())!;
    expect(main.x).toBeGreaterThan(0);
    expect(over.width).toBeLessThanOrEqual(330);
    for (const place of [
      menu.getByRole("button", { name: "Settings", exact: true }),
      menu.getByRole("link", { name: "New chat", exact: true }),
    ]) {
      const box = (await place.boundingBox())!;
      expect(box.height).toBeGreaterThanOrEqual(44);
      expect(box.y).toBeGreaterThan(740);
    }
    // The keyboard's Search key only puts the keyboard away here.
    const search = menu.getByRole("textbox", { name: "Search history" });
    await search.fill("xylo");
    await expect(menu.locator(".chat-row")).toHaveCount(1);
    await search.press("Enter");
    await expect(search).not.toBeFocused();
    await expect(page).toHaveURL(`/c/${zucchini}`);
    await menu.getByRole("link", { name: "Xylophone repair list" }).click();
    await expect(page).toHaveURL(`/c/${xylophone}`);
    await expect(menu).toHaveCount(0);
    await expect(page.locator(".app-shell")).not.toHaveAttribute(
      "data-side-open",
      "true",
    );
  } finally {
    for (const id of [zucchini, xylophone])
      await request.delete(`/api/chats/${id}`);
  }
});

test("on a phone an answer's ⋯ opens a sheet with its files and how it was made", async ({
  page,
  request,
}) => {
  const [zucchini, xylophone] = await chats(request);
  try {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/c/${zucchini}`);
    const more = page.getByRole("button", { name: "More actions" });
    await more.click();
    const sheet = page.getByRole("dialog", { name: "This answer" });
    await expect(
      sheet.getByRole("link", { name: "Download as Word document" }),
    ).toHaveAttribute("href", /\/download\?format=docx$/);
    await expect(
      sheet.getByRole("button", { name: "Try again with fake-vision" }),
    ).toBeVisible();
    await expect(sheet.locator(".answer-facts")).toContainText("tokens/s");
    await settle(page);
    await sheet.getByRole("button", { name: "Close actions" }).click();
    await expect(sheet).toHaveCount(0);
    await expect(more).toBeFocused();
  } finally {
    for (const id of [zucchini, xylophone])
      await request.delete(`/api/chats/${id}`);
  }
});
