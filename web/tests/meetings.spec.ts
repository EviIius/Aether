import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fakeAppURL } from "../test-runtime";

// Invented meetings (server/tests/invented_meetings.py), put in once.
let seeded: Promise<unknown> | undefined;
const ready = async (page: Page) => {
  const { request } = page.context();
  seeded ??= request.post(`${fakeAppURL}/tests/meetings`);
  await seeded;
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
};
const field = (page: Page) =>
  page.getByRole("textbox", { name: /Ask about your meetings/ });
const box = (page: Page) => page.locator(".composer textarea");

test("meetings are listed by day, found by what was said, and opened there @smoke", async ({
  page,
}) => {
  await ready(page);
  await page.goto("/meetings");
  const list = page.getByRole("region", { name: "Meetings" });
  // What its notes are titled, and what stands in them.
  const noted = list.getByRole("button", { name: /^Open Storage sync 3/ });
  await expect(noted).toContainText(
    "Storage sync 3: The Bill After the Change",
  );
  await expect(noted).toContainText("2 decisions");
  await expect(noted).toContainText("3 to do");
  await expect(noted).toContainText("The change is done.");
  await expect(
    list.getByRole("region", { name: "Today" }).getByRole("listitem"),
  ).toContainText("Being written down…");

  // One field: a few words are looked for while they're typed, by name and by what was said.
  await field(page).fill("garden");
  await expect(
    list.getByRole("region", { name: "By name" }).getByRole("button", {
      name: "Open Garden co-op December",
    }),
  ).toBeVisible();
  await field(page).fill("alder fencing");
  const found = list.getByRole("region", { name: "Garden co-op December" });
  await expect(found.locator("mark").first()).toHaveText(/alder/i);
  await found.getByRole("button").first().click();

  // The recording opens at that moment, with the place lit and the times beside the words.
  const open = page.locator("[data-slot=meeting]");
  await expect(open).toContainText("Garden co-op December");
  await expect(open.locator(".talk-line[data-lit]").first()).toBeInViewport();
  await expect(open.locator(".talk-line[data-lit]").first()).toContainText(
    "Alder Fencing",
  );
  await expect(open.locator(".talk-time").first()).toHaveText(/^\d+:\d\d$/);
  await expect(open.getByText("No notes of this one yet.")).toBeVisible();

  // Words are found in it, and stepped through.
  const find = open.getByRole("searchbox", { name: "Find in what was said" });
  await find.fill("fence");
  await expect(open.getByRole("status").last()).toHaveText(/^1 of \d/);
  await expect(open.locator(".talk-line[data-found]")).toHaveCount(1);
  await open.getByRole("button", { name: "Next place" }).click();
  await expect(open.getByRole("status").last()).toHaveText(/^2 of \d/);
  await expect(open.locator("[data-lit]")).toHaveCount(0);
  await open.getByRole("button", { name: "Close the recording" }).click();
  await expect(open).toHaveCount(0);
});

test("a question goes to all of them, and the answer leads back to the moment @smoke", async ({
  page,
}) => {
  await ready(page);
  await page.goto("/meetings");
  await expect(
    page.getByRole("button", { name: "Sum up my last meeting" }),
  ).toBeVisible();
  // The scripted model looks, then answers with what it found.
  await field(page).fill(
    '#do search_transcripts {"query": "Larch and Sons fence quotes"}',
  );
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page).toHaveURL(/\/c\//);
  const turn = page.locator("main");
  await expect(turn).toContainText("Recordings");
  await expect(turn).toContainText("Looked through your recordings");

  // Its sources are recordings: the card says when, and opens it there.
  const chat = page.url().split("/").at(-1)!;
  const say = await page.context().request.post(`/api/chats/${chat}/messages`, {
    data: {
      tool: "recordings",
      content:
        'Which quote did we take?\n#do search_transcripts {"query": "Alder Fencing 1,180 dollars old fence"}\n' +
        "#say Alder Fencing, at 1,330 dollars with the old fence taken away [1].",
    },
  });
  expect(say.status()).toBe(202);
  await page.reload();
  await expect(turn).toContainText("Alder Fencing, at 1,330 dollars");
  const pill = page.locator(".citation-pill").last();
  await expect(pill).toContainText("Garden co-op December");
  await expect(pill.locator("time")).toHaveText(/^\d+:\d\d$/);
  await pill.click();
  const card = page.getByRole("dialog", { name: "Citation sources" });
  await expect(card).toContainText("Your recording");
  await expect(card).toContainText("Alder Fencing");
  await card.getByRole("link", { name: /^Open at \d/ }).click();
  await expect(card).toHaveCount(0);
  const open = page.locator("[data-slot=meeting]");
  await expect(open.locator(".talk-line[data-lit]").first()).toBeInViewport();
});

test("one meeting is asked about from its notes, or by name with @", async ({
  page,
}) => {
  await ready(page);
  await page.goto("/meetings");
  await page.getByRole("button", { name: /^Open Storage sync 3/ }).click();
  const open = page.locator("[data-slot=meeting]");
  await expect(
    open.getByRole("heading", { name: "Action items" }),
  ).toBeVisible();
  await open.getByRole("button", { name: "Transcript", exact: true }).click();
  await expect(open.locator(".talk-line").first()).toContainText(
    "Okay, short one today.",
  );
  await open.getByRole("button", { name: /^Ask about Storage sync 3/ }).click();
  await expect(box(page)).toBeFocused();
  const chips = page.locator("[data-slot=asked-recording]");
  await expect(chips).toHaveText("Storage sync 3");

  // Another one, by name.
  await box(page).pressSequentially("@garden");
  await page.getByRole("option", { name: /Garden co-op December/ }).click();
  await expect(chips).toHaveCount(2);
  await box(page).fill("What do both say about money?");
  const sent = page.waitForRequest(
    (request) => request.method() === "POST" && /messages$/.test(request.url()),
  );
  await page.getByRole("button", { name: "Send message" }).click();
  expect((await sent).postDataJSON()).toMatchObject({
    content: "What do both say about money?",
    recordings: ["4".repeat(32), "5".repeat(32)],
  });
  await expect(chips).toHaveCount(0);
  await expect(page.locator("main")).toContainText("Storage sync 3");
});

test("a link opens one of them at its moment, once", async ({ page }) => {
  await ready(page);
  await page.goto(`/meetings/${"5".repeat(32)}?t=620`);
  const lit = page.locator("[data-slot=meeting] .talk-line[data-lit]").first();
  await expect(lit).toBeInViewport();
  await expect(page).toHaveURL(/\/meetings$/);
  await page.reload();
  await expect(page.getByRole("region", { name: "Meetings" })).toBeVisible();
  await expect(page.locator("[data-slot=meeting]")).toHaveCount(0);
});

for (const width of [390, 1280])
  for (const theme of ["light", "dark"])
    test(`meetings are accessible at ${width} ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.addInitScript(
        (value) => localStorage.setItem("workbench-theme", value),
        theme,
      );
      await ready(page);
      await page.goto("/meetings");
      const check = async (what: string) => {
        const found = (
          await new AxeBuilder({ page })
            .include(what)
            .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
            .analyze()
        ).violations;
        expect(found.map((v) => [v.id, v.nodes[0]?.html])).toEqual([]);
      };
      await expect(page.locator(".meeting-row").first()).toBeVisible();
      await check(".meetings");
      await page.screenshot({
        path: `../artifacts/meetings/list-${width}-${theme}.png`,
      });
      await field(page).fill("audit");
      await expect(page.locator(".meeting-found").first()).toBeVisible();
      await check(".meetings");
      // Nothing is wider than the screen.
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        ),
      ).toBeLessThanOrEqual(0);
      await page.locator(".meeting-found button").first().click();
      await expect(page.locator(".talk-line[data-lit]").first()).toBeVisible();
      await check("[data-slot=meeting]");
      await page.screenshot({
        path: `../artifacts/meetings/open-${width}-${theme}.png`,
      });
      // And every state there is, on the design page.
      await page.goto("/design?meetings");
      await expect(page.locator(".design-page figure")).toHaveCount(11);
      await expect(
        page.locator(".talk-line, .prose table").first(),
      ).toBeVisible();
      await check(".design-page");
    });
