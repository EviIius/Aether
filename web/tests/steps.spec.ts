import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import { desk, emptied, phone } from "./document";
import { settle } from "./helpers";

/** Steps a model does on pictures and PDFs (SPEC §F28). It's a scripted one ("#do <tool> {…}"
 * lines), the files are invented, and small stand-ins do the work of the real programs
 * (server/tests/programs.py). */
const FIXTURES = "../server/tests/fixtures/steps/";
const call = (tool: string, args: unknown) =>
  `#do ${tool} ${JSON.stringify(args)}`;
const light = { action: "light", auto: true };
const plate = {
  action: "hide",
  box: [690, 750, 780, 800],
  what: "the license plate",
};

async function ready(request: APIRequestContext, there: boolean) {
  await request.post("http://127.0.0.1:18080/tests/seeing", {
    data: { model: "fake-tools", sees: there },
  });
  await request.post(`http://127.0.0.1:18787/tests/editors?there=${there}`);
}

test.beforeEach(async ({ request }) => {
  await emptied(request);
  await ready(request, true);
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
test.afterEach(({ request }) => ready(request, false));

async function begin(page: Page, ...names: string[]) {
  await page.goto("/");
  await page
    .locator(".composer-file-input")
    .setInputFiles(names.map((name) => FIXTURES + name));
  const there = page.locator(
    ".composer :is([data-slot=document-chip], [data-slot=attachment-chip])",
  );
  await expect(there).toHaveCount(names.length);
}

async function send(page: Page, ...lines: string[]) {
  await page.locator(".composer textarea").fill(lines.join("\n"));
  await page.getByRole("button", { name: "Send message" }).click();
}

const docs = async (request: APIRequestContext) =>
  (
    (await (await request.get("/api/docs")).json()) as {
      name: string;
      bytes: number;
    }[]
  ).map((doc) => doc.name);

test("a photo is edited, compared, kept and taken back @smoke", async ({
  page,
  request,
}) => {
  await page.setViewportSize(desk);
  await begin(page, "garden.jpg");
  await send(
    page,
    "Brighter please, and hide the plate.",
    call("edit_picture", { steps: [light, plate] }),
    "#say It's brighter now, with the license plate blacked out.",
  );
  const card = page.getByRole("region", { name: "Review garden.jpg" });
  await expect(card).toContainText("900 × 600");
  await expect(page.getByTestId("agent-activity").first()).toContainText(
    "Edited garden.jpg",
  );
  const shown = card.locator(".look-open > img").last();
  await expect
    .poll(() => shown.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBe(900);

  // Laid over how it was, with a line to pull.
  await card.getByRole("button", { name: "Compare" }).click();
  const line = card.getByRole("slider");
  await expect(line).toHaveAttribute("aria-valuenow", "50");
  await expect(card.getByText("Before")).toBeVisible();
  await settle(page);
  const box = (await card.locator(".look-box").boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + 90);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.8, box.y + 90, { steps: 4 });
  await page.mouse.up();
  await expect(line).toHaveAttribute("aria-valuenow", "80");
  const was = (await card.locator(".look-was").boundingBox())!;
  expect(Math.abs(was.width - box.width * 0.8)).toBeLessThan(3);
  await line.press("ArrowLeft");
  await expect(line).toHaveAttribute("aria-valuenow", "75");
  await card.getByRole("button", { name: "Compare" }).click();

  // Without the black place it's another picture.
  const first = await shown.getAttribute("src");
  await card.getByRole("checkbox", { name: "Black out" }).uncheck();
  await expect.poll(() => shown.getAttribute("src")).not.toBe(first);
  await card.getByRole("button", { name: "Save to Files" }).click();
  const saved = page.getByRole("region", { name: "Edited garden.jpg" });
  await expect(saved).toContainText("Saved to Files");
  await expect(saved.getByText("Left out")).toBeVisible();
  expect(await docs(request)).toEqual(["garden.jpg"]);

  await saved.getByRole("button", { name: "Undo" }).click();
  await expect(card.getByRole("button", { name: "Discard" })).toBeVisible();
  expect(await docs(request)).toEqual([]);

  // What's asked for next goes on from here.
  await send(
    page,
    "Now a square.",
    call("edit_picture", { steps: [{ action: "crop", shape: "square" }] }),
    "#say Square now.",
  );
  const next = page.getByRole("region", { name: "Review garden.jpg" }).last();
  await expect(next).toContainText("600 × 600");
  await expect(next.getByRole("checkbox")).toHaveCount(3);
  await expect(card.first()).toContainText("Changed further below");
  // Nothing is in its place any more: one is shown, and then the other.
  await next.getByRole("button", { name: "Compare" }).click();
  await expect(next.getByText("Before")).toBeVisible();
  await expect(next.getByRole("slider")).toHaveCount(0);
});

test("files are put together into a new PDF, and it's read in the reader", async ({
  page,
  request,
}) => {
  await page.setViewportSize(desk);
  await begin(page, "repairs.pdf", "garden.jpg");
  await send(
    page,
    "One PDF for the board, without Avery's name, and the photo at the end.",
    call("edit_pdf", {
      name: "For the board",
      file: "repairs.pdf",
      steps: [
        { action: "delete", pages: "3" },
        { action: "black_out", find: ["Avery"] },
        { action: "add", file: "garden.jpg" },
      ],
    }),
    "#say Page 3 is gone, the name is blacked out, and the photo is at the end.",
  );
  const card = page.getByRole("region", { name: "Review For the board.pdf" });
  await expect(card).toContainText("4 pages");
  const pages = card.getByRole("list", { name: "Pages that are different" });
  await expect(pages.getByRole("button")).toHaveCount(3);
  await expect(pages).toContainText("1 more, as it was");
  await expect(card.getByText("Black out “Avery” (2 places)")).toBeVisible();

  await pages.getByRole("button").first().click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader).toContainText("For the board.pdf");
  await expect(reader).toContainText("View only");
  await expect(reader.locator("canvas").first()).toBeVisible();
  await expect(reader).not.toContainText("Avery");

  await card.getByRole("button", { name: "Save to Files" }).click();
  await expect(
    page.getByRole("region", { name: "Edited For the board.pdf" }),
  ).toContainText("Saved to Files");
  expect(await docs(request)).toEqual(["For the board.pdf"]);
});

test("one of his own files is changed itself, or a copy is kept", async ({
  page,
  request,
}) => {
  await page.setViewportSize(phone);
  await request.post("/api/docs/upload", {
    multipart: {
      file: {
        name: "Garden.jpg",
        mimeType: "image/jpeg",
        buffer: await import("node:fs").then(({ readFileSync }) =>
          readFileSync(`${FIXTURES}garden.jpg`),
        ),
      },
    },
  });
  const [doc] = await (await request.get("/api/docs")).json();
  const item = await (
    await request.post("/api/attachments/from", { data: { ref: doc.ref } })
  ).json();
  const connection = (await (await request.get("/api/connections")).json())[0];
  const chat = await (
    await request.post("/api/chats", {
      data: {
        connection_id: connection.id,
        model_id: "fake-tools",
        web_enabled: false,
      },
    })
  ).json();
  await request.post(`/api/chats/${chat.id}/messages`, {
    data: {
      content: [
        "Turn it.",
        call("edit_picture", { steps: [{ action: "rotate", degrees: 90 }] }),
        "#say Turned.",
      ].join("\n"),
      attachment_ids: [item.id],
    },
  });
  await page.goto(`/c/${chat.id}`);
  const card = page.getByRole("region", { name: "Review Garden.jpg" });
  await expect(card).toContainText("600 × 900");
  await expect(card.getByRole("checkbox")).toHaveCount(0); // One step: nothing to choose.
  await card.getByRole("button", { name: "Save a copy" }).click();
  const done = page.getByRole("region", { name: "Edited Garden 2.jpg" });
  await expect(done).toContainText("Saved to Files");
  await done.getByRole("button", { name: "Undo" }).click();
  await card.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "Edited Garden.jpg" }),
  ).toContainText("1 step done");
  expect(await docs(request)).toEqual(["Garden.jpg"]);
  expect(await page.evaluate(() => document.body.scrollWidth)).toBe(393);
});

for (const theme of ["light", "dark"])
  for (const [name, size] of Object.entries({ desk, phone }))
    test(`design accessibility: every state, ${theme}, ${name}`, async ({
      page,
    }) => {
      await page.addInitScript(
        (theme) => localStorage.setItem("workbench-theme", theme),
        theme,
      );
      await page.setViewportSize(size);
      await page.goto("/design?steps");
      const samples = page.locator("[data-slot=steps-sample]");
      await expect(samples).toHaveCount(9);
      await samples.first().getByRole("button", { name: "Compare" }).click();
      await samples.nth(1).getByRole("button", { name: "Compare" }).click();
      await settle(page);
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(
        violations.map(({ id, nodes }) => [id, nodes.map((n) => n.html)]),
      ).toEqual([]);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        ),
      ).toBeLessThanOrEqual(0);
    });
