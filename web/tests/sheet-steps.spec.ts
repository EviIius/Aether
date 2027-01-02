import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { desk, emptied, phone } from "./document";
import { settle } from "./helpers";

// Charts, pivot tables and looks a model drafts in spreadsheets, and the questions it asks them
// (SPEC §F23). A scripted model asks for them; the list is invented.
const SPENDING = "../server/tests/fixtures/files/spending.xlsx";
const ORDERS = {
  name: "orders.csv",
  mimeType: "text/csv",
  buffer: Buffer.from(
    "id,placed,customer,total\n007,13/01/2027,Avery,12.50\n008,14/01/2027,Blake,1200.00\n009,02/02/2027,Casey,99\n",
  ),
};
type Step = Record<string, unknown>;

test.beforeEach(async ({ request }) => {
  await emptied(request);
  for (const item of (await (await request.get("/api/inbox")).json()).items)
    if (item.kind === "edit")
      await request.post(`/api/edits/${item.id}/dismiss`);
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
});

async function begin(
  page: Page,
  file: string | typeof ORDERS = SPENDING,
  size = desk,
) {
  await page.setViewportSize(size);
  await page.goto("/");
  await page.locator(".composer-file-input").setInputFiles(file);
  await expect(
    page.locator(
      ".composer :is([data-slot=document-chip], [data-slot=attachment-chip])",
    ),
  ).toHaveCount(1);
}

async function say(page: Page, tool: string, args: unknown) {
  await page
    .locator(".composer textarea")
    .fill(`Do it.\n#do ${tool} ${JSON.stringify(args)}\n#say Have a look.`);
  await page.getByRole("button", { name: "Send message" }).click();
}

const steps = (page: Page, ...list: Step[]) =>
  say(page, "edit_sheet", { steps: list });

const PIVOT = [
  {
    action: "pivot",
    rows: ["Date"],
    columns: ["Category"],
    values: ["Amount"],
    title: "By month",
  },
  { action: "chart", kind: "line", title: "Spending over time" },
];

test("a chart is seen on the card, goes with its pivot table, and is applied @smoke", async ({
  page,
}) => {
  await begin(page);
  await steps(
    page,
    ...PIVOT,
    { action: "sort", by: ["Amount desc"] },
    { action: "add_total" },
  );
  const card = page.getByRole("region", {
    name: "Review the changes to spending.xlsx",
  });
  await expect(card).toContainText("4 changes to review");
  const looks = card.getByRole("list", { name: "How it will look" });
  const see = (what: string) =>
    looks.getByRole("button", { name: `${what}: see it in the file` });
  await expect(
    see("The chart on By month").locator("svg").last(),
  ).toContainText("Spending over time");
  await expect(see("The pivot table on By month")).toBeVisible();
  // The list from its top, as it's sorted, and its end with the total.
  await expect(see("The table on Spending")).toHaveCount(2);
  await expect(see("The table on Spending").last()).toContainText("3952.95");

  // The chart draws the pivot table: without that there's none.
  const tick = (name: string) => card.getByRole("checkbox", { name });
  await tick("Pivot table: Amount by month and Category").uncheck();
  await expect(tick('Line chart "Spending over time"')).not.toBeChecked();
  await expect(
    card.getByRole("button", { name: "Apply 2 changes" }),
  ).toBeEnabled();
  await expect(looks.getByRole("button")).toHaveCount(2);
  await tick('Line chart "Spending over time"').check();
  await expect(tick("Pivot table: Amount by month")).toBeChecked();
  await expect(looks.getByRole("button")).toHaveCount(4);

  // In the file, it's on its sheet.
  await see("The chart on By month").click();
  const reader = page.locator("[data-slot=reader]");
  await expect(
    reader.getByRole("tab", { name: "By month", selected: true }),
  ).toBeVisible();
  await expect(reader.getByText("Spending over time").first()).toBeVisible();
  await card.getByRole("button", { name: "Apply 4 changes" }).click();
  const done = page.getByRole("region", {
    name: "Applied changes to spending.xlsx",
  });
  await expect(done).toContainText("4 changes applied");
  await expect(reader.getByRole("tab", { name: "By month" })).toBeVisible();
  await reader.getByRole("tab", { name: "Spending" }).click();
  await expect(reader.getByText("3952.95").first()).toBeVisible();
  await done.getByRole("button", { name: "Undo" }).click();
  await expect(reader.getByRole("tab", { name: "By month" })).toHaveCount(0);
  await expect(card).toContainText("4 changes to review");
});

test("the next answer goes on from there", async ({ page }) => {
  await begin(page);
  await steps(
    page,
    { action: "chart", title: "Spending by category" },
    { action: "sort", by: ["Date"] },
  );
  const cards = page.locator("[data-slot=edit-card]");
  await expect(cards).toContainText("2 changes to review");
  await cards.getByRole("checkbox", { name: "Sort by Date" }).uncheck();
  await steps(page, {
    action: "chart",
    kind: "pie",
    replaces: "Spending by category",
  });
  await expect(cards).toHaveCount(2);
  await expect(cards.last()).toContainText("2 changes to review");
  // What was left out stays left out.
  await expect(
    cards.last().getByRole("checkbox", { name: "Sort by Date" }),
  ).not.toBeChecked();
  await expect(
    cards.last().getByRole("button", { name: "Apply 1 change" }),
  ).toBeEnabled();
  await expect(cards.last()).toContainText('Pie chart "Spending by category"');
  await expect(cards.first()).toContainText("Changed further below");
  await expect(
    cards.first().getByRole("button", { name: /Apply|Discard/ }),
  ).toHaveCount(0);
  await cards.last().getByRole("button", { name: "Discard" }).click();
  await expect(cards.first()).toContainText("2 changes to review");
});

test("what a CSV can't hold becomes a workbook in Files", async ({
  page,
  request,
}) => {
  await begin(page, ORDERS);
  await steps(page, { action: "tidy" }, { action: "add_total" });
  const card = page.getByRole("region", { name: "Review orders.xlsx" });
  await expect(card).toContainText("New file, 2 changes");
  await expect(card.getByText("007")).toBeVisible();
  await card.getByRole("button", { name: "Save to Files" }).click();
  const saved = page.getByRole("region", { name: "Saved orders.xlsx" });
  await expect(saved).toContainText("Saved to Files");
  const there = async () =>
    (await (await request.get("/api/docs")).json()).map(
      (one: { name: string }) => one.name,
    );
  expect(await there()).toEqual(["orders.xlsx"]);
  await saved.getByRole("button", { name: "Open", exact: true }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.getByText("$1,311.50")).toBeVisible();
  await reader.getByRole("button", { name: "Close" }).click();
  await saved.getByRole("button", { name: "Undo" }).click();
  await expect(card).toContainText("2 changes");
  expect(await there()).toEqual([]);
});

test("a question shows how it was worked out", async ({ page }) => {
  await begin(page);
  await say(page, "query_table", {
    sql: "SELECT SUM(Amount) FROM data WHERE Category = 'Food'",
  });
  const work = page.getByTestId("agent-activity").first();
  await expect(work).toContainText("Worked it out from spending.xlsx");
  await work.getByRole("button").first().click();
  await expect(work).toContainText("= 1,119.02");
  await expect(work.locator(".work-code")).toHaveText(
    "SELECT SUM(Amount)\nFROM data\nWHERE Category = 'Food'",
  );
});

test("on a phone the looks go sideways, and the rest stays in place", async ({
  page,
}) => {
  await begin(page, SPENDING, phone);
  await steps(page, ...PIVOT, { action: "sort", by: ["Amount desc"] });
  const card = page.locator("[data-slot=edit-card]");
  const looks = card.getByRole("list", { name: "How it will look" });
  await expect(looks.getByRole("button")).toHaveCount(3);
  await settle(page);
  const wide = await looks.evaluate((list) => ({
    more: list.scrollWidth > list.clientWidth,
    page: document.documentElement.scrollWidth <= innerWidth,
    // About as high as the first one: nothing empty below it.
    high: Math.max(
      ...[...list.querySelectorAll(".sheet-look")].map(
        (one) => one.getBoundingClientRect().height,
      ),
    ),
    first: list.querySelector(".sheet-look")!.getBoundingClientRect().height,
  }));
  expect(wide.more && wide.page).toBe(true);
  expect(wide.high).toBeLessThanOrEqual(Math.max(180, wide.first) + 1);
  expect(
    (await new AxeBuilder({ page }).include("[data-slot=edit-card]").analyze())
      .violations,
  ).toEqual([]);
  await looks.getByRole("button").first().click();
  await expect(
    page.locator("[data-slot=reader]").getByText("Spending over time").first(),
  ).toBeVisible();
});
