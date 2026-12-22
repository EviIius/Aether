import { test, expect, type APIRequestContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The fake model repeats whatever follows "#planner:", so the answer is this invented note.
const ask =
  "#planner:# Invented lantern notes\n\nLanterns in this invented town are blue.";

/** Leave nothing of these tests behind for the ones that run after them. */
async function cleanUp(request: APIRequestContext) {
  for (const routine of await (await request.get("/api/routines")).json())
    if (routine.prompt.includes("Invented lantern notes"))
      await request.delete(`/api/routines/${routine.id}`);
  const index = await (await request.get("/api/library")).json();
  for (const document of index.documents)
    if (document.filename === "Invented lantern notes.md")
      await request.delete(`/api/library/documents/${document.id}`);
  for (const collection of index.collections)
    if (collection.name === "Invented briefs")
      await request.delete(`/api/library/collections/${collection.id}`);
}

test.afterEach(async ({ request }) => cleanUp(request));

async function setup(request: APIRequestContext) {
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-chat",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": false,
    },
  });
  // Made once per test run; a second test finds it there.
  await request.post("/api/library/collections", {
    data: { name: "Invented briefs" },
  });
}

test("an answer saves into the Library, once @smoke", async ({
  page,
  request,
}) => {
  await setup(request);
  await page.goto("/");
  await page.locator(".composer textarea").fill(ask);
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(
    page
      .locator(".prose-answer")
      .getByText("Lanterns in this invented town are blue.")
      .last(),
  ).toBeVisible();

  const openSave = async () => {
    await page.getByRole("button", { name: "More actions" }).last().click();
    await page.getByRole("menuitem", { name: "Save to Library" }).click();
  };
  await openSave();
  const menu = page.getByRole("menu", { name: "Save to Library" });
  await expect(menu.getByRole("menuitem", { name: "Unfiled" })).toBeVisible();
  const briefs = menu.getByRole("menuitem", { name: "Invented briefs" });
  await expect(briefs).toBeVisible();
  const violations = (
    await new AxeBuilder({ page })
      .include('[role="menu"][aria-label="Save to Library"]')
      .analyze()
  ).violations;
  expect(violations).toEqual([]);
  await briefs.click();
  await expect(page.getByText("Saved to Invented briefs")).toBeVisible();

  const index = await (await request.get("/api/library")).json();
  const saved = index.documents.find(
    (d: { filename: string }) => d.filename === "Invented lantern notes.md",
  );
  const collection = index.collections.find(
    (c: { name: string }) => c.name === "Invented briefs",
  );
  expect(saved.collection_id).toBe(collection.id);

  // The same answer again: said, not saved twice.
  await expect(page.getByRole("menu")).toHaveCount(0);
  await openSave();
  await page
    .getByRole("menu", { name: "Save to Library" })
    .getByRole("menuitem", { name: "Unfiled" })
    .click();
  await expect(page.getByText("Already in your Library")).toBeVisible();
});

test("a routine can file each result into a collection", async ({
  page,
  request,
}) => {
  await setup(request);
  await page.goto("/");
  await page.locator(".composer textarea").fill(ask);
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(
    page
      .locator(".prose-answer")
      .getByText("Lanterns in this invented town are blue.")
      .last(),
  ).toBeVisible();
  await page
    .locator("header.topbar")
    .getByRole("button", { name: /^Actions for / })
    .click();
  await page.getByRole("menuitem", { name: "Repeat on a schedule…" }).click();
  const dialog = page.getByRole("dialog", { name: "Repeat on a schedule" });
  const library = dialog.getByRole("switch", {
    name: /Save each result to the Library/,
  });
  await expect(library).not.toBeChecked();
  await expect(
    dialog.getByRole("combobox", { name: "Collection for results" }),
  ).toBeHidden();
  await library.click();
  const where = dialog.getByRole("combobox", {
    name: "Collection for results",
  });
  await expect(where).toHaveText("Unfiled");
  await where.click();
  await page.getByRole("option", { name: "Invented briefs" }).click();
  await dialog.getByRole("button", { name: "Make it a routine" }).click();
  await expect(dialog).toBeHidden();

  const routines = await (await request.get("/api/routines")).json();
  const collections = (await (await request.get("/api/library")).json())
    .collections;
  const briefs = collections.find(
    (c: { name: string }) => c.name === "Invented briefs",
  );
  expect(
    routines.some(
      (r: { library: boolean; collection_id: string }) =>
        r.library && r.collection_id === briefs.id,
    ),
  ).toBe(true);
});
