import { expect, test, type APIRequestContext } from "@playwright/test";

/** Scheduled chats: put a thread on a schedule, run it, pause it, take it off. */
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
  test(`a chat gets a schedule, runs, pauses and stops ${width} @smoke`, async ({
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

    const dialog = page.getByRole("dialog", { name: "New scheduled task" });
    await expect(
      dialog.getByRole("textbox", { name: "What should Aether do?" }),
    ).toHaveValue("Brief me on the synthetic weather");
    await expect(
      dialog.getByRole("button", { name: "Weekdays" }),
    ).toHaveAttribute("aria-pressed", "true");
    await expect(
      dialog.getByRole("switch", { name: "Search the web" }),
    ).toBeChecked();
    await dialog.getByRole("button", { name: "Some days" }).click();
    await dialog.getByRole("button", { name: "Sat" }).click();
    await dialog.getByLabel("Time", { exact: true }).fill("06:45");
    await expect(dialog.getByRole("status")).toContainText(/^First run /);
    await dialog.getByRole("button", { name: "Schedule it" }).click();
    await expect(dialog).toBeHidden();

    const chip = header.getByRole("button", { name: /^Scheduled: / });
    await expect(chip).toHaveAccessibleName(
      "Scheduled: Mon, Tue, Wed, Thu, Fri, Sat · 6:45 AM",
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
        has: page.getByRole("img", { name: "Scheduled" }),
      });
      await expect(row).toHaveCount(1);
    }

    await choose("Remove schedule");
    await page
      .getByRole("alertdialog")
      .getByRole("button", { name: "Remove", exact: true })
      .click();
    await expect(chip).toBeHidden();
    expect(await mine()).toBeUndefined();
    // The thread and its routine turn stay.
    await expect(page.locator("article")).toHaveCount(4);
  });
}

test("typing a schedule offers to keep it, with it filled in @smoke", async ({
  page,
  request,
}) => {
  const id = await chatWithAnswer(
    request,
    "Every Monday and Thursday at 6:30pm, brief me on synthetic markets",
  );
  await page.goto(`/c/${id}`);
  const offer = page.getByRole("region", { name: "Schedule this" });
  await expect(offer).toContainText("Mon, Thu · 6:30 PM");
  await expect(offer).toContainText("Brief me on synthetic markets");
  await offer.getByRole("button", { name: "Schedule it" }).click();
  await expect(offer).toBeHidden();
  const dialog = page.getByRole("dialog", { name: "New scheduled task" });
  await expect(
    dialog.getByRole("textbox", { name: "What should Aether do?" }),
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
  await dialog.getByRole("button", { name: "Schedule it" }).click();
  await expect(
    page.locator("header.topbar").getByRole("button", { name: /^Scheduled: / }),
  ).toHaveAccessibleName("Scheduled: Mon, Thu · 6:30 PM");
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

test("a new chat shows what ran, and opens it at the answer", async ({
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
  const mine = async () =>
    (await (await request.get("/api/routines")).json()).find(
      (r: { id: string }) => r.id === routine.id,
    );
  await request.post(`/api/routines/${routine.id}/run`, { data: {} });
  await expect.poll(async () => (await mine()).last_status).toBe("complete");

  await page.goto("/");
  const feed = page.getByRole("region", { name: "Since you were last here" });
  const row = feed.getByRole("link", { name: /Finished in/ }).first();
  await expect(row).toBeVisible();
  await row.click();
  await expect(page).toHaveURL(
    new RegExp(`/c/${id}#m-${(await mine()).runs[0].message_id}$`),
  );
  await request.delete(`/api/routines/${routine.id}`);
});

test("a reminder is offered once, a question about tomorrow isn't", async ({
  page,
  request,
}) => {
  const id = await chatWithAnswer(
    request,
    "Remind me tomorrow at 9 to call the synthetic bank",
  );
  await page.goto(`/c/${id}`);
  const offer = page.getByRole("region", { name: "Schedule this" });
  await expect(offer).toContainText("Do this then?");
  await expect(offer).toContainText("Remind me to call the synthetic bank");
  await offer.getByRole("button", { name: "Schedule it" }).click();
  const dialog = page.getByRole("dialog", { name: "New scheduled task" });
  await expect(dialog.getByRole("button", { name: "Once" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(dialog.getByRole("status")).toHaveText(
    "Runs tomorrow at 9:00 AM",
  );
  await expect(
    dialog.getByRole("switch", { name: "Search the web" }),
  ).not.toBeChecked();
  await dialog.getByRole("button", { name: "Schedule it" }).click();
  await expect(dialog).toBeHidden();
  const routine = (await (await request.get("/api/routines")).json()).find(
    (r: { chat_id: string }) => r.chat_id === id,
  );
  expect(routine.schedule.date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  await request.delete(`/api/routines/${routine.id}`);

  const other = await chatWithAnswer(
    request,
    "What will the synthetic weather be tomorrow at 9?",
  );
  await page.goto(`/c/${other}`);
  await expect(page.locator("article")).toHaveCount(2);
  await expect(offer).toBeHidden();
});
