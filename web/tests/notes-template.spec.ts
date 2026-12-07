import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

/** Notes in the template Jake chose: callouts and drafted flows in the chat, and the same
 * notes as a Word file with the flows drawn as shapes. */

// The fake model repeats whatever follows "#planner:", so the answer is these invented notes.
const notes =
  "#planner:# Detailed notes: Invented sync (December 6, 2026)\n\n" +
  "> [!NOTE] Note on the transcript\n> Invented for a test; no speaker labels.\n\n" +
  "## 1. At a glance\n\n" +
  "```flow\ntitle: How the sync ran\n- Budget (blue): the draft budget\n" +
  "- Rota (green): who waters when\n- Wrap-up (amber): next steps\n```\n\n" +
  "```flow\ntype: compare\nToday (red):\n- Paper form\nPlanned (green):\n- Online form\n```\n\n" +
  "Make this a Word doc.";

for (const width of [390, 1280])
  test(`notes show callouts and flows, and download as Word ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const connection = (
      await (await request.get("/api/connections")).json()
    )[0];
    await request.patch("/api/settings", {
      data: {
        default_connection_id: connection.id,
        default_model_id: "fake-chat",
        new_chat_model: "fixed",
        auto_title: false,
        "web.default_on": false,
      },
    });
    await page.goto("/");
    await page.locator(".composer textarea").fill(notes);
    await page.getByRole("button", { name: "Send message" }).click();

    const answer = page
      .locator("article")
      .filter({ hasText: "Invented sync" })
      .last();
    const note = answer.locator("blockquote.callout[data-callout=note]");
    await expect(note).toBeVisible({ timeout: 20_000 });
    await expect(note.locator(".callout-title")).toHaveText(
      "Note on the transcript",
    );
    await expect(note).not.toContainText("[!NOTE]");

    const first = answer.getByRole("figure", {
      name: "Figure 1. How the sync ran",
    });
    await expect(first).toBeVisible();
    await expect(
      first
        .getByRole("list", { name: "How the sync ran" })
        .getByRole("listitem"),
    ).toHaveCount(3);
    await expect(first.locator(".flow-chip").first()).toHaveText("Budget");
    const second = answer.getByRole("figure", {
      name: "Figure 2. Today and Planned",
    });
    await expect(second.getByRole("region", { name: "Today" })).toContainText(
      "Paper form",
    );
    // Steps run across a wide answer and down a phone.
    const boxes = first.locator(".flow-step");
    const [a, b] = [
      await boxes.nth(0).boundingBox(),
      await boxes.nth(1).boundingBox(),
    ];
    if (width >= 1024) expect(b!.x).toBeGreaterThan(a!.x + a!.width);
    else expect(b!.y).toBeGreaterThan(a!.y + a!.height);
    await answer.screenshot({ path: `../artifacts/notes/chat-${width}.png` });

    const word = page
      .getByRole("group", { name: "Files from this answer" })
      .getByRole("link", { name: /as a Word document/ });
    const file = await request.get((await word.getAttribute("href"))!);
    expect(file.status()).toBe(200);
    const body = (await file.body()).toString("latin1");
    expect(body).toContain("word/footer1.xml"); // The template's footer, with page numbers.
  });

for (const width of [390, 1280])
  for (const theme of ["light", "dark"])
    test(`the notes template on /design is accessible at ${width} ${theme}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (value) => localStorage.setItem("workbench-theme", value),
        theme,
      );
      await page.goto("/design");
      const section = page.getByRole("region", {
        name: "Notes template · callouts and drafted flows",
      });
      await section.scrollIntoViewIfNeeded();
      await section
        .getByRole("button", { name: "Show the sample notes" })
        .click();
      for (const [n, caption] of [
        [1, "How the sync ran (agenda order)"],
        [2, "The 2027 budget, as drafted and as proposed"],
        [3, "Volunteer sign-up, now and planned"],
        [4, "The shared spreadsheet at the center: who writes what"],
        [5, "Who looks after what"],
        [6, "What happens when"],
      ])
        await expect(
          section.getByRole("figure", { name: `Figure ${n}. ${caption}` }),
        ).toBeAttached();
      await expect(section.locator("blockquote.callout")).toHaveCount(2);
      await expect(
        section.getByRole("region", { name: "Timeline, scrolls sideways" }),
      ).toHaveAttribute("tabindex", "0");
      const results = await new AxeBuilder({ page })
        .include('[aria-labelledby="notes-template"]')
        .analyze();
      expect(results.violations).toEqual([]);
    });
