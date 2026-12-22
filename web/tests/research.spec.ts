import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fakeAppURL } from "../test-runtime";

/** Deep research and "@" in the message box, with invented pages about cargo bikes
 * (server/tests/invented_pages.py). */

const REQUEST =
  "Which electric cargo bike should our garden co-op buy for under $4,000?";

async function clean(page: Page, selector: string) {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter(
          (a) =>
            a.effect?.getTiming().iterations !== Infinity &&
            // The countdown on Start is meant to take its time.
            Number(a.effect?.getTiming().duration) < 5000,
        )
        .map((a) => a.finished.catch(() => {})),
    ),
  );
  const { violations } = await new AxeBuilder({ page })
    .include(selector)
    .analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}
const box = (page: Page) => page.getByRole("textbox", { name: /^Message/ });
const menu = (page: Page) =>
  page.getByRole("listbox", { name: "Tools and files" });

test.beforeEach(({ request }) =>
  request.post(`${fakeAppURL}/tests/research/pace?seconds=0.15`),
);

for (const width of [390, 1440])
  test(`@ picks deep research, and its plan becomes a checked report ${width} @smoke`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 860 });
    await page.goto("/");
    await box(page).click();
    await box(page).pressSequentially("@");
    await expect(menu(page).getByRole("option").first()).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await expect(menu(page).getByRole("option")).toContainText([
      "Deep research",
      "Search",
      "Library",
    ]);
    await clean(page, ".composer");
    // Away with Escape; the text stays, and the next @ opens it again.
    await page.keyboard.press("Escape");
    await expect(menu(page)).toHaveCount(0);
    await expect(box(page)).toHaveValue("@");
    await box(page).pressSequentially(" @de");
    await expect(menu(page).getByRole("option")).toHaveCount(1);
    if (width < 640) await menu(page).getByRole("option").click();
    else await page.keyboard.press("Enter");
    const chip = page.locator('[data-slot="message-tool"]');
    await expect(chip).toContainText("Deep research");
    await expect(box(page)).toHaveValue("@ ");
    await expect(box(page)).toBeFocused();
    // Backspace at the start takes it off again.
    await box(page).fill("");
    await page.keyboard.press("Backspace");
    await expect(chip).toHaveCount(0);
    await box(page).pressSequentially("@deep res");
    await page.keyboard.press("Tab");
    await box(page).fill(REQUEST);
    await page.getByRole("button", { name: "Send message" }).click();

    const card = page.getByRole("region", { name: "Deep research" });
    await expect(card.getByRole("heading")).toHaveText(
      "Cargo bikes for a garden co-op",
    );
    await expect(page.locator('[data-slot="sent-with"]')).toHaveText(
      "Deep research",
    );
    // A new message isn't research unless it's picked again.
    await expect(chip).toHaveCount(0);
    await clean(page, ".research");
    // Change the plan: the countdown ends at the first change.
    await expect(card.locator(".research-start i")).toHaveCount(1);
    // Slow enough to be seen at work.
    await page.request.post(`${fakeAppURL}/tests/research/pace?seconds=0.6`);
    await card.getByRole("textbox", { name: "Question 2" }).click();
    await page.keyboard.press("End");
    await page.keyboard.type(" In winter too?");
    await expect(card.locator(".research-start i")).toHaveCount(0);
    await card.getByRole("button", { name: "Remove question 1" }).click();
    await expect(card.getByRole("textbox")).toHaveCount(2);
    await card.getByRole("button", { name: "Add a question" }).click();
    await expect(
      card.getByRole("textbox", { name: "Question 3" }),
    ).toBeFocused();
    await page.keyboard.type("Can a community group get a cargo bike grant?");
    await card.getByRole("button", { name: "Quick" }).click();
    await expect(card).toContainText("About 2 minutes");
    await card.getByRole("button", { name: "Start", exact: true }).click();
    await expect(card.locator(".research-row")).toHaveCount(3);
    await expect(card).toHaveAttribute("data-state", "looking");
    // The card stays until the report has words, then it's one line over them.
    await card.evaluate((el) => {
      const seen: { at: number; state: string }[] = [];
      Object.assign(window, { seen });
      new MutationObserver(() => {
        const words = document.querySelector(".prose-answer")?.textContent;
        seen.push({
          at: performance.now(),
          state: `${el.hasAttribute("data-card")} ${!!words}`,
        });
      }).observe(el.closest("article")!, {
        childList: true,
        subtree: true,
        attributes: true,
        characterData: true,
      });
    });

    // One line over the report, once it's written and checked.
    await expect(card).toHaveAttribute("data-state", "complete", {
      timeout: 20_000,
    });
    const seen = await page.evaluate(
      () =>
        (window as unknown as { seen: { at: number; state: string }[] }).seen,
    );
    expect(seen.map(({ state }) => state)).toContain("true false");
    // Never an empty page in between, but for the moment that swaps them.
    const empty = seen.reduce(
      (sum, { at, state }, i) =>
        state === "false false" ? sum + (seen[i + 1]?.at ?? at) - at : sum,
      0,
    );
    expect(empty).toBeLessThan(100);
    const report = page.locator(".prose-answer");
    await expect(report).toContainText("the Larch 250 went 61 km");
    await expect(report).not.toContainText("75 km");
    await card.getByRole("button", { name: /^Read \d pages in/ }).click();
    const details =
      width < 640
        ? page.getByRole("dialog", { name: "What it looked into" })
        : card.locator(".research-details");
    await expect(details).toContainText(
      "How far do they go with a full load? In winter too?",
    );
    await expect(details).toContainText("up to $900");
    await expect(details).toContainText(/\d statements checked .* 2 corrected/);
    await clean(page, width < 640 ? '[role="dialog"]' : ".research");
    if (width < 640) {
      await page.keyboard.press("Escape");
      await expect(details).toBeHidden();
    }
    await card.getByRole("button", { name: "Contents" }).click();
    await page.getByRole("menuitem", { name: "What goes wrong" }).click();
    await expect(
      report.getByRole("heading", { name: "What goes wrong" }),
    ).toBeInViewport();
    // After a reload the same line and report are there.
    await page.reload();
    await expect(
      card.getByRole("button", { name: /^Read \d pages in/ }),
    ).toBeVisible();
  });

test("write it now uses what's there, and stopping leaves a line", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const start = async () => {
    await page.getByRole("button", { name: "Deep research" }).first().click();
    await box(page).fill(REQUEST);
    await page.getByRole("button", { name: "Send message" }).click();
    await page
      .getByRole("region", { name: "Deep research" })
      .getByRole("button", { name: "Start", exact: true })
      .click();
  };
  await start();
  await request.post(`${fakeAppURL}/tests/research/pace?seconds=2`);
  const card = page.getByRole("region", { name: "Deep research" });
  await card.getByRole("button", { name: "Write it now" }).click();
  await expect(card).toHaveAttribute("data-state", "complete", {
    timeout: 20_000,
  });
  await expect(page.locator(".prose-answer")).toContainText("Buy the Larch");

  await page.goto("/");
  await start();
  await expect(card).toHaveAttribute("data-state", "looking");
  await page.getByRole("button", { name: "Stop generating" }).click();
  await expect(card).toHaveAttribute("data-state", "stopped");
  await expect(card).toContainText(/^Stopped/);
});

test("@ finds a file by name and leaves ordinary text alone", async ({
  page,
  request,
}) => {
  const made = await request.post("/api/docs", {
    data: { kind: "sheet", name: "Seed budget" },
  });
  const doc = await made.json();
  try {
    await page.goto("/");
    await box(page).click();
    await box(page).pressSequentially("avery@garden");
    await expect(menu(page)).toHaveCount(0);
    await box(page).pressSequentially(" wrote about @nobody");
    await expect(menu(page)).toHaveCount(0);
    await box(page).fill("");
    await box(page).pressSequentially("What does @seed");
    await expect(menu(page).getByRole("option")).toHaveCount(1);
    await page.keyboard.press("Enter");
    await expect(page.locator(".composer")).toContainText("Seed budget");
    await expect(box(page)).toHaveValue("What does ");
  } finally {
    await request.delete(`/api/docs/${doc.id}`);
  }
});

test("an answer that ends doesn't move a reader who is further up", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await box(page).fill("#long:600 #slow:110 a long answer");
  await page.getByRole("button", { name: "Send message" }).click();
  const thread = page.getByTestId("thread");
  await expect
    .poll(() => thread.evaluate((el) => el.scrollHeight), { timeout: 20_000 })
    .toBeGreaterThan(2400);
  await thread.evaluate((el) => {
    el.scrollTop = 500;
  });
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(1);
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, {
    timeout: 20_000,
  });
  await page.waitForTimeout(300);
  expect(await thread.evaluate((el) => el.scrollTop)).toBe(500);
});
