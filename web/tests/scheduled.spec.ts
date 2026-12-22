import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

/** The Scheduled page and the daily brief on Home, with invented news and weather
 * (server/tests/invented_news.py). */

async function clear(request: APIRequestContext) {
  for (const task of await (await request.get("/api/routines")).json())
    await request.delete(`/api/routines/${task.id}`);
  // Briefs of an earlier test would still be on Home.
  const { latest } = await (await request.get("/api/brief")).json();
  if (latest) await request.delete(`/api/chats/${latest.message.chat_id}`);
}
test.beforeEach(({ request }) => clear(request));
test.afterEach(({ request }) => clear(request));

async function calm(page: Page) {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect?.getTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => {})),
    ),
  );
}
async function clean(page: Page, selector: string) {
  await calm(page);
  const { violations } = await new AxeBuilder({ page })
    .include(selector)
    .analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}

for (const width of [390, 1440])
  test(`a task is made by typing, paused, run and removed ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 860 });
    await page.goto("/");
    if (width < 640)
      await page.getByRole("button", { name: "Open sidebar" }).click();
    await page.getByRole("link", { name: "Scheduled", exact: true }).click();
    await expect(page).toHaveURL(/\/scheduled$/);
    const main = page.getByRole("region", { name: "Scheduled", exact: true });
    await expect(
      main.getByRole("heading", { name: "Start with one of these" }),
    ).toBeVisible();
    await expect(main.getByRole("button", { name: /^Backup/ })).toBeVisible();
    await clean(page, ".scheduled");

    await main.getByRole("button", { name: "New task" }).click();
    const sheet = page.getByRole("dialog", { name: "New scheduled task" });
    await expect(
      sheet.getByRole("button", { name: "Schedule it" }),
    ).toBeDisabled();
    await sheet
      .getByRole("textbox", { name: "What should Aether do?" })
      .fill("Every Sunday at 6pm, list the synthetic tides");
    await expect(sheet).toContainText(
      "Aether will ask “List the synthetic tides”",
    );
    await expect(sheet.getByLabel("Time", { exact: true })).toHaveValue(
      "18:00",
    );
    await expect(sheet.getByRole("button", { name: "Sun" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await clean(page, '[role="dialog"]');
    // Choosing days doesn't send the form.
    await sheet.getByRole("button", { name: "Every day" }).click();
    await sheet.getByRole("button", { name: "Schedule it" }).click();
    await expect(sheet).toBeHidden();
    await expect(
      page.getByText("Scheduled: Every day · 6:00 PM"),
    ).toBeVisible();

    const task = main.locator('[data-slot="scheduled-task"]');
    await expect(task).toHaveCount(1);
    await expect(task).toContainText("6:00");
    await expect(task).toContainText("Hasn't run yet");
    const state = async () =>
      (await (await request.get("/api/routines")).json())[0];
    expect((await state()).prompt).toBe("List the synthetic tides");

    const on = task.getByRole("switch");
    await on.click();
    await expect(main.getByRole("region", { name: "Off" })).toContainText(
      "List the synthetic tides",
    );
    await expect.poll(async () => (await state()).enabled).toBe(false);
    await task.getByRole("switch").click();
    await expect(main.getByRole("region", { name: "Off" })).toBeHidden();

    await task.locator(".task-open").click();
    await task.getByRole("button", { name: "Run now" }).click();
    const runs = task.getByRole("list", { name: /^Past runs/ });
    await expect(runs.getByRole("link")).toContainText(/Finished in \d+s/);
    // Under the mouse too: the row is lighter then.
    await runs.getByRole("link").hover();
    await clean(page, ".scheduled");
    await main.getByRole("button", { name: /^A reminder/ }).hover();
    await clean(page, ".scheduled");
    await runs.getByRole("link").click();
    await expect(page).toHaveURL(/\/c\/\w+#m-\w+$/);
    await expect(page.locator("article")).toHaveCount(2);
    await page.goBack();

    await task.locator(".task-open").click();
    await task.getByRole("button", { name: "Edit" }).click();
    const edit = page.getByRole("dialog", { name: "Edit scheduled task" });
    await edit.getByRole("button", { name: "Once" }).click();
    await edit.getByLabel("Date").fill("2031-05-04");
    await edit.getByRole("button", { name: "Save", exact: true }).click();
    await expect(edit).toBeHidden();
    await expect(main.getByRole("region", { name: "Later" })).toContainText(
      "Once · May 4",
    );

    await task
      .getByRole("button", { name: /^Remove List the synthetic/ })
      .click();
    await page
      .getByRole("alertdialog")
      .getByRole("button", { name: "Remove", exact: true })
      .click();
    await expect(task).toHaveCount(0);
  });

for (const width of [390, 1440])
  test(`the daily brief is set up, made and read on Home ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 860 });
    await page.goto("/");
    const card = page.getByRole("region", { name: "Daily brief" });
    await expect(card).toContainText("Start the day with a brief");
    await card.getByRole("button", { name: "Set it up" }).click();
    const sheet = page.getByRole("dialog", { name: "Daily brief" });
    const start = sheet.getByRole("button", { name: "Start my daily brief" });
    const topic = sheet.getByRole("textbox", { name: "Add a topic" });
    await topic.fill("Small AI models,Rooftop gardens,");
    await topic.fill("Data rules for banks");
    await topic.press("Enter");
    await expect(topic).toHaveValue("");
    await expect(sheet.locator(".topic")).toHaveText([
      "Small AI models",
      "Rooftop gardens",
      "Data rules for banks",
    ]);
    await topic.press("Backspace");
    await expect(sheet.locator(".topic")).toHaveCount(2);
    await sheet.getByRole("button", { name: "Technology" }).click();
    await sheet.getByRole("button", { name: "Remove Technology" }).click();
    await topic.fill("Data rules for banks");
    // Leaving the field keeps what was typed.
    await sheet.getByRole("textbox", { name: "Place" }).fill("Denver, CO");
    await expect(sheet.locator(".topic")).toHaveCount(3);
    // The news where they live is one tap away.
    await expect(
      sheet.getByRole("button", { name: "Denver news", exact: true }),
    ).toBeVisible();
    await clean(page, '[role="dialog"]');
    await start.click();
    await expect(sheet).toBeHidden();

    // It writes itself while you watch.
    await expect(card).toContainText("Larkspur 3 fits on a laptop");
    await expect(card).toHaveAttribute("data-state", "ready");
    await expect(card).toContainText("28°");
    await expect(card).toContainText("Nothing new on Rooftop gardens.");
    await clean(page, ".brief");
    const models = card.getByRole("button", { name: /^Small AI models/ });
    await models.hover();
    await clean(page, ".brief");
    await models.click();
    await expect(
      card.getByRole("heading", { name: /^Larkspur 3 beats bigger sibling/ }),
    ).toBeVisible();
    await expect(
      card.getByRole("button", { name: /^View source: / }).first(),
    ).toBeVisible();
    await clean(page, ".brief");

    // Folded, it's one line for the rest of the day.
    await card.getByRole("button", { name: /fold up the brief$/ }).click();
    const line = card.getByRole("button", { name: "Open Today’s brief" });
    await expect(line).toBeVisible();
    await expect(models).toBeHidden();
    await expect
      .poll(
        async () =>
          (await (await request.get("/api/brief")).json()).latest.message.brief
            .seen_at,
      )
      .toBeTruthy();
    await page.reload();
    await expect(line).toBeVisible();
    await line.click();

    // One tap asks for more, in the brief's own chat.
    await models.click();
    await card.getByRole("button", { name: "Tell me more" }).first().click();
    await expect(page).toHaveURL(/\/c\//);
    await expect(page.locator(".brief-date")).toHaveText(
      /^\w+day, \w+ \d{1,2}$/,
    );
    await expect(page.getByRole("group", { name: "Weather" })).toBeVisible();
    await expect(page.locator(".user-bubble")).toHaveText(
      /^Tell me more about “Larkspur 3/,
    );
    await expect(page.locator("article")).toHaveCount(4);
  });

test("a way to start fills in the days; typed ones count, and picked ones most", async ({
  page,
}) => {
  await page.goto("/scheduled");
  await page.getByRole("button", { name: /^News on one topic/ }).click();
  const sheet = page.getByRole("dialog", { name: "New scheduled task" });
  const time = sheet.getByLabel("Time", { exact: true });
  const words = sheet.getByRole("textbox", { name: "What should Aether do?" });
  await expect(words).toHaveValue("Tell me what's new about ");
  await expect(time).toHaveValue("08:00");
  await words.fill(
    "Every day at 6am, tell me what's new about synthetic kilns",
  );
  await expect(time).toHaveValue("06:00");
  await time.fill("06:45");
  await words.fill("Every day at 9, tell me what's new about synthetic kilns");
  await expect(time).toHaveValue("06:45");
  await expect(sheet).toContainText(/First run \w+ at 6:45 AM/);
  await page.keyboard.press("Escape");
  await expect(sheet).toBeHidden();
});

test("closing the offer keeps it closed; the page still has it", async ({
  page,
}) => {
  await page.goto("/");
  const card = page.getByRole("region", { name: "Daily brief" });
  await card.getByRole("button", { name: "Not interested" }).click();
  await expect(card).toBeHidden();
  await page.reload();
  await expect(page.locator(".greeting")).toBeVisible();
  await expect(card).toBeHidden();
  await page.goto("/scheduled");
  await page.getByRole("button", { name: /^Daily brief/ }).click();
  await expect(page.getByRole("dialog", { name: "Daily brief" })).toBeVisible();
});

test("a brief that couldn't be made says so and can be tried again", async ({
  page,
  request,
}) => {
  const routine = await (
    await request.put("/api/brief", {
      data: {
        schedule: { days: [0, 1, 2, 3, 4, 5, 6], time: "07:00", tz: "UTC" },
        settings: { place: "Nowhere", topics: ["Unreachable"] },
      },
    })
  ).json();
  await request.post(`/api/routines/${routine.id}/run`, { data: {} });
  await page.goto("/");
  const card = page.getByRole("region", { name: "Daily brief" });
  await expect(card).toHaveAttribute("data-state", "failed");
  await expect(card).toContainText("Couldn't reach the weather or the news");
  await clean(page, ".brief");
  await request.put("/api/brief", {
    data: {
      schedule: routine.schedule,
      settings: { place: "Denver", topics: [] },
    },
  });
  await card.getByRole("button", { name: "Try now" }).click();
  await expect(card).toHaveAttribute("data-state", "ready");
  // The weather alone: its words would only repeat the numbers.
  await expect(card).toContainText("28°");
  await expect(card.locator(".brief-lead")).toHaveCount(0);
});

for (const [palette, theme] of [
  ["midnight", "dark"],
  ["mono", "light"],
  ["aero", "light"],
  ["industrial", "dark"],
])
  test(`brief and schedule states pass axe in ${palette} ${theme}`, async ({
    page,
  }) => {
    await page.addInitScript(
      ([palette, theme]) => {
        localStorage.setItem("workbench-palette", palette!);
        localStorage.setItem("workbench-theme", theme!);
      },
      [palette, theme],
    );
    await page.goto("/design");
    await expect(
      page.getByRole("region", { name: "Daily brief states" }),
    ).toBeVisible({ timeout: 25_000 });
    await clean(page, '[aria-label="Daily brief states"]');
    await clean(page, '[aria-label="Scheduled states"]');
  });
