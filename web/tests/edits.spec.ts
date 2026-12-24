import {
  test,
  expect,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { settle } from "./helpers";

// Changes a model drafts to files (SPEC §F23). A scripted model asks for them ("#do <tool>
// {…}" lines); the files are the invented garden ones of the server's tests.
const fixtures = "../server/tests/fixtures/";
const call = (tool: string, args: unknown) =>
  `#do ${tool} ${JSON.stringify(args)}`;

test.beforeEach(async ({ request }) => {
  for (const item of await (await request.get("/api/docs")).json())
    await request.delete(`/api/docs/${item.id}`);
  for (const item of await (
    await request.get("/api/attachments/pending")
  ).json())
    await request.delete(`/api/attachments/${item.id}`);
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

async function send(page: Page, ...lines: string[]) {
  await page.locator(".composer textarea").fill(lines.join("\n"));
  await page.getByRole("button", { name: "Send message" }).click();
}

const info = async (request: APIRequestContext, ref: string) =>
  (await request.get(`/api/files/info?ref=${encodeURIComponent(ref)}`)).json();

test("changes to a document are reviewed, applied and taken back @smoke", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page
    .locator(".composer-file-input")
    .setInputFiles(fixtures + "documents/garden.docx");
  await expect(page.locator("[data-slot=document-chip]").first()).toBeVisible();
  await send(
    page,
    "Tidy this up.",
    call("open_file", {}),
    call("edit_file", {
      changes: [
        { line: 1, text: "Garden plot plan 2027" },
        { line: 4, action: "insert_after", text: "- Bring gloves" },
        { line: 6, action: "delete" },
        { line: 15, action: "add_row_after", text: "C3 | 12 | $9.00" },
      ],
    }),
    "#say I've drafted four changes to the plan.",
  );
  const card = page.getByRole("region", {
    name: "Review the changes to garden.docx",
  });
  await expect(card).toContainText("4 changes to review");
  await expect(card.locator("ins").first()).toHaveText("2027");
  await expect(card.getByRole("row", { name: "C3 12 $9.00" })).toBeVisible();
  const ref = `attachment:${await page
    .locator("[data-slot=message-attachments] [data-slot=document-chip]")
    .first()
    .evaluate(async () => {
      const chat = location.pathname.split("/").at(-1);
      const { messages } = await (await fetch(`/api/chats/${chat}`)).json();
      return messages[0].attachments[0].id;
    })}`;
  expect((await info(request, ref)).edited).toBe(false);

  // One of them stays as it was.
  await card
    .getByRole("checkbox", { name: "Remove from Steps", exact: true })
    .uncheck();
  await card.getByRole("button", { name: "Apply 3 changes" }).click();
  const done = page.getByRole("region", {
    name: "Applied changes to garden.docx",
  });
  await expect(done).toContainText("3 of 4 changes applied");
  expect((await info(request, ref)).edited).toBe(true);
  await done.getByRole("button", { name: /Show what changed/ }).click();
  await expect(done.getByText("Left out")).toBeVisible();
  await done.getByRole("button", { name: "Open", exact: true }).click();
  const paper = page.locator("[data-slot=reader] .word-page");
  await expect(paper).toContainText("Garden plot plan 2027");
  await expect(paper).toContainText("Bring gloves");
  await expect(paper).toContainText("Nested one");
  await expect(paper).toContainText("C3");
  await expect(page.getByTestId("agent-activity").first()).toContainText(
    "Drafted changes to garden.docx",
  );

  // Taken back, the file is the original again and the changes wait, ticked as they were.
  await done.getByRole("button", { name: "Undo" }).click();
  await expect(card).toContainText("4 changes to review");
  await expect(
    card.getByRole("button", { name: "Apply 3 changes" }),
  ).toBeVisible();
  await expect(paper).not.toContainText("Bring gloves");
  expect((await info(request, ref)).edited).toBe(false);

  await card.getByRole("button", { name: "Discard" }).click();
  await expect(page.getByText("Discarded the changes to")).toBeVisible();
  await page.getByRole("button", { name: "Bring back" }).click();
  await expect(card).toBeVisible();
});

test("changes are looked at in the file, one after the other, and applied there", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page
    .locator(".composer-file-input")
    .setInputFiles(fixtures + "files/budget.xlsx");
  await expect(page.locator("[data-slot=document-chip]").first()).toBeVisible();
  await send(
    page,
    "June's rent was 1500, and January comes in.",
    call("open_file", {}),
    call("edit_cells", {
      changes: [
        { cell: "B7", values: [["1500"]] },
        {
          action: "insert_rows",
          cell: "A14",
          values: [["1/1/2027", 1400, 300, 50, "=SUM(B14:D14)"]],
        },
      ],
    }),
    "#say Both are drafted.",
  );
  const card = page.getByRole("region", {
    name: "Review the changes to budget.xlsx",
  });
  await expect(card).toContainText("Jun 2026, Rent");
  const results = card.locator(".edit-results");
  await expect(results).toContainText("Total, Rent");
  await expect(results).toContainText("16710");
  // With June left out the total is another one.
  const june = card.getByRole("checkbox", { name: /Jun 2026, Rent/ });
  await june.uncheck();
  await expect(results).toContainText("16460");
  await june.check();

  await card.getByRole("button", { name: /See the changes in/ }).click();
  const reader = page.locator("[data-slot=reader][data-draft]");
  await expect(reader).toContainText("Not applied yet");
  await expect(reader).toContainText("1 of 2");
  await expect(reader.locator(".sheet-where")).toHaveText("B7");
  await expect(reader.locator(".sheet-was")).toHaveText("Was $1,250.00");
  await expect(
    reader.locator('.sheet-cell[data-mark="change"]').first(),
  ).toHaveText("$1,500.00");
  await expect(
    reader.locator('.sheet-cell[data-mark="result"]').first(),
  ).toBeVisible();
  // It's to look at: nothing can be typed.
  await reader.getByRole("group", { name: "Budget: cells" }).press("x");
  await expect(reader.getByLabel("Contents of B7")).toHaveValue("1500");
  await reader.getByRole("button", { name: "Next change" }).click();
  await expect(reader.locator(".sheet-where")).toHaveText("A14");
  // The tick here is the tick on the card.
  await reader.getByRole("checkbox").uncheck();
  await expect(
    card.getByRole("button", { name: "Apply 1 change" }),
  ).toBeVisible();
  await expect(reader.locator('.sheet-cell[data-mark="add"]')).toHaveCount(0);
  await reader.getByRole("checkbox").check();
  await reader.getByRole("button", { name: "Apply 2 changes" }).click();
  await expect(
    page.getByRole("region", { name: "Applied changes to budget.xlsx" }),
  ).toContainText("2 changes applied");
  // It's the file itself again, to read and to change.
  await expect(page.locator("[data-slot=reader][data-draft]")).toHaveCount(0);
  await expect(page.locator("[data-slot=reader]")).toContainText(
    "Your edited copy",
  );
  await expect(
    page.locator('.sheet-pane[data-part="main"] .sheet-cells'),
  ).toContainText("Jan 2027");
  await page.getByRole("button", { name: "Undo" }).last().click();
  await expect(card).toBeVisible();
});

test("a file picked by name is that file, and Ask puts the open one in the message box", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const doc = await (
    await request.post("/api/docs/upload", {
      multipart: {
        file: {
          name: "Shopping.md",
          mimeType: "text/markdown",
          buffer: Buffer.from("# Shopping\n\n- Eggs\n- Bread\n"),
        },
      },
    })
  ).json();
  await page.goto("/files");
  await page.getByRole("button", { name: "Open Shopping.md" }).click();
  await page
    .getByRole("button", { name: "Ask about Shopping.md, or have it changed" })
    .click();
  // From Files a new chat begins with it.
  await expect(page).toHaveURL(/\/$/);
  await expect(
    page.getByRole("button", { name: "Review file Shopping.md" }),
  ).toBeVisible();
  await expect(page.locator(".composer textarea")).toBeFocused();
  await send(
    page,
    "Add oat milk.",
    call("open_file", {}),
    call("edit_file", {
      changes: [{ line: 4, action: "insert_after", text: "- Oat milk" }],
    }),
    "#say Drafted.",
  );
  const card = page.getByRole("region", {
    name: "Review the changes to Shopping.md",
  });
  await card.getByRole("button", { name: "Apply 1 change" }).click();
  await expect(
    page.getByRole("region", { name: "Applied changes to Shopping.md" }),
  ).toBeVisible();
  const model = await (
    await request.get(`/api/files/model?ref=${doc.ref}`)
  ).json();
  expect(model.text).toBe("# Shopping\n\n- Eggs\n- Bread\n- Oat milk\n");
  // Asked about again in its own chat, it isn't attached a second time.
  await page
    .getByRole("button", { name: "Ask about Shopping.md, or have it changed" })
    .click();
  await expect(page.locator(".composer [data-attachment-tile]")).toHaveCount(0);
  await expect(page.locator(".composer textarea")).toBeFocused();
});

// Notes on an invented training, and what was said there, with its speakers named.
const notes = [
  "# Tool library training 2: How a Loan Works",
  "",
  "| Item | Detail |",
  "|---|---|",
  "| **Meeting date** | Sunday, December 6, 2026 |",
  "| **New volunteers** | Casey, Priya (starts on Saturdays) |",
  "",
  "## 1. Summary",
  "",
  "1. **Four checks.** Member, deposit, condition and a safety talk.",
  "2. **Paper is gone.** Every loan is on the site.",
  "",
  "## 2. Action items",
  "",
  "| Action | Owner | When |",
  "|---|---|---|",
  "| Write up the four checks | Casey | By December 13 |",
].join("\n");
const talk = Array.from(
  { length: 3 },
  () => "Avery: A booking only holds a tool.\nCasey: Who holds the key?",
).join("\n");

for (const width of [390, 1280])
  test(`notes are written after a close reading, and changed by asking ${width}`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 860 });
    await request.patch("/api/settings", {
      data: { default_model_id: "fake-reasoning" },
    });
    await page.goto("/");
    await page.locator(".composer-file-input").setInputFiles({
      name: "2026-12-06 Training.txt",
      mimeType: "text/plain",
      buffer: Buffer.from(talk),
    });
    await expect(
      page.getByRole("button", { name: /Review file .*Training\.txt/ }),
    ).toBeVisible();
    await send(page, "#planner:Take notes on this. #reading:20", notes);
    // What it does shows while it reads, and what it found is kept with the answer.
    const line = page.locator("[data-slot=work-group]").first();
    await expect(line).toContainText("Reading the transcript");
    const name = "Tool_Library_Training_2_How_a_Loan_Works_Notes_2026-12-06";
    const files = page.getByRole("group", { name: "Files from this answer" });
    await expect(files.locator(".answer-file-name")).toHaveText(name, {
      timeout: 20_000,
    });
    const chat = page.url().split("/").at(-1);
    const titled = await (await request.get(`/api/chats/${chat}`)).json();
    expect(titled.chat.title).toBe(name); // Its chat has the same name.
    await expect(line).toContainText(/Read the transcript closely for \d+s/);
    await line.getByRole("button").first().click();
    const found = page.locator(".work-thought[data-findings]");
    await expect(found).toContainText("Front desk, presenting: Avery");
    await expect(found).not.toContainText("Kind: training");
    await expect(found).not.toContainText("**");
    if (width < 640)
      await page.getByRole("button", { name: "Close the details" }).click();

    // The same chat changes them: only those words, for him to look at first.
    await request.patch(`/api/chats/${chat}`, {
      data: { model_id: "fake-tools" },
    });
    await page.reload();
    await expect(files).toBeVisible();
    await send(
      page,
      "Priya starts on weekdays, and Drew orders new tags.",
      call("edit_file", {
        changes: [
          { find: "starts on Saturdays", text: "starts on weekdays" },
          {
            find: "Write up the four checks",
            action: "insert_after",
            text: "| Order new tags | Drew | Not stated |",
          },
        ],
      }),
      "#say I've drafted both.",
    );
    const card = page.getByRole("region", {
      name: `Review the changes to ${name}.docx`,
    });
    await expect(card).toContainText("2 changes to review");
    // "Weekdays" is Priya's, not a wish to have this every weekday.
    await expect(page.locator("[data-slot=routine-offer]")).toHaveCount(0);
    await card.getByRole("button", { name: /See the changes in/ }).click();
    const paper = page.locator("[data-slot=reader] .word-page");
    await expect(paper.locator("ins").first()).toHaveText("weekdays");
    await expect(paper.locator("[data-looked]")).toBeInViewport();
    await page
      .locator("[data-slot=reader] .draft-bar")
      .getByRole("button", { name: /^Apply/ })
      .click();
    await expect(paper).toContainText("Order new tags");
    await page.getByRole("button", { name: "Close the file" }).click();
    const table = page.locator(".prose-answer table").first();
    await expect(table).toContainText("Priya (starts on weekdays)");
    await expect(page.locator(".prose-answer table").nth(1)).toContainText(
      "Order new tags",
    );
    // On a phone its tables fit the screen.
    const box = (await table.boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual(width);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  });

test("changes wait on Home until they're looked at", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page
    .locator(".composer-file-input")
    .setInputFiles(fixtures + "documents/garden.docx");
  await expect(page.locator("[data-slot=document-chip]").first()).toBeVisible();
  await send(
    page,
    "Fix it.",
    call("edit_file", { changes: [{ find: "First bullet", text: "Water" }] }),
    "#say Drafted.",
  );
  await expect(
    page.getByRole("region", { name: "Review the changes to garden.docx" }),
  ).toBeVisible();
  await page.goto("/");
  const row = page
    .getByRole("listitem")
    .filter({ hasText: "Changes to reviewgarden.docx" });
  await expect(row).toContainText("1 change drafted");
  await row.getByRole("link", { name: /Review the changes/ }).click();
  const card = page.getByRole("region", {
    name: "Review the changes to garden.docx",
  });
  await expect(card).toBeVisible();
  // On a phone the file opens over the chat, and applying shows it as it is then.
  await card.getByRole("button", { name: /See the changes in/ }).click();
  const sheet = page.getByRole("dialog");
  await expect(sheet.locator("[data-looked] ins")).toHaveText("Water");
  await sheet.getByRole("button", { name: "Apply 1 change" }).click();
  await expect(sheet.locator(".word-page")).toContainText("Water");
  await expect(sheet.locator("ins")).toHaveCount(0);
  await sheet.getByRole("button", { name: "Close the file" }).click();
  await expect(
    page.getByRole("region", { name: "Applied changes to garden.docx" }),
  ).toBeVisible();
});

for (const width of [390, 1280])
  for (const theme of ["light", "dark"])
    test(`drafted changes on /design are accessible at ${width} ${theme}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (value) => localStorage.setItem("workbench-theme", value),
        theme,
      );
      await page.goto("/design");
      const section = page.getByRole("region", { name: "Changes to files" });
      await expect(
        section
          .getByRole("region", {
            name: "Review the changes to Room rental.docx",
          })
          .first(),
      ).toBeVisible({ timeout: 25_000 });
      await expect(section.locator(".word-page ins").first()).toBeVisible();
      await settle(page);
      const results = await new AxeBuilder({ page })
        .include('[aria-label="Changes to files"]')
        .analyze();
      expect(results.violations).toEqual([]);
      const wide = await section.evaluate(
        (element) =>
          [...element.querySelectorAll<HTMLElement>(".edit-card")].filter(
            (card) => card.scrollWidth > card.clientWidth + 1,
          ).length,
      );
      expect(wide).toBe(0);
    });
