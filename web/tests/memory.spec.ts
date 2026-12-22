import { expect, test, type APIRequestContext } from "@playwright/test";

/** Memory: saved only when asked, listed and editable in Settings › Memory. */
async function forgetAll(request: APIRequestContext) {
  for (const item of await (await request.get("/api/memory")).json())
    await request.delete("/api/memory/" + item.id);
}

test.beforeEach(async ({ request }) => {
  await forgetAll(request);
  const connections = await (await request.get("/api/connections")).json();
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connections[0].id,
      default_model_id: "fake-tools",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": false,
      "agent.enabled": true,
      "memory.enabled": true,
      "memory.requires_local": true,
    },
  });
});

test.afterAll(async ({ request }) => {
  await forgetAll(request);
  await request.patch("/api/settings", {
    data: { default_model_id: "fake-chat", new_chat_model: "last_used" },
  });
});

async function askToRemember(page: import("@playwright/test").Page) {
  await page.goto("/");
  await page
    .locator(".composer textarea")
    .fill("#agent:remember Remember that I prefer metric units");
  await page.getByRole("button", { name: "Send message" }).click();
  const answer = page
    .locator("article")
    .filter({ hasText: "Synthetic answer: tap Save below" });
  await expect(answer).toBeVisible({ timeout: 20_000 });
  return answer;
}

for (const width of [390, 1440]) {
  test(`a memory the model suggests is saved only when you tap Save ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const answer = await askToRemember(page);
    const activity = answer.getByTestId("agent-activity");
    await expect(activity).toContainText(
      "Suggested remembering “Prefers metric units”",
    );
    const card = activity.locator('[data-slot="memory-suggestion"]');
    await expect(card).toHaveAttribute("data-state", "pending");
    await expect(card).toContainText("Save to your memory?");
    await expect(card).toContainText("Prefers metric units");
    // Nothing is used before the Save.
    expect(
      (await (await request.get("/api/memory")).json()).map(
        (item: { status: string }) => item.status,
      ),
    ).toEqual(["pending"]);
    await page.screenshot({
      path: `../artifacts/memory/suggested-${width}.png`,
    });
    await card
      .getByRole("button", {
        name: "Save “Prefers metric units” to your memory",
      })
      .click();
    await expect(card).toHaveAttribute("data-state", "saved");
    await expect(card).toContainText("Saved to your memory");

    await page.keyboard.press("Control+,");
    const settings = page.getByRole("dialog", { name: "Settings" });
    await settings.getByRole("button", { name: "Memory", exact: true }).click();
    const pane = settings.locator('section[aria-label="Memory"]');
    const rows = pane.getByRole("listitem");
    await expect(rows).toHaveCount(1);
    await expect(rows).toContainText("Prefers metric units");
    await expect(rows).toContainText(/From (“|a chat)/);

    await pane.getByLabel("New memory").fill("Writes dates as day month year");
    await pane.getByRole("button", { name: "Add", exact: true }).click();
    await expect(rows).toHaveCount(2);
    await expect(rows.first()).toContainText("Added by you");
    await page.screenshot({
      path: `../artifacts/memory/settings-memory-${width}.png`,
    });

    await pane
      .getByRole("button", { name: "Edit “Prefers metric units”" })
      .click();
    await pane.getByLabel("Edit memory").fill("Prefers metric units, always");
    await pane.getByRole("button", { name: "Save", exact: true }).click();
    await expect(pane).toContainText("Prefers metric units, always");

    await pane
      .getByRole("button", { name: "Remove “Writes dates as day month year”" })
      .click();
    await expect(rows).toHaveCount(1);
    expect(
      (await (await request.get("/api/memory")).json()).map(
        (item: { text: string }) => item.text,
      ),
    ).toEqual(["Prefers metric units, always"]);

    const local = pane.getByRole("switch", {
      name: /Only with models on this Mac/,
    });
    await expect(local).toBeChecked();
    const use = pane.getByRole("switch", { name: /Use memory in chats/ });
    await use.click();
    await expect(use).not.toBeChecked();
    await expect(local).toBeDisabled();
    await expect
      .poll(
        async () =>
          (await (await request.get("/api/settings")).json())["memory.enabled"],
      )
      .toBe(false);
  });
}

test("Don't save drops a suggestion; Settings can save one that's waiting", async ({
  page,
  request,
}) => {
  let answer = await askToRemember(page);
  let card = answer.locator('[data-slot="memory-suggestion"]');
  await card
    .getByRole("button", { name: "Don't save “Prefers metric units”" })
    .click();
  await expect(card).toHaveAttribute("data-state", "dismissed");
  await expect(card).toContainText("Not saved");
  expect(await (await request.get("/api/memory")).json()).toEqual([]);

  answer = await askToRemember(page);
  card = answer.locator('[data-slot="memory-suggestion"]');
  await expect(card).toHaveAttribute("data-state", "pending");
  const chat = page.url();
  // Home lists the suggestion under Waiting for you; Settings › Memory has it too.
  await page.goto("/");
  await expect(
    page.getByRole("region", { name: "Waiting for you" }),
  ).toContainText("“Prefers metric units”");
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("button", { name: "Memory", exact: true }).click();
  const pane = settings.locator('section[aria-label="Memory"]');
  await expect(pane).toContainText("Waiting for you · 1");
  await expect(pane).toContainText("Suggested in");
  await pane
    .getByRole("button", { name: "Save “Prefers metric units” to your memory" })
    .click();
  await expect(pane).not.toContainText("Waiting for you");
  await expect(pane.getByRole("listitem")).toContainText(
    "Prefers metric units",
  );
  await page.getByRole("button", { name: "Close settings" }).click();
  await page.goto(chat);
  await expect(card).toHaveAttribute("data-state", "saved");
});
