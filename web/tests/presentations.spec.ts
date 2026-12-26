import AxeBuilder from "@axe-core/playwright";
import {
  test,
  expect,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import { phone } from "./document";
import { settle } from "./helpers";

// A presentation that's asked for in a chat: its slides come as they're written, stand side by side
// as the file has them, open where they're tapped, and are changed there. The pretended model says
// what follows "#say", so many words a second as "#slow" asks for.

const TALK = [
  ...["# Saving Water", "Grow more with less", ""],
  ...["## Three ways to water", "- Drip: slow, at the roots"],
  ...["- Soaker hose: along the rows", "- By hand: for seedlings"],
  ...["Notes: Ask who has a rain barrel.", ""],
  ...[
    "## What it costs",
    "| Way | Cost |",
    "|---|---:|",
    "| Drip | $240 |",
    "",
  ],
  ...["## Before spring", "- [x] Ask the town", "- [ ] Buy timers", ""],
  ...["## Questions?"],
].join("\\n");

async function asked(
  page: Page,
  request: APIRequestContext,
  { say = TALK, slow = 400, size = { width: 1440, height: 900 } } = {},
) {
  const [connection] = await (await request.get("/api/connections")).json();
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-chat",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": false,
    },
  });
  await page.setViewportSize(size);
  await page.goto("/");
  await page
    .locator(".composer textarea")
    .fill(`Make a presentation about our garden\n#slow:${slow}\n#say ${say}`);
  await page.getByRole("button", { name: "Send message" }).click();
  return page.locator("[data-slot=deck]");
}
const slides = (page: Page) => page.locator(".deck-slide");
const drawn = (page: Page) => page.locator(".deck-slide .slide-surface");
const reader = (page: Page) => page.locator("[data-slot=reader]");
/** Send is all there in the message box. */
async function sendable(page: Page) {
  const [box, send] = await Promise.all(
    [".composer", ".composer-send-wrap"].map((one) =>
      page.locator(one).boundingBox(),
    ),
  );
  expect(send!.x + send!.width).toBeLessThan(box!.x + box!.width - 4);
}

test("slides that are asked for come as they're written, and open @smoke", async ({
  page,
  request,
}) => {
  const deck = await asked(page, request, { slow: 9 });
  const line = page.locator("[data-slot=slide-words] .work-toggle");
  const words = page.locator("[data-slot=slide-words]");
  // The first ones stand there while the others are written, and a line says which that is.
  await expect(line).toContainText("Writing slide 2: Three ways to water");
  await expect(deck).toHaveAttribute("data-live", "true");
  await expect(slides(page).first()).toContainText("Saving Water");
  await expect(slides(page).nth(1)).toContainText("Drip: slow, at the roots");
  await expect(words).not.toContainText("Notes: Ask");

  await expect(line).toHaveText("Wrote the slides", { timeout: 20_000 });
  await expect(deck).toContainText("PowerPoint · 5 slides");
  // Now they're the file's own.
  await expect(drawn(page).first()).toContainText("Saving Water");
  await expect(slides(page)).toHaveCount(5);
  // The words are there, too.
  await line.click();
  await expect(words).toContainText("Notes: Ask who has a rain barrel.");
  await line.click();
  await expect(words).not.toContainText("Notes: Ask");

  const link = deck.getByRole("link", {
    name: /^Download Saving_Water_\d{4}-\d\d-\d\d as a PowerPoint presentation$/,
  });
  const file = await request.get((await link.getAttribute("href"))!);
  expect(file.headers()["content-type"]).toContain("presentationml");
  expect(file.headers()["content-disposition"]).toMatch(
    /"Saving_Water_\d{4}-\d\d-\d\d\.pptx"/,
  );

  // A slide opens the reader there, and another one goes there.
  const on = reader(page).locator(".pill-place, .reader-pill");
  await slides(page).nth(2).click();
  await expect(on).toContainText(/3\s*\/\s*5/);
  await slides(page).first().click();
  await expect(on).toContainText(/1\s*\/\s*5/);
  // Beside the reader the message can still be sent.
  await sendable(page);
});

test("what's changed in the file is seen in the chat", async ({
  page,
  request,
}) => {
  await asked(page, request);
  await expect(drawn(page).first()).toContainText("Saving Water");
  await slides(page).first().focus();
  // The arrows go from one to the next.
  await page.keyboard.press("ArrowRight");
  await expect(slides(page).nth(1)).toBeFocused();
  await page.keyboard.press("Home");
  await page.keyboard.press("Enter");
  const title = reader(page)
    .locator(".slides-deck .slide-text")
    .filter({ hasText: "Saving Water" })
    .first();
  await title.locator("p").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Together");
  await reader(page).getByRole("button", { name: "Save", exact: true }).click();
  await expect(drawn(page).first()).toContainText("Saving Water Together");
});

test("a question back is an answer like any other", async ({
  page,
  request,
}) => {
  const deck = await asked(page, request, { say: "Which garden is it for?" });
  await expect(page.getByText("Which garden is it for?").last()).toBeVisible();
  await expect(
    page.locator("[data-slot=message-footer][data-role=assistant]"),
  ).toBeVisible();
  await expect(deck).toHaveCount(0);
  await expect(page.locator("[data-slot=slide-words]")).toHaveCount(0);
});

test("on a phone a slide opens with a tap", async ({ browser, request }) => {
  const context = await browser.newContext({
    ...{ viewport: phone, hasTouch: true, isMobile: true },
  });
  const page = await context.newPage();
  await asked(page, request, { size: phone });
  await expect(drawn(page).first()).toContainText("Saving Water");
  await sendable(page);
  await slides(page).nth(1).tap();
  const pill = page.locator(".reader-pill");
  await expect(pill).toContainText(/2\s*\/\s*5/);
  await context.close();
});

for (const theme of ["light", "dark"] as const)
  test(`a presentation in a chat is there for everybody, ${theme}`, async ({
    page,
    request,
  }) => {
    await page.addInitScript(
      (value) => localStorage.setItem("workbench-theme", value),
      theme,
    );
    const deck = await asked(page, request);
    await expect(drawn(page).first()).toContainText("Saving Water");
    await settle(page);
    await expect(slides(page).nth(1)).toHaveAccessibleName(
      "Slide 2 of 5: Three ways to water",
    );
    // The slides themselves are pictures of a file.
    const { violations } = await new AxeBuilder({ page })
      .include("[data-slot=slide-words]")
      .include("[data-slot=deck]")
      .exclude(".reader-thumb")
      .exclude(".sketch")
      .analyze();
    expect(violations).toEqual([]);
    await expect(deck).toBeVisible();
  });
