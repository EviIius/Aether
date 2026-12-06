import { expect, test, type APIRequestContext } from "@playwright/test";

/** Routines in chat: make a thread a routine, run it, pause it, remove it. */
async function chatWithAnswer(request: APIRequestContext, question: string) {
  const connections = await (await request.get("/api/connections")).json();
  const chat = await (
    await request.post("/api/chats", {
      data: { connection_id: connections[0].id, model_id: "fake-chat" },
    })
  ).json();
  await request.post(`/api/chats/${chat.id}/messages`, {
    data: { content: question, parent_id: null },
  });
  await expect
    .poll(async () => {
      const detail = await (await request.get(`/api/chats/${chat.id}`)).json();
      return detail.messages.map((m: { status: string }) => m.status);
    })
    .toEqual(["complete", "complete"]);
  return chat.id as string;
}

for (const width of [390, 1440]) {
  test(`a chat becomes a routine, runs, pauses and stops ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const id = await chatWithAnswer(
      request,
      "Brief me on the synthetic weather",
    );
    const mine = async () =>
      (await (await request.get("/api/routines")).json()).find(
        (routine: { chat_id: string }) => routine.chat_id === id,
      );
    await page.goto(`/c/${id}`);
    const header = page.locator("header.topbar");
    await header.getByRole("button", { name: /^Actions for / }).click();
    await page.getByRole("menuitem", { name: "Repeat on a schedule…" }).click();

    const dialog = page.getByRole("dialog", { name: "Repeat on a schedule" });
    await expect(
      dialog.getByRole("textbox", { name: "What to ask each time" }),
    ).toHaveValue("Brief me on the synthetic weather");
    await expect(
      dialog.getByRole("button", { name: "Weekdays" }),
    ).toHaveAttribute("aria-pressed", "true");
    await expect(
      dialog.getByRole("switch", { name: /Search the web each time/ }),
    ).toBeChecked();
    await dialog.getByRole("button", { name: "Sat" }).click();
    await dialog.getByLabel("Time", { exact: true }).fill("06:45");
    await dialog.getByRole("button", { name: "Make it a routine" }).click();
    await expect(dialog).toBeHidden();

    const chip = header.getByRole("button", { name: /^Routine: / });
    await expect(chip).toHaveAccessibleName(
      "Routine: Mon, Tue, Wed, Thu, Fri, Sat · 6:45 AM",
    );
    const saved = await mine();
    expect(saved.schedule.days).toEqual([0, 1, 2, 3, 4, 5]);
    expect(saved.schedule.tz).toBeTruthy();
    expect(saved.web).toBe(true);

    // Open the chip's menu once the previous one has finished closing.
    const choose = async (item: string) => {
      await expect(page.getByRole("menu")).toBeHidden();
      await expect(async () => {
        if (!(await page.getByRole("menu").isVisible())) await chip.click();
        await expect(page.getByRole("menuitem", { name: item })).toBeVisible({
          timeout: 2_000,
        });
      }).toPass();
      await page.getByRole("menuitem", { name: item }).click();
    };

    await choose("Run now");
    await expect(page.locator('[data-slot="routine-run"]')).toHaveCount(1);
    await expect(page.locator("article")).toHaveCount(4);
    await expect.poll(async () => (await mine())?.last_status).toBe("complete");

    await choose("Pause");
    await expect(chip).toHaveAccessibleName(/, paused$/);
    await choose("Resume");
    await expect(chip).not.toHaveAccessibleName(/paused/);

    if (width >= 640) {
      const row = page.locator('[data-slot="history-row"]').filter({
        has: page.getByRole("img", { name: "Routine" }),
      });
      await expect(row).toHaveCount(1);
    }

    await choose("Remove routine");
    await expect(chip).toBeHidden();
    expect(await mine()).toBeUndefined();
    // The thread and its routine turn stay.
    await expect(page.locator("article")).toHaveCount(4);
  });
}

test("typing a schedule offers a routine with it filled in @smoke", async ({
  page,
  request,
}) => {
  const id = await chatWithAnswer(
    request,
    "Every Monday and Thursday at 6:30pm, brief me on synthetic markets",
  );
  await page.goto(`/c/${id}`);
  const offer = page.getByRole("region", { name: "Make this a routine" });
  await expect(offer).toContainText("Mon, Thu · 6:30 PM");
  await expect(offer).toContainText("Brief me on synthetic markets");
  await offer.getByRole("button", { name: "Set up routine" }).click();
  await expect(offer).toBeHidden();
  const dialog = page.getByRole("dialog", { name: "Repeat on a schedule" });
  await expect(
    dialog.getByRole("textbox", { name: "What to ask each time" }),
  ).toHaveValue("Brief me on synthetic markets");
  await expect(dialog.getByLabel("Time", { exact: true })).toHaveValue("18:30");
  await expect(dialog.getByRole("button", { name: "Mon" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(dialog.getByRole("button", { name: "Tue" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  await dialog.getByRole("button", { name: "Make it a routine" }).click();
  await expect(
    page.locator("header.topbar").getByRole("button", { name: /^Routine: / }),
  ).toHaveAccessibleName("Routine: Mon, Thu · 6:30 PM");
  const routine = (await (await request.get("/api/routines")).json()).find(
    (r: { chat_id: string }) => r.chat_id === id,
  );
  expect(routine.prompt).toBe("Brief me on synthetic markets");
  await request.delete(`/api/routines/${routine.id}`);

  // An offer you used or dismissed doesn't come back.
  await page.reload();
  await expect(page.locator("article")).toHaveCount(2);
  await expect(offer).toBeHidden();
  const other = await chatWithAnswer(
    request,
    "every weekday at 7 send me a synthetic weather summary",
  );
  await page.goto(`/c/${other}`);
  await expect(offer).toContainText("Weekdays · 7:00 AM");
  await offer.getByRole("button", { name: "Not now" }).click();
  await expect(offer).toBeHidden();
  await page.reload();
  await expect(page.locator("article")).toHaveCount(2);
  await expect(offer).toBeHidden();
});

test("Settings › Routines lists them, and the new chat shows what ran", async ({
  page,
  request,
}) => {
  const id = await chatWithAnswer(request, "Brief me on the synthetic tides");
  const routine = await (
    await request.put(`/api/chats/${id}/routine`, {
      data: {
        prompt: "Brief me on the synthetic tides",
        schedule: { days: [0, 1, 2, 3, 4, 5, 6], time: "07:15", tz: "UTC" },
        web: false,
      },
    })
  ).json();
  await request.post(`/api/routines/${routine.id}/run`, { data: {} });
  await expect
    .poll(async () => {
      const mine = (await (await request.get("/api/routines")).json()).find(
        (r: { id: string }) => r.id === routine.id,
      );
      return mine.last_status;
    })
    .toBe("complete");

  await page.goto("/");
  const feed = page.getByRole("region", { name: "Since you were last here" });
  const row = feed.getByRole("link", { name: /Ran/ }).first();
  await expect(row).toBeVisible();
  await row.click();
  await expect(page).toHaveURL(new RegExp(`/c/${id}$`));

  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("button", { name: "Routines", exact: true }).click();
  const list = settings.getByRole("list", { name: "Routines" });
  const item = list
    .getByRole("listitem")
    .filter({ hasText: "Every day · 7:15 AM" });
  await expect(item).toHaveCount(1);
  await item.getByRole("button", { name: /^Pause / }).click();
  await expect(item).toContainText("Paused");
  await item.getByRole("button", { name: /^Resume / }).click();
  await expect(item).not.toContainText("Paused");
  await item.getByRole("button", { name: /^Stop repeating / }).click();
  await expect(item).toHaveCount(0);
});
