import { expect, test, type Locator } from "@playwright/test";
import { settle } from "./helpers";

/** How close a popup comes to the edge of the screen. */
async function distance(popup: Locator) {
  await expect(popup).toBeVisible();
  await settle(popup.page());
  return popup.evaluate((element) => {
    const box = element.getBoundingClientRect();
    return Math.min(
      box.left,
      box.top,
      innerWidth - box.right,
      innerHeight - box.bottom,
    );
  });
}

for (const width of [320, 390, 700, 1440])
  test(`the context card is all on the screen and adds up ${width}`, async ({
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
        new_chat_model: "fixed",
      },
    });
    await request.put("/api/models/prefs", {
      data: {
        connection_id: connection.id,
        model_id: "fake-chat",
        context_length: 16384,
        params: {},
      },
    });
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/");
    await page
      .locator(".composer textarea")
      .fill("An invented sentence about garden beds. ".repeat(40));
    await page.locator(".composer-context").click();
    const card = page.getByRole("dialog", { name: "Context", exact: true });
    const near = await distance(card);
    if (width < 640) {
      // A sheet along the bottom, as wide as the phone.
      expect(near).toBe(0);
      expect(await distance(card.locator(".context-card dl"))).toBeGreaterThan(
        12,
      );
    } else expect(near).toBeGreaterThanOrEqual(8);
    const parts = await card.locator("dd").allInnerTexts();
    expect(parts).toHaveLength(3);
    expect(
      parts.reduce((sum, part) => sum + Number(part.replaceAll(",", "")), 0),
    ).toBe(16384);
    await page.keyboard.press("Escape");
    await expect(card).toHaveCount(0);
    await expect(page.locator(".composer-context")).toBeFocused();
  });

for (const width of [320, 390])
  test(`the Library's choice of files is all on the screen ${width}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/design?library-answers");
    await page
      .getByRole("button", { name: "Choose Library collections" })
      .click({ timeout: 25_000 });
    expect(
      await distance(page.getByRole("dialog", { name: "Library scope" })),
    ).toBeGreaterThanOrEqual(8);
  });

test("a table's edge fades only while there's more of it to the right", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const connection = (await (await request.get("/api/connections")).json())[0];
  const chat = await (
    await request.post("/api/chats", {
      data: { connection_id: connection.id, model_id: "fake-chat" },
    })
  ).json();
  const row = (cells: string[]) => `| ${cells.join(" | ")} |`;
  const table = (...rows: string[][]) =>
    [
      row(rows[0]!),
      row(rows[0]!.map(() => "---")),
      ...rows.slice(1).map(row),
    ].join("\n");
  // Up to three columns fit a phone; four of them don't.
  const long = "An invented reason, long enough to need its room";
  await request.post(`/api/chats/${chat.id}/messages`, {
    data: {
      content: `#planner:${table(["Day", "High", "Sky"], ["Today", "61°", "Clear"])}\n\nAnd a wide one:\n\n${table(["Day", "Morning", "Noon", "Evening"], ["Today", long, long, long])}`,
    },
  });
  await page.goto(`/c/${chat.id}`);
  const tables = page.locator('[data-streamdown="table-wrapper"]');
  await expect(tables).toHaveCount(2);
  await expect(tables.nth(0)).not.toHaveAttribute("data-more");
  await expect(tables.nth(1)).toHaveAttribute("data-more");
  await page
    .locator('[data-streamdown="table-wrapper"] > div:has(> table)')
    .nth(1)
    .evaluate((scroller) => scroller.scrollTo(scroller.scrollWidth, 0));
  await expect(tables.nth(1)).not.toHaveAttribute("data-more");
  await request.delete(`/api/chats/${chat.id}`);
});
