import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import {
  test,
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { goAhead, settle } from "./helpers";

// Files in Files save themselves, as in Google Docs, and what they were before stays there to go
// back to. All files are invented (server/tests/fixtures).
const FIXTURES = "../server/tests/fixtures";
const desk = { width: 1440, height: 900 };
const phone = { width: 393, height: 852 };

test.beforeEach(async ({ request }) => {
  for (const item of await (await request.get("/api/docs")).json())
    await request.delete(`/api/docs/${item.id}`);
});

/** Puts a file in Files, and says how it's called there. */
async function put(
  request: APIRequestContext,
  name: string,
  folder = "documents",
) {
  const made = await request.post("/api/docs/upload", {
    multipart: {
      file: {
        name,
        mimeType: "application/octet-stream",
        buffer: readFileSync(`${FIXTURES}/${folder}/${name}`),
      },
    },
  });
  return `doc:${(await made.json()).id}`;
}

async function open(page: Page, name: string, size = desk) {
  await page.setViewportSize(size);
  await page.goto("/files");
  await page.getByRole("button", { name: `Open ${name}` }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(
    reader.locator(".word-run p, .sheet-cell, .slide p").first(),
  ).toBeVisible();
  return reader;
}

const status = (reader: Locator) => reader.locator(".reader-status");
const saved = (reader: Locator) =>
  expect(status(reader)).toHaveText("Saved", { timeout: 10_000 });

const info = async (request: APIRequestContext, ref: string) =>
  (await request.get("/api/files/info", { params: { ref } })).json();
const model = async (request: APIRequestContext, ref: string) =>
  (await request.get("/api/files/model", { params: { ref } })).json();

type Block = { type: string; id?: string; runs?: { text?: string }[] };
/** What the file itself says, outside its tables. */
const said = async (request: APIRequestContext, ref: string) =>
  ((await model(request, ref)).blocks as Block[])
    .filter((block) => block.type === "p")
    .map((block) => block.runs!.map((run) => run.text ?? "").join(""));

const words = (reader: Locator, text: string | RegExp) =>
  reader.locator(".word-run p", { hasText: text }).first();

test("a document saves itself while it's typed into, and an undo goes all the way back @smoke", async ({
  page,
  request,
}) => {
  const ref = await put(request, "handbook.docx");
  const { version } = await info(request, ref);
  const reader = await open(page, "handbook.docx");
  await expect(status(reader)).toHaveText("In Files");
  await expect(reader.getByRole("button", { name: "Save" })).toHaveCount(0);
  const undo = reader.getByRole("button", { name: "Undo" });
  await expect(undo).toBeDisabled();

  const line = words(reader, "Water early");
  await line.click();
  await page.keyboard.press("End");
  const own = await line.elementHandle();
  await page.keyboard.type(" Every day.");
  await expect(status(reader)).toHaveText("Saving…");
  await saved(reader);
  expect((await said(request, ref)).join("\n")).toContain("Every day.");
  // Nothing was drawn anew under the caret: he goes on where he was.
  expect(await own!.evaluate((element) => element.isConnected)).toBe(true);
  await page.keyboard.type(" At six.");
  await expect(line).toContainText("Every day. At six.");
  await saved(reader);
  expect((await said(request, ref)).join("\n")).toContain("day. At six.");

  while (await undo.isEnabled()) await undo.click();
  await expect(line).not.toContainText("Every day.");
  await saved(reader);
  // It's the very file it was, not only the same words.
  await expect
    .poll(async () => (await info(request, ref)).version)
    .toBe(version);

  // A download has the last letter in it.
  await line.click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Twice.");
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    reader.getByRole("link", { name: /^Download/ }).click(),
  ]);
  const now = await request.get("/api/files/download", { params: { ref } });
  expect((await said(request, ref)).join("\n")).toContain("Twice.");
  expect(readFileSync(await download.path()).equals(await now.body())).toBe(
    true,
  );

  // Closed at once, with what was typed last in it, and without a question.
  await line.click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Now.");
  await reader.getByRole("button", { name: "Close the file" }).click();
  await expect(reader).toHaveCount(0);
  await expect
    .poll(async () => (await said(request, ref)).join("\n"))
    .toContain("Now.");
});

test("what's deleted over the end of a page comes back whole", async ({
  page,
  request,
}) => {
  const ref = await put(request, "handbook.docx");
  const before = await said(request, ref);
  const reader = await open(page, "handbook.docx");
  await expect(reader.locator(".word-sheet")).toHaveCount(6);
  const seen = () =>
    reader
      .locator(".word-run p")
      .evaluateAll((all) => all.map((p) => (p as HTMLElement).innerText));
  const first = await seen();
  // From one page into the next, up to a table: what follows moves up.
  await words(reader, "Keep them clear").evaluate((from) => {
    const to = [...document.querySelectorAll(".word-run p")].find((p) =>
      p.textContent!.startsWith("Water early"),
    )!;
    from.closest<HTMLElement>("[contenteditable=true]")!.focus();
    getSelection()!.setBaseAndExtent(from, 0, to, to.childNodes.length);
  });
  await page.keyboard.press("Backspace");
  await expect(words(reader, "Water rota")).toHaveCount(0);
  await expect(reader.locator(".word-sheet")).toHaveCount(5);
  await saved(reader);
  expect(await said(request, ref)).toHaveLength(before.length - 2);

  await page.keyboard.press("ControlOrMeta+z");
  await expect(reader.locator(".word-sheet")).toHaveCount(6);
  expect(await seen()).toEqual(first);
  await saved(reader);
  await expect.poll(() => said(request, ref)).toEqual(before);

  // And goes again.
  await page.keyboard.press("ControlOrMeta+Shift+z");
  await expect(words(reader, "Water rota")).toHaveCount(0);
  await saved(reader);
  await expect
    .poll(async () => (await said(request, ref)).length)
    .toBe(before.length - 2);
});

test("⌘B makes letters bold in an open file, and leaves the side menu alone", async ({
  page,
  request,
}) => {
  await put(request, "handbook.docx");
  await put(request, "season.pptx");
  let reader = await open(page, "handbook.docx");
  const menu = page.getByRole("link", { name: "Files", exact: true });
  await words(reader, "Water early").dblclick({ position: { x: 14, y: 8 } });
  await page.keyboard.press("ControlOrMeta+b");
  await expect(words(reader, "Water early").locator("b")).toHaveText("Water");
  await expect(menu).toBeVisible();
  reader = await open(page, "season.pptx");
  const box = reader.locator(".slide-text p", { hasText: "Open day" }).first();
  await box.locator("span").first().dblclick();
  const plain = await box.locator("b").count();
  await page.keyboard.press("ControlOrMeta+i");
  await expect(box.locator("i")).toHaveCount(1);
  await page.keyboard.press("ControlOrMeta+z");
  await expect(box.locator("i")).toHaveCount(0);
  expect(await box.locator("b").count()).toBe(plain);
  await expect(menu).toBeVisible();
});

test("spaces and signs that aren't on a keyboard stay as they are", async ({
  page,
  request,
}) => {
  const ref = await put(request, "handbook.docx");
  const wide = "　　Beds 1 to 4, 12\u00a0000\u2009l a year, co\u00adop 👩‍🌾";
  const { version } = await info(request, ref);
  await request.post("/api/files/edit", {
    data: {
      ref,
      version,
      ops: [{ op: "set", id: "p3", runs: [{ text: wide }] }],
    },
  });
  expect((await said(request, ref))[3]).toBe(wide);
  const reader = await open(page, "handbook.docx");
  await words(reader, "Beds 1 to 4").click();
  await page.keyboard.press("End");
  const [sent] = await Promise.all([
    page.waitForRequest((one) => one.url().endsWith("/api/files/edit")),
    page.keyboard.type("  now"),
  ]);
  // Nothing else has changed.
  expect(sent.postDataJSON().ops).toEqual([
    { op: "set", id: "p3", runs: [{ text: `${wide}  now`, as: "p3:0" }] },
  ]);
  await saved(reader);
  expect((await said(request, ref))[3]).toBe(`${wide}  now`);
});

for (const [where, size] of Object.entries({ desk, phone }))
  test(`earlier versions are there to look at and to go back to on a ${where}`, async ({
    page,
    request,
  }) => {
    const ref = await put(request, "handbook.docx");
    const { version } = await info(request, ref);
    const reader = await open(page, "handbook.docx", size);
    const more = reader.getByRole("button", { name: "More for this file" });
    const list = page.getByRole("dialog", { name: "Earlier versions" });
    const look = async () => {
      await more.click();
      await page.getByRole("menuitem", { name: "Earlier versions" }).click();
      await expect(list).toBeVisible();
    };
    await look();
    await expect(list).toContainText("There are none yet.");
    await page.keyboard.press("Escape");
    await expect(list).toHaveCount(0);

    await words(reader, "Water early").click();
    await page.keyboard.press("End");
    await page.keyboard.type(" Every day.");
    // Not even saved yet, it's all there when he looks.
    await look();
    await expect(list.getByRole("listitem")).toHaveCount(1);
    await expect(list.getByRole("listitem")).toContainText(/Today|Just now/i);
    await settle(page);
    const axe = await new AxeBuilder({ page })
      .include("[role=dialog]")
      .analyze();
    expect(axe.violations).toEqual([]);

    await list.getByRole("button", { name: /^Restore/ }).click();
    await expect(list).toHaveCount(0);
    await expect(words(reader, "Water early")).not.toContainText("Every day");
    expect((await info(request, ref)).version).toBe(version);
    // Going back is taken back with a tap.
    await page
      .locator("[data-sonner-toast]")
      .getByRole("button", { name: "Undo" })
      .click();
    await expect(words(reader, "Water early")).toContainText("Every day.");
    expect((await said(request, ref)).join("\n")).toContain("Every day.");

    // As a file of its own, this one stays as it is.
    await look();
    await list
      .getByRole("button", { name: /^Open a copy/ })
      .last()
      .click();
    await expect(list).toHaveCount(0);
    await expect(reader.locator(".reader-name")).toContainText(
      /handbook \(.+\)\.docx/,
    );
    await expect(words(reader, "Water early")).not.toContainText("Every day");
    expect(await (await request.get("/api/docs")).json()).toHaveLength(2);
  });

test("a file that was changed somewhere else asks which one it should be", async ({
  page,
  request,
}) => {
  const ref = await put(request, "handbook.docx");
  const elsewhere = async (text: string) => {
    const { version } = await info(request, ref);
    await request.post("/api/files/edit", {
      data: { ref, version, ops: [{ op: "set", id: "p2", runs: [{ text }] }] },
    });
  };
  const reader = await open(page, "handbook.docx");
  const question = page.getByRole("alertdialog", {
    name: "This file was changed somewhere else",
  });
  await elsewhere("Hello from the phone");
  await words(reader, "Water early").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Every day.");
  await expect(question).toBeVisible();
  await goAhead(page, "Keep mine");
  await saved(reader);
  let all = (await said(request, ref)).join("\n");
  expect(all).toContain("Every day.");
  expect(all).not.toContain("Hello from the phone");

  // The other one is under earlier versions. This time it's taken.
  await elsewhere("Hello again");
  await words(reader, "Water early").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Twice.");
  await expect(question).toBeVisible();
  await goAhead(page, "Take the other");
  await expect(words(reader, "Hello again")).toBeVisible();
  await expect(words(reader, "Water early")).not.toContainText("Twice.");
  all = (await said(request, ref)).join("\n");
  expect(all).toContain("Every day.");
  expect(all).not.toContain("Twice.");
  // Even so, his is kept.
  const [last] = await (
    await request.get(`/api/docs/${ref.slice(4)}/versions`)
  ).json();
  const copy = await request.post("/api/docs/copy", {
    data: { ref, version: last.version },
  });
  expect((await said(request, (await copy.json()).ref)).join("\n")).toContain(
    "Twice.",
  );
  // He goes on in the other one.
  await words(reader, "Hello again").click();
  await page.keyboard.press("End");
  await page.keyboard.type(", Avery");
  await saved(reader);
  expect((await said(request, ref)).join("\n")).toContain("Hello again, Avery");
});

test("a file that's only looked at shows what was saved on another device", async ({
  page,
  request,
}) => {
  const ref = await put(request, "handbook.docx");
  const reader = await open(page, "handbook.docx");
  const { version } = await info(request, ref);
  await request.post("/api/files/edit", {
    data: {
      ref,
      version,
      ops: [{ op: "set", id: "p2", runs: [{ text: "Hello from the phone" }] }],
    },
  });
  // He comes back to this window.
  await page.evaluate(() => dispatchEvent(new Event("visibilitychange")));
  await expect(words(reader, "Hello from the phone")).toBeVisible();
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  // And goes on from there.
  await words(reader, "Hello from the phone").click();
  await page.keyboard.press("End");
  await page.keyboard.type(", and from here");
  await saved(reader);
  expect(await said(request, ref)).toContain(
    "Hello from the phone, and from here",
  );
});

test("without a connection it's kept on the page and saved once there is one", async ({
  page,
  request,
}) => {
  const ref = await put(request, "handbook.docx");
  const reader = await open(page, "handbook.docx");
  await page.route("**/api/files/edit", (route) => route.abort());
  await words(reader, "Water early").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Every day.");
  await expect(status(reader)).toHaveText("Not saved yet");
  // Not lost with a tap on the cross.
  await reader.getByRole("button", { name: "Close the file" }).click();
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await page.getByRole("alertdialog").getByRole("button").first().click();
  await expect(words(reader, "Water early")).toContainText("Every day.");
  await page.unroute("**/api/files/edit");
  await saved(reader);
  expect((await said(request, ref)).join("\n")).toContain("Every day.");
});

test("a workbook is worked out anew after each save, and stays where he is", async ({
  page,
  request,
}) => {
  const ref = await put(request, "plan.xlsx", "files");
  const reader = await open(page, "plan.xlsx");
  const main = reader.locator('.sheet-pane[data-part="main"]');
  const cells = async () =>
    ((await model(request, ref)).sheets[0].cells as [number, number, string][])
      .map(([r, c, shown]) => `${r}:${c}=${shown}`)
      .join(" ");
  const first = await cells();
  const { version } = await info(request, ref);
  await main.locator(".sheet-cell", { hasText: "$18.50" }).first().click();
  await reader.locator(".sheet-grid").press("ArrowLeft");
  const where = reader.locator(".sheet-where");
  const at = (await where.innerText()).trim();
  // Half typed it isn't there yet.
  await page.keyboard.type("9");
  await page.waitForTimeout(1600);
  expect(await cells()).toBe(first);
  await page.keyboard.press("Escape");
  await page.keyboard.type("9");
  await page.keyboard.press("Enter");
  await saved(reader);
  await expect.poll(cells).toContain("1:5=$166.50");
  await expect(
    main.locator(".sheet-cell", { hasText: "$166.50" }),
  ).toBeVisible();
  // Enter went on to the cell below, and he's still there.
  expect(at).toBe("E2");
  await expect(where).toHaveText("E3");
  await reader.getByRole("button", { name: "Undo" }).click();
  await saved(reader);
  await expect.poll(cells).toBe(first);
  await expect
    .poll(async () => (await info(request, ref)).version)
    .toBe(version);
  // Closed in the middle of a cell, that's in it.
  await page.keyboard.type("4");
  await reader.getByRole("button", { name: "Close the file" }).click();
  await expect(reader).toHaveCount(0);
  await expect.poll(cells).not.toBe(first);
});
