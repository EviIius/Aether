import { readFileSync } from "node:fs";
import { goAhead, openAttachmentPicker } from "./helpers";
import {
  test,
  expect,
  type Page,
  type APIRequestContext,
} from "@playwright/test";

// Invented garden files only (server/tests/fixtures/documents/generate.py).
const fixtures = "../server/tests/fixtures/documents/";

async function setup(request: APIRequestContext) {
  const pending = await (await request.get("/api/attachments/pending")).json();
  for (const item of pending)
    await request.delete(`/api/attachments/${item.id}`);
  for (const item of await (await request.get("/api/docs")).json())
    await request.delete(`/api/docs/${item.id}`);
  const conn = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: conn.id,
      default_model_id: "fake-chat",
      default_preset_id: null,
      auto_title: false,
    },
  });
}

async function attach(page: Page, name: string) {
  const chooser = await openAttachmentPicker(page);
  await chooser.setFiles(fixtures + name);
  const open = page.getByRole("button", { name: `Open ${name}` });
  await expect(open).toBeVisible();
  await open.click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader).toBeVisible();
  await expect(reader.locator(".reader-name")).toContainText(name);
  return reader;
}

test.beforeEach(async ({ page, request }) => {
  await setup(request);
  await page.goto("/");
});

test("Word opens as a page beside the chat, edits save to a copy @smoke", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "garden.docx");
  await expect(page.locator("[data-slot=reader-panel]")).toBeVisible();
  await expect(reader.locator(".reader-status")).toHaveText("Original");
  const intro = reader.locator(".word-page p", { hasText: "Intro with" });
  await expect(intro).toBeVisible();
  await expect(intro.locator("b")).toHaveText("bold words");
  await expect(
    reader.locator(".word-page p", { hasText: "First bullet" }),
  ).toHaveAttribute("data-marker", /./);
  await intro.click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Added by Avery.");
  await expect(reader.locator(".reader-status")).toHaveText("Unsaved changes");
  // Closing asks first, and Cancel keeps the file open with its changes.
  await reader.getByRole("button", { name: "Close the file" }).click();
  await page
    .getByRole("alertdialog", { name: "Close without saving?" })
    .getByRole("button", { name: "Cancel" })
    .click();
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  await expect(reader.locator(".reader-status")).toHaveText("Unsaved changes");
  await page.keyboard.press("ControlOrMeta+s");
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await expect(
    reader.locator(".word-page p", { hasText: "Added by Avery." }),
  ).toBeVisible();
  // The page is drawn from the saved file, and whoever was typing goes on.
  await reader.locator(".word-page p", { hasText: "Added by Avery." }).click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Twice.");
  await page.keyboard.press("ControlOrMeta+s");
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await page.keyboard.type(" Go on.");
  await expect(
    reader.locator(".word-page p", {
      hasText: "Added by Avery. Twice. Go on.",
    }),
  ).toBeVisible();
  await page.keyboard.press("ControlOrMeta+s");
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await expect(
    reader.getByRole("link", { name: "Download garden (edited).docx" }),
  ).toBeVisible();
  // Back to the original removes the copy.
  await reader.getByRole("button", { name: "More for this file" }).click();
  await page.getByRole("menuitem", { name: "Back to the original" }).click();
  await goAhead(page, "Go back");
  await expect(reader.locator(".reader-status")).toHaveText("Original");
  await expect(
    reader.locator(".word-page p", { hasText: "Added by Avery." }),
  ).toHaveCount(0);
});

test("Excel opens as a grid; typing in a cell saves", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "garden.xlsx");
  const grid = reader.getByRole("group", { name: /: cells$/ });
  await expect(grid).toBeVisible();
  await expect(reader.getByRole("tab", { name: "Steps" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(
    reader.locator(".sheet-cell", { hasText: "$25.00" }),
  ).toBeVisible();
  await reader.locator(".sheet-cell", { hasText: "$25.00" }).click();
  await expect(reader.getByLabel("Selected cell")).toHaveText("C2");
  await page.keyboard.type("30");
  const bar = reader.getByRole("textbox", { name: "Contents of C2" });
  await expect(bar).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(reader.getByLabel("Selected cell")).toHaveText("C3");
  await expect(reader.locator(".reader-status")).toHaveText("Unsaved changes");
  await reader.getByRole("button", { name: "Save" }).click();
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await expect(
    reader.locator(".sheet-cell", { hasText: "$30.00" }),
  ).toBeVisible();
});

test("PowerPoint opens as slides; a title edits in place", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "garden.pptx");
  await expect(reader.locator(".slide-surface").first()).toHaveAttribute(
    "aria-label",
    "Slide 1",
  );
  const title = reader.locator(".slide-text p", { hasText: "Garden co-op" });
  await expect(title).toBeVisible();
  await title.click();
  await page.keyboard.press("End");
  await page.keyboard.type(" 2027");
  await reader.getByRole("button", { name: "Save" }).click();
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await expect(
    reader.locator(".slide-text p", { hasText: "Garden co-op 2027" }),
  ).toBeVisible();
});

test("a table on a slide is a table: a cell edits in place", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "season.pptx");
  const table = reader.getByRole("table");
  await expect(table.getByRole("row")).toHaveCount(3);
  const cell = table.getByRole("row").nth(2).locator(".slide-cell").nth(2);
  await expect(cell).toHaveText("");
  await cell.click();
  await page.keyboard.type("Drew");
  await reader.getByRole("button", { name: "Save" }).click();
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  await expect(table.getByRole("row").nth(2)).toContainText("Drew");
  // The heading's own look came from the table's style, and still does.
  await expect(table.getByRole("row").first().locator("p").first()).toHaveCSS(
    "color",
    "rgb(255, 255, 255)",
  );
});

test("an empty last line stays when something else is changed", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "season.pptx");
  const third = reader.locator(".slide").nth(2);
  await expect(third.getByText("Open day")).toBeVisible();
  // As high as two lines of the box under it.
  const [two, one] = await third
    .locator(".slide-text p")
    .evaluateAll((all) => all.map((p) => p.getBoundingClientRect().height));
  expect(two / one).toBeCloseTo(2, 1);
  await third.getByText("On Saturday").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" at ten");
  const saved = page.waitForRequest((one) =>
    one.url().endsWith("/api/files/edit"),
  );
  await reader.getByRole("button", { name: "Save" }).click();
  const { ref, ops } = (await saved).postDataJSON();
  expect(ops).toEqual([
    {
      ...{ op: "set", id: "s2p1" },
      runs: [{ text: "On Saturday at ten", as: "s2p1:0" }],
    },
  ]);
  await expect(reader.locator(".reader-status")).toHaveText("Your edited copy");
  const model = await (
    await request.get("/api/files/model", { params: { ref } })
  ).json();
  const [box] = model.slides[2].shapes.filter(
    (shape: { fixed?: boolean }) => !shape.fixed,
  );
  expect(box.paragraphs[0].runs[0].text).toBe("Open day\n");
});

test("shapes, the deck's design and a chart are drawn", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await attach(page, "season.pptx");
  const second = reader.locator(".slide").nth(1);
  await expect(second.getByText("Sow in trays")).toBeVisible();
  // The band over the slide is the deck's: seen, and nothing to type into.
  const band = second.locator(".slide-shape[data-fixed]");
  await expect(band).toHaveCount(1);
  await expect(band.locator("[contenteditable]")).toHaveCount(0);
  const chart = second.getByRole("img", { name: /^Harvest in kilos/ });
  await expect(chart).toHaveAccessibleName(
    "Harvest in kilos, Tomatoes, Peppers",
  );
  for (const words of ["June", "July", "August", "Tomatoes", "Peppers"])
    await expect(chart.getByText(words, { exact: true })).toBeVisible();
  // Six bars, and a square for each of the two names.
  await expect(chart.locator("rect")).toHaveCount(8);
  const heights = await chart
    .locator("rect")
    .evaluateAll((bars) =>
      bars.map((bar) => bar.getBoundingClientRect().height).slice(2),
    );
  expect(heights[2]).toBeGreaterThan(heights[1]);
  expect(heights[1]).toBeGreaterThan(heights[0]);
});

test("PDF pages draw with pdf.js, with text to select", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  const reader = await attach(page, "two-pages.pdf");
  await expect(reader.locator(".pdfViewer .page")).toHaveCount(2);
  await expect(reader.locator(".pdfViewer .page canvas").first()).toBeVisible();
  await expect(reader.locator(".textLayer").first()).toContainText(
    "silver orchard",
  );
  await expect(reader.getByText("1 / 2")).toBeVisible();
  await expect(
    reader.getByRole("button", { name: "Highlight" }),
  ).toHaveAttribute("aria-pressed", "false");
  expect(
    errors.filter((text) => /Content Security Policy/i.test(text)),
  ).toEqual([]);
});

test("on a phone the reader fills the screen and the page reflows", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const reader = await attach(page, "garden.docx");
  await expect(page.locator("[data-slot=reader-panel]")).toHaveCount(0);
  await expect(reader.locator(".word-frame")).toHaveAttribute(
    "data-reflow",
    "true",
  );
  const box = await reader.boundingBox();
  expect(box!.width).toBeGreaterThanOrEqual(388);
  await reader.getByRole("button", { name: "Close the file" }).click();
  await expect(reader).toHaveCount(0);
});

test("rows and columns come and go, and the totals follow", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const doc = await (
    await request.post("/api/docs/upload", {
      multipart: {
        file: {
          name: "Budget.xlsx",
          mimeType:
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          buffer: readFileSync("../server/tests/fixtures/files/budget.xlsx"),
        },
      },
    })
  ).json();
  await page.goto("/files");
  await page.getByRole("button", { name: "Open Budget.xlsx" }).click();
  const reader = page.locator("[data-slot=reader]");
  const cells = reader.locator('.sheet-pane[data-part="main"] .sheet-cells');
  const cell = async (name: string) => {
    const model = await (
      await request.get(`/api/files/model?ref=${doc.ref}`)
    ).json();
    const [, column, row] = /^([A-Z])(\d+)$/.exec(name)!;
    const at = [Number(row) - 1, column.charCodeAt(0) - 65];
    return model.sheets[0].cells.find(
      (one: unknown[]) => one[0] === at[0] && one[1] === at[1],
    );
  };
  expect((await cell("B14"))[2]).toBe("15060");
  await expect(cells).toContainText("Dec 2026");

  // A month before the total: the keyboard goes down to it, the menu makes the row.
  await reader.getByRole("group", { name: "Budget: cells" }).focus();
  for (let i = 0; i < 13; i++) await page.keyboard.press("ArrowDown");
  await expect(reader.locator(".sheet-where")).toHaveText("A14");
  const menu = reader.getByRole("button", { name: "Rows and columns" });
  await menu.click();
  await page.getByRole("menuitem", { name: "Insert a row above" }).click();
  await expect.poll(async () => (await cell("B15"))?.[3]).toBe("=SUM(B2:B14)");
  // It's still there, ready to be typed into.
  await expect(reader.locator(".sheet-where")).toHaveText("A14");
  await reader.getByRole("group", { name: "Budget: cells" }).focus();
  await page.keyboard.type("Jan 2027");
  await page.keyboard.press("Tab");
  await page.keyboard.type("1400");
  // It shows in its cell while it's typed, and is saved without Enter first.
  await expect(cells.locator(".sheet-cell[data-edited]").last()).toHaveText(
    "1400",
  );
  await page.keyboard.press("ControlOrMeta+s");
  await expect.poll(async () => (await cell("B15"))?.[2]).toBe("16460");
  await expect(reader.locator(".sheet-where")).toHaveText("B14");
  await expect(reader.locator(".reader-status")).toHaveText("Saved");

  // One with something in it is asked about.
  await menu.click();
  await page.getByRole("menuitem", { name: "Delete row 14" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("Delete row 14?");
  await goAhead(page, "Delete");
  await expect.poll(async () => (await cell("B14"))?.[2]).toBe("15060");

  await menu.click();
  await page.getByRole("menuitem", { name: "Insert a column left" }).click();
  await expect.poll(async () => (await cell("C14"))?.[3]).toBe("=SUM(C2:C13)");
  await request.delete(`/api/docs/${doc.id}`);
});

/** A file in Files, opened in the reader. */
async function opened(page: Page, request: APIRequestContext, name: string) {
  const doc = await (
    await request.post("/api/docs/upload", {
      multipart: {
        file: {
          name,
          mimeType:
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          buffer: readFileSync(`../server/tests/fixtures/files/${name}`),
        },
      },
    })
  ).json();
  await page.goto("/files");
  await page.getByRole("button", { name: `Open ${name}` }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.locator(".sheet-grid")).toBeVisible();
  return { doc, reader };
}

test("a workbook looks as it does in Excel", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const { doc, reader } = await opened(page, request, "plan.xlsx");
  const main = reader.locator('.sheet-pane[data-part="main"]');
  const top = reader.locator('.sheet-pane[data-part="top"]');
  const at = reader.locator(".sheet-where");
  // The table's style, a date in its own format, a formula worked out, a bar behind it.
  await expect(top.locator(".sheet-ground").first()).toHaveCSS(
    "background-color",
    "rgb(79, 129, 189)",
  );
  await expect(main).toContainText("Jan 11, 2027");
  await expect(main).toContainText("$129.50");
  await expect(main.locator(".sheet-meter").first()).toBeVisible();

  // Its heading stays while the rows go by, and only those in view are there.
  await reader.locator(".sheet-grid").evaluate((grid) => {
    grid.scrollTop = grid.scrollHeight;
  });
  await expect(main).toContainText("Jul 10, 2028");
  await expect(top).toContainText("Status");
  await expect(main).not.toContainText("Jan 11, 2027");
  await reader.locator(".sheet-grid").evaluate((grid) => {
    grid.scrollTop = 0;
  });

  // A cell's note, and a cell that is filled in from a list.
  const left = reader.locator('.sheet-pane[data-part="left"]');
  await left
    .locator(".sheet-cell", { hasText: "Sow in trays" })
    .first()
    .click();
  await expect(reader.getByRole("note")).toContainText(
    "Ask Avery which trays are clean.",
  );
  await main.locator(".sheet-cell", { hasText: "Done" }).first().click();
  await expect(at).toHaveText("G3");
  await reader.getByRole("button", { name: "Choose from the list" }).click();
  await page.getByRole("menuitemradio", { name: "Not this year" }).click();
  await expect(at).toHaveText("G3");
  await page.keyboard.press("ControlOrMeta+s");
  await expect(reader.locator(".reader-status")).toHaveText("Saved");
  await expect(main).toContainText("Not this year");

  // Larger, and back.
  const row = reader.locator(".sheet-number", { hasText: /^3$/ });
  const before = (await row.boundingBox())!.height;
  await reader.getByRole("button", { name: "Larger" }).click();
  await expect
    .poll(async () => (await row.boundingBox())!.height)
    .toBeCloseTo(before * 1.1, 0);
  await reader.getByRole("button", { name: /Back to full size/ }).click();

  // A link inside the workbook leads to its cell, beside a chart of the numbers there.
  await main.locator(".sheet-cell", { hasText: "Avery" }).first().click();
  await reader.getByRole("note").getByRole("button").click();
  await expect(reader.getByRole("tab", { name: "People" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(at).toHaveText("B2");
  await expect(reader.locator(".sheet-thing svg").first()).toBeVisible();
  await expect(reader.locator(".sheet-thing")).toContainText("Hours by person");
  await request.delete(`/api/docs/${doc.id}`);
});

test("a sheet on a phone: a heading that stays, and notes at the lower end", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { doc, reader } = await opened(page, request, "plan.xlsx");
  const left = reader.locator('.sheet-pane[data-part="left"]');
  await left
    .locator(".sheet-cell", { hasText: "Sow in trays" })
    .first()
    .click();
  const note = (await reader.getByRole("note").boundingBox())!;
  const grid = (await reader.locator(".sheet-grid").boundingBox())!;
  expect(note.y + note.height).toBeGreaterThan(grid.y + grid.height - 20);
  // The frozen columns stay beside what's scrolled to.
  await reader.locator(".sheet-grid").evaluate((element) => {
    element.scrollLeft = 400;
  });
  await expect(reader.locator('.sheet-pane[data-part="top"]')).toContainText(
    "Status",
  );
  await expect(left).toContainText("Sort the seeds");
  await request.delete(`/api/docs/${doc.id}`);
});

test("a file that can't be drawn leaves the rest of the app as it is", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/files/model*", (route) =>
    route.fulfill({
      json: {
        kind: "slides",
        version: "x",
        size: { width: 960, height: 540 },
        // Its words aren't there: something the page doesn't expect.
        slides: [{ index: 0, shapes: [{ type: "text", paragraphs: [{}] }] }],
      },
    }),
  );
  const reader = await attach(page, "garden.pptx");
  await expect(reader.getByRole("alert")).toContainText(
    "The file is as it was",
  );
  await expect(
    reader.getByRole("link", { name: /^Download garden/ }),
  ).toBeVisible();
  const box = page.getByRole("textbox", { name: "Message" });
  await box.fill("Still here");
  await reader.getByRole("button", { name: "Close the file" }).click();
  await expect(box).toHaveValue("Still here");
});

test("a long document stays where it is when it's saved", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const doc = await (
    await request.post("/api/docs/upload", {
      multipart: {
        file: {
          name: "Long notes.md",
          mimeType: "text/markdown",
          buffer: Buffer.from(
            Array.from({ length: 200 }, (_, n) => `Line ${n + 1}`).join("\n"),
          ),
        },
      },
    })
  ).json();
  await page.goto("/files");
  await page.getByRole("button", { name: "Open Long notes.md" }).click();
  const text = page.locator(".text-editor");
  await text.evaluate((element) => {
    element.scrollTop = 1500;
  });
  await text.evaluate((element: HTMLTextAreaElement) => {
    element.focus({ preventScroll: true });
    element.setSelectionRange(element.value.length, element.value.length);
  });
  await page.keyboard.type(" and the end");
  await text.evaluate((element) => {
    element.scrollTop = 1500;
  });
  await page.keyboard.press("ControlOrMeta+s");
  await expect(page.locator(".reader-status")).toHaveText("Saved");
  expect(await text.evaluate((element) => element.scrollTop)).toBe(1500);
  // And whoever was typing goes on.
  await page.keyboard.type("!");
  await expect(text).toHaveValue(/ and the end!$/);
  await request.delete(`/api/docs/${doc.id}`);
});
