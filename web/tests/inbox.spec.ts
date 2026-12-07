import { expect, test, type APIRequestContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { fileURLToPath } from "node:url";

/** Waiting for you: everything that needs the user, listed on Home and counted in the
 * sidebar, handled in place or opened in its chat. */
const form = fileURLToPath(
  new URL("./fixtures/synthetic-form.pdf", import.meta.url),
);

type Item = { kind: string; id: string };

async function clearInbox(request: APIRequestContext) {
  const inbox = await (await request.get("/api/inbox")).json();
  for (const item of inbox.items as Item[]) {
    if (item.kind === "memory") await request.delete("/api/memory/" + item.id);
    if (item.kind === "form")
      await request.post(`/api/forms/drafts/${item.id}/dismiss`);
    if (item.kind === "notes") await request.post(`/api/notes/${item.id}/seen`);
  }
}

test.beforeEach(async ({ request }) => {
  await clearInbox(request);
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
    },
  });
});

test.afterAll(async ({ request }) => {
  await clearInbox(request);
  await request.patch("/api/settings", {
    data: { default_model_id: "fake-chat", new_chat_model: "last_used" },
  });
});

for (const width of [390, 1440])
  test(`a memory suggestion waits on Home and is saved there ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(
      page.getByRole("region", { name: "Waiting for you" }),
    ).toHaveCount(0);
    await page
      .locator(".composer textarea")
      .fill("#agent:remember Remember that I prefer metric units");
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(
      page.locator("article").filter({ hasText: "Synthetic answer" }),
    ).toBeVisible({ timeout: 20_000 });

    await page.goto("/");
    const waiting = page.getByRole("region", { name: "Waiting for you" });
    await expect(waiting).toContainText("1 thing is waiting for you");
    const row = waiting.getByRole("listitem");
    await expect(row).toContainText("Save to your memory?");
    await expect(row).toContainText("“Prefers metric units”");
    if (width >= 1024)
      await expect(
        page
          .getByRole("navigation", { name: "Workspace", exact: true })
          .getByRole("link", { name: "1 thing is waiting for you" }),
      ).toBeVisible();
    await page.screenshot({ path: `../artifacts/inbox/memory-${width}.png` });
    await row
      .getByRole("button", {
        name: "Save “Prefers metric units” to your memory",
      })
      .click();
    await expect(row).toHaveAttribute("data-state", "done");
    await expect(row.getByRole("status")).toContainText("Saved to your memory");
    await expect(waiting).toHaveCount(0); // Then it goes.
    const memory = await (await request.get("/api/memory")).json();
    expect(
      memory.find((m: { text: string }) => m.text === "Prefers metric units")
        ?.status,
    ).toBe("saved");
    await request.delete(
      "/api/memory/" +
        memory.find((m: { text: string }) => m.text === "Prefers metric units")
          .id,
    );
  });

test("form values wait on Home: Review opens the card, Discard drops them", async ({
  page,
  request,
}) => {
  const draft = async () => {
    await page.goto("/");
    await page.locator(".composer-file-input").setInputFiles(form);
    await expect(
      page.locator("[data-slot=document-chip]").first(),
    ).toContainText("fillable form");
    await page.locator(".composer textarea").fill("#agent:form Fill this in.");
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(
      page.getByRole("region", {
        name: "Review values for synthetic-form.pdf",
      }),
    ).toBeVisible({ timeout: 20_000 });
    return page.url();
  };
  const chat = await draft();
  await page.goto("/");
  const waiting = page.getByRole("region", { name: "Waiting for you" });
  const row = waiting
    .getByRole("listitem")
    .filter({ hasText: "synthetic-form.pdf" });
  await expect(row).toContainText("Form values to review");
  await expect(row).toContainText(/\d+ values? drafted/);
  await row
    .getByRole("link", { name: "Review values for synthetic-form.pdf" })
    .click();
  await expect(page).toHaveURL(new RegExp(`${new URL(chat).pathname}#m-`));
  await expect(
    page.getByRole("region", { name: "Review values for synthetic-form.pdf" }),
  ).toBeInViewport();

  await page.goto("/");
  await row
    .getByRole("button", { name: "Discard values for synthetic-form.pdf" })
    .click();
  await expect(row.getByRole("status")).toContainText("Values discarded");
  await expect(waiting).toHaveCount(0);
  expect((await (await request.get("/api/inbox")).json()).count).toBe(0);
  // The card in the chat says so too.
  await page.goto(chat);
  await expect(
    page.getByRole("region", { name: "Review values for synthetic-form.pdf" }),
  ).toHaveCount(0);
});

for (const width of [390, 1280])
  for (const theme of ["light", "dark"])
    test(`waiting-for-you states on /design are accessible at ${width} ${theme}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (value) => localStorage.setItem("workbench-theme", value),
        theme,
      );
      await page.goto("/design");
      const section = page.getByRole("region", {
        name: "Waiting for you states",
      });
      await section.scrollIntoViewIfNeeded();
      await expect(section).toContainText("Meeting notes are ready");
      await expect(section).toContainText("Form values to review");
      await expect(section).toContainText(
        "Notes need a model that runs on this Mac.",
      );
      await expect(section).toContainText("Saved to your memory");
      const many = section
        .getByRole("region", { name: "Waiting for you" })
        .last();
      await expect(many.getByRole("listitem")).toHaveCount(6); // 5 and Show all.
      await many.getByRole("button", { name: "Show all 7" }).click();
      await expect(many.getByRole("listitem")).toHaveCount(8);
      await page.screenshot({
        path: `../artifacts/inbox/design-${width}-${theme}.png`,
        fullPage: false,
      });
      const results = await new AxeBuilder({ page })
        .include('[aria-label="Waiting for you states"]')
        .analyze();
      expect(results.violations).toEqual([]);
    });
