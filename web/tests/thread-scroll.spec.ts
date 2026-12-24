import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

/** Where a conversation stands: what you ask goes to the top, its answer grows below it and
 * nothing moves while you read; at the end of a longer one, the thread follows along. */

const thread = (page: Page) => page.getByTestId("thread");
const arrow = (page: Page) =>
  page.getByRole("button", { name: "Scroll to bottom" });
const box = (page: Page) => page.getByRole("textbox", { name: /^Message/ });
const writing = (page: Page) => page.locator('[aria-busy="true"]');

/** How far the last question's bubble is under the thread's top edge. */
const place = (page: Page) =>
  thread(page).evaluate((el) => {
    const bubbles = el.querySelectorAll(".user-bubble");
    const last = bubbles[bubbles.length - 1]!;
    return Math.round(
      last.getBoundingClientRect().top - el.getBoundingClientRect().top,
    );
  });
const top = (page: Page) => thread(page).evaluate((el) => el.scrollTop);
const left = (page: Page) =>
  thread(page).evaluate(
    (el) => el.scrollHeight - el.clientHeight - el.scrollTop,
  );

async function send(page: Page, text: string) {
  await box(page).fill(text);
  await page.getByRole("button", { name: "Send message" }).click();
}
/** A chat with a few finished turns, long enough to scroll. */
async function chat(request: APIRequestContext, turns = 2) {
  const connection = (await (await request.get("/api/connections")).json())[0];
  const made = await (
    await request.post("/api/chats", {
      data: { connection_id: connection.id, model_id: "fake-chat" },
    })
  ).json();
  let parent: string | null = null;
  for (let turn = 0; turn < turns; turn++) {
    const sent = await (
      await request.post(`/api/chats/${made.id}/messages`, {
        data: {
          content: `#long:220 turn ${turn + 1}`,
          parent_id: parent,
          web: false,
        },
      })
    ).json();
    parent = sent.assistant_message.id;
    // The test before may still be using the model.
    await expect
      .poll(
        async () => {
          const now = await (await request.get(`/api/chats/${made.id}`)).json();
          return now.messages.at(-1).status;
        },
        { timeout: 30_000 },
      )
      .toBe("complete");
  }
  return made.id as string;
}

for (const width of [390, 1440])
  test(`what you ask goes to the top and stays there ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto(`/c/${await chat(request)}`);
    // Opened, a chat shows its end.
    await expect.poll(() => left(page)).toBeLessThan(2);
    await expect(arrow(page)).not.toBeVisible();
    // Also from far up: that's where the question used to be sent out of sight. A chat that was
    // just opened may still go to its end once more, as its last lines find their height.
    await expect(async () => {
      await thread(page).evaluate((el) => {
        el.scrollTop = 0;
      });
      await expect(arrow(page)).toBeVisible({ timeout: 1_000 });
    }).toPass();
    await send(page, "#long:500 #slow:60 a long one");
    await expect.poll(() => place(page)).toBe(20);
    const at = await top(page);
    // It grows past the screen, and nothing moves: only the arrow comes.
    await expect(arrow(page)).toBeVisible({ timeout: 15_000 });
    expect(await writing(page).count()).toBe(1);
    expect(await top(page)).toBe(at);
    await expect(writing(page)).toHaveCount(0, { timeout: 30_000 });
    expect(await top(page)).toBe(at);
    expect(await place(page)).toBe(20);
    // The next one goes to the top from there.
    await send(page, "a short one");
    await expect(page.getByText("Fake runtime reply.").last()).toBeVisible();
    await expect(writing(page)).toHaveCount(0);
    await expect.poll(() => place(page)).toBe(20);
    await expect(arrow(page)).not.toBeVisible();
    expect(await left(page)).toBeLessThan(2);
    // Opened again there's no room left under it.
    await page.reload();
    await expect(page.locator(".user-bubble")).toHaveCount(4);
    await expect.poll(() => left(page)).toBeLessThan(2);
    expect(await place(page)).toBeGreaterThan(100);
  });

test("the arrow goes to the end and follows until you scroll up", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await send(page, "#long:900 #slow:90 a long one");
  // The first question of a chat is at the top already.
  await expect(arrow(page)).toBeVisible({ timeout: 15_000 });
  expect(await top(page)).toBe(0);
  await arrow(page).click();
  await expect(arrow(page)).not.toBeVisible();
  const height = () => thread(page).evaluate((el) => el.scrollHeight);
  const before = await height();
  await expect.poll(height).toBeGreaterThan(before + 200);
  expect(await writing(page).count()).toBe(1);
  expect(await left(page)).toBeLessThan(80);
  // Up again: it stays where the reader is.
  await thread(page).evaluate((el) => {
    el.scrollTop = 300;
  });
  await expect(arrow(page)).toBeVisible();
  const then = await height();
  await expect.poll(height).toBeGreaterThan(then + 100);
  expect(await top(page)).toBe(300);
});

test("trying again keeps the question where it is, a refused one goes back", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const id = await chat(request);
  await page.goto(`/c/${id}`);
  await expect.poll(() => left(page)).toBeLessThan(2);
  await page.getByRole("button", { name: "Regenerate" }).last().click();
  await expect(writing(page)).toHaveCount(1);
  await expect.poll(() => place(page)).toBe(20);
  await expect(writing(page)).toHaveCount(0, { timeout: 20_000 });
  expect(await place(page)).toBe(20);
  await page.route(`**/api/chats/${id}/messages`, (route) =>
    route.fulfill({
      status: 422,
      contentType: "application/json",
      body: JSON.stringify({
        error: { code: "validation_error", message: "Synthetic refusal" },
      }),
    }),
  );
  await send(page, "a refused one");
  await expect(box(page)).toHaveValue("a refused one");
  await expect(page.locator(".user-bubble")).toHaveCount(2);
  await expect.poll(() => left(page)).toBeLessThan(2);
  // No room is left behind: the end is the end of the last answer.
  expect(await place(page)).toBeLessThan(0);
});

test("the keyboard and a long question leave the answer in sight", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 390, height: 500 });
  await page.goto(`/c/${await chat(request, 1)}`);
  await send(page, "a short one");
  await expect.poll(() => place(page)).toBe(20);
  // The keyboard goes: the question is still at the top.
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => place(page)).toBe(20);
  await page.setViewportSize({ width: 390, height: 500 });
  await expect.poll(() => place(page)).toBe(20);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(writing(page)).toHaveCount(0);
  await send(page, `${"A long question with many words in it. ".repeat(60)}`);
  await expect(writing(page)).toHaveCount(0);
  // Its last lines, and most of the screen for the answer.
  const share = () =>
    thread(page).evaluate((el) => {
      const bubbles = el.querySelectorAll(".user-bubble");
      const bubble = bubbles[bubbles.length - 1]!.getBoundingClientRect();
      const frame = el.getBoundingClientRect();
      return (bubble.bottom - frame.top) / frame.height;
    });
  await expect.poll(share).toBeLessThan(0.45);
  expect(await share()).toBeGreaterThan(0.2);
});

test("with less motion it's there at once", async ({ page, request }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/c/${await chat(request, 1)}`);
  await expect.poll(() => left(page)).toBeLessThan(2);
  await page.evaluate(() => {
    const el = document.querySelector('[data-testid="thread"]')!;
    const seen: number[] = [];
    Object.assign(window, { seen });
    el.addEventListener("scroll", () => seen.push(el.scrollTop));
  });
  await send(page, "a short one");
  await expect.poll(() => place(page)).toBe(20);
  const steps = await page.evaluate(
    () =>
      new Set((window as unknown as { seen: number[] }).seen.map(Math.round))
        .size,
  );
  expect(steps).toBeLessThanOrEqual(1);
});
