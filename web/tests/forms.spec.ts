import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { fileURLToPath } from "node:url";

// An invented one-page form (built by server/tests/test_forms.py): a name, a checkbox,
// a list, a radio pair and a nested field. Nothing real.
const form = fileURLToPath(
  new URL("./fixtures/synthetic-form.pdf", import.meta.url),
);

test("the model drafts form values and only Save fills a copy @smoke", async ({
  page,
  request,
}) => {
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-tools",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": false,
    },
  });
  await page.goto("/");
  await page.locator(".composer-file-input").setInputFiles(form);
  await expect(page.getByText("synthetic-form.pdf").first()).toBeVisible();
  await expect(page.locator("[data-slot=document-chip]").first()).toContainText(
    "1 page · fillable form",
  );
  await page
    .locator(".composer textarea")
    .fill("#agent:form Fill this in for me.");
  await page.getByRole("button", { name: "Send message" }).click();

  const card = page.getByRole("region", {
    name: "Review values for synthetic-form.pdf",
  });
  await expect(card).toBeVisible();
  await expect(card).toContainText("nothing is submitted");
  const name = card.getByLabel("Full name", { exact: true });
  await expect(name).toHaveValue("Avery Synthetic");
  await expect(card).toContainText("from your message");
  await name.fill("Avery Q. Synthetic");
  const agree = card.getByRole("checkbox", {
    name: "Fill Agree to terms",
    exact: true,
  });
  await agree.uncheck();

  // What he changed is there when he comes back to it, even when he took it for wrong once.
  const chat = page.url().split("/c/")[1]!;
  const kept = async () => {
    const { messages } = await (await request.get(`/api/chats/${chat}`)).json();
    const of = `/api/forms/drafts?message_id=${messages.at(-1).id}`;
    const [draft] = await (await request.get(of)).json();
    return draft.fields.map((f: { mine: string | null; keep: boolean }) => [
      f.mine,
      f.keep,
    ]);
  };
  await expect.poll(kept).toEqual([
    ["Avery Q. Synthetic", true],
    [null, false],
    [null, true],
  ]);
  await page.reload();
  await expect(name).toHaveValue("Avery Q. Synthetic");
  await expect(agree).not.toBeChecked();
  await card.getByRole("button", { name: "Discard" }).click();
  await page.getByRole("button", { name: "Bring back" }).click();
  await expect(name).toHaveValue("Avery Q. Synthetic");
  await card.getByRole("button", { name: "Save filled copy" }).click();

  const saved = page.getByRole("region", {
    name: "Filled copy of synthetic-form.pdf",
  });
  await expect(saved).toContainText("2 values");
  const href = await saved
    .getByRole("link", { name: "Download" })
    .getAttribute("href");
  const file = await request.get(href!);
  expect(file.headers()["content-type"]).toContain("application/pdf");
  expect((await file.body()).subarray(0, 5).toString()).toBe("%PDF-");
  await expect(page.getByTestId("agent-activity").first()).toContainText(
    "Drafted form values",
  );

  // The copy opens in the reader, with what was filled in.
  await saved.getByRole("button", { name: "Open" }).click();
  await expect(
    page.locator(".pdf-stage .annotationLayer input[type=text]").first(),
  ).toHaveValue("Avery Q. Synthetic", { timeout: 15_000 });
});

for (const width of [390, 1280])
  for (const theme of ["light", "dark"])
    test(`form draft states on /design are accessible at ${width} ${theme}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (value) => localStorage.setItem("workbench-theme", value),
        theme,
      );
      await page.goto("/design");
      const agent = page.getByRole("region", { name: "Agent states" });
      const pending = agent.getByRole("region", {
        name: "Review values for synthetic-form.pdf",
      });
      // The whole design page: slow to load the first time.
      await expect(pending).toBeVisible({ timeout: 25_000 });
      await expect(
        pending.getByLabel("Filing status", { exact: true }),
      ).toHaveValue("Single");
      await expect(
        agent.getByRole("region", {
          name: "Filled copy of synthetic-form.pdf",
        }),
      ).toContainText("3 values");
      await expect(agent).toContainText(
        "Discarded the drafted values for synthetic-form.pdf.",
      );
      await expect(agent).toContainText("Drafted form values");
      // A value the host's checks marked: said on the card and on its field.
      const wages = pending.getByLabel("Wages, tips, other compensation", {
        exact: true,
      });
      await expect(wages).toHaveAccessibleDescription(
        "Check: not found in synthetic-w2.png",
      );
      await expect(pending).toContainText("1 marked to check");
      await pending.scrollIntoViewIfNeeded();
      await pending.screenshot({
        animations: "disabled",
        path: `../artifacts/forms/draft-${width}-${theme}.png`,
      });
      // A long form shows eight values and what's marked among the others.
      const long = agent.getByRole("region", {
        name: "Review values for IMG_0142.jpg",
      });
      await expect(long.getByRole("listitem")).toHaveCount(9);
      await expect(
        long.getByLabel("Emergency contact: Phone", { exact: true }),
      ).toBeVisible();
      await long.getByRole("button", { name: "Show all 19 values" }).click();
      await expect(long.getByRole("listitem")).toHaveCount(19);
      const violations = (
        await new AxeBuilder({ page })
          .include('[aria-label="Agent states"]')
          .analyze()
      ).violations.filter((v) =>
        ["serious", "critical"].includes(v.impact ?? ""),
      );
      expect(violations).toEqual([]);
      // Once edited, the value is the user's own and the mark goes.
      await wages.fill("54,312.09");
      await expect(wages).not.toHaveAttribute("aria-describedby");
      await expect(pending).not.toContainText("marked to check");
    });
