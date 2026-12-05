import { expect, test } from "@playwright/test";

/** The agent loop against the scripted fake runtime and synthetic web fixtures. */
test.beforeEach(async ({ request }) => {
  const connections = await (await request.get("/api/connections")).json();
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connections[0].id,
      default_model_id: "fake-tools",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": true,
      "agent.enabled": true,
    },
  });
});

test.afterAll(async ({ request }) => {
  await request.patch("/api/settings", {
    data: {
      default_model_id: "fake-chat",
      new_chat_model: "last_used",
      "web.default_on": false,
    },
  });
});

test("the model searches, reads and cites, with each step listed @smoke", async ({
  page,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Choose model" }),
  ).toContainText("fake-tools");
  await page.locator(".composer textarea").fill("Who won the 2021 NBA Finals?");
  await page.getByRole("button", { name: "Send message" }).click();
  const answer = page.locator("article").filter({
    hasText: "Synthetic agent answer",
  });
  await expect(answer).toBeVisible({ timeout: 20_000 });
  const activity = answer.getByTestId("agent-activity");
  await expect(activity).toContainText("Searched the web · read 1 page");
  await activity.getByRole("button", { expanded: false }).first().click();
  const steps = activity.locator('[data-slot="agent-step"]');
  await expect(steps).toHaveCount(2);
  await expect(steps.nth(0)).toContainText(
    "Searched “Who won the 2021 NBA Finals?”",
  );
  await expect(steps.nth(1)).toContainText("Read example.org");
  await expect(
    activity.getByRole("button", { name: "Answer now" }),
  ).toHaveCount(0);

  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("button", { name: "Activity", exact: true }).click();
  const items = settings.locator('[data-slot="activity-item"]');
  await expect(items.first()).toContainText("Read example.org");
  await expect(items.nth(1)).toContainText(
    "Searched “Who won the 2021 NBA Finals?”",
  );
});

test("turning the agent off keeps one search before the answer", async ({
  page,
  request,
}) => {
  await request.patch("/api/settings", { data: { "agent.enabled": false } });
  await page.goto("/");
  await page.locator(".composer textarea").fill("Who won the 2021 NBA Finals?");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(
    page.locator("article").filter({ hasText: "Synthetic web answer" }),
  ).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("search-activity")).toBeVisible();
  await expect(page.getByTestId("agent-activity")).toHaveCount(0);
});

test("an answer without tools offers Search anyway", async ({ page }) => {
  await page.goto("/");
  await page.locator(".composer textarea").fill("#agent:direct hello");
  await page.getByRole("button", { name: "Send message" }).click();
  const reply = page
    .locator("article")
    .filter({ hasText: "Synthetic direct answer without tools." });
  await expect(reply).toBeVisible({ timeout: 20_000 });
  await expect(reply.getByTestId("agent-no-tools")).toContainText(
    "Answered without searching",
  );
  await expect(
    reply.getByRole("button", { name: "Search anyway" }),
  ).toBeVisible();
});

test("with Search off, the model looks in your Library and cites the file @smoke", async ({
  page,
  request,
}) => {
  await request.delete("/api/library", { data: { confirmation: "DELETE" } });
  const conn = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      "web.default_on": false,
      "agent.library": true,
      "library.requires_local": true,
    },
  });
  await request.post("/api/library/embedding", {
    data: { embedding: { connection_id: conn.id, model_id: "fake-embedding" } },
  });
  const document = await (
    await request.post("/api/library/documents", {
      multipart: {
        file: {
          name: "Invented ledger.md",
          mimeType: "text/markdown",
          buffer: Buffer.from("Invented lanterns are blue."),
        },
      },
    })
  ).json();
  await expect
    .poll(
      async () =>
        (await (await request.get("/api/library")).json()).documents.find(
          (d: { id: string }) => d.id === document.id,
        )?.status,
    )
    .toBe("ready");
  try {
    await page.goto("/");
    await page
      .locator(".composer textarea")
      .fill("#agent:library What color are invented lanterns?");
    await page.getByRole("button", { name: "Send message" }).click();
    const answer = page
      .locator("article")
      .filter({ hasText: "Your files say invented lanterns are blue" });
    await expect(answer).toBeVisible({ timeout: 20_000 });
    const activity = answer.getByTestId("agent-activity");
    await expect(activity).toContainText("Searched your Library");
    await activity.getByRole("button", { expanded: false }).first().click();
    await expect(activity.locator('[data-slot="agent-step"]')).toContainText(
      "Searched your Library for “invented lanterns” · 1 file",
    );
  } finally {
    await request.delete("/api/library", { data: { confirmation: "DELETE" } });
  }
});
